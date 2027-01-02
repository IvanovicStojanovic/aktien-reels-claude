#!/usr/bin/env python3
"""Scout ohne KI: liest RSS-Feeds, buendelt Meldungen je Unternehmen, bewertet sie und
schreibt eine kompakte state/candidates.json. Das KI-Gehirn liest nur diese Datei.

Feld "aufgabe" sagt dem Gehirn, ob es arbeiten soll:
  EIL       Ausnahmeereignis, sofort machen
  HEUTE     frisches, starkes Thema
  FUELLER   nichts Frisches, aber heute lief noch kein Reel (ab fueller_ab_stunde)
  NICHTS    Lauf sofort beenden (spart Tokens)

  python3 engine/scout.py                      # Feeds aus config.json abrufen
  python3 engine/scout.py --files a.xml b.xml  # Offline-Test mit gespeicherten Feeds
"""
import argparse
import email.utils
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plan  # noqa: E402
import themen  # noqa: E402
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus, urlparse

try:
    from zoneinfo import ZoneInfo
    BERLIN = ZoneInfo("Europe/Berlin")
except Exception:
    BERLIN = timezone(timedelta(hours=1))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK_STATUS = ("entwurf", "gepostet")


def gnews(query, lang="de", window="2d"):
    loc = "hl=de&gl=DE&ceid=DE:de" if lang == "de" else "hl=en-US&gl=US&ceid=US:en"
    return "https://news.google.com/rss/search?q=" + quote_plus(f"{query} when:{window}") + "&" + loc


def feed_urls(cfg):
    return (list(cfg.get("rss", [])) + [gnews(q, "de") for q in cfg.get("google_news_de", [])]
            + [gnews(q, "en") for q in cfg.get("google_news_en", [])])


def news_urls(cfg):
    nc = cfg.get("news", {})
    if not nc.get("aktiv"):
        return []
    loc = "hl=de&gl=DE&ceid=DE:de"
    urls = list(nc.get("feeds", []))
    if nc.get("gnews_top", True):
        urls.append(f"https://news.google.com/rss?{loc}")
    urls += [f"https://news.google.com/rss/headlines/section/topic/{r}?{loc}" for r in nc.get("gnews_rubriken", [])]
    urls += [gnews(q, "de", "1d") for q in nc.get("gnews_suche", [])]
    urls += [gnews(q, "de", "3h") for q in (nc.get("eil_wache") or {}).get("suche", [])]
    return urls


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (aktien-reels scout)"})
    google = "news.google.com" in url
    if google:
        time.sleep(0.4)  # Google News drosselt bei zu vielen Abrufen hintereinander
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code != 429 or not google:
            raise
    time.sleep(4)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def _local(tag):
    return tag.split("}")[-1]


def parse_rss(data):
    """RSS 2.0, RDF und Atom. Google-News-Eintraege bringen die Zahl verwandter Artikel mit ("related")."""
    items = []
    for it in ET.fromstring(data).iter():
        kind = _local(it.tag)
        if kind not in ("item", "entry"):
            continue
        f = {}
        src = None
        for ch in it:
            t = _local(ch.tag)
            if t == "source":
                src = ch
            elif t == "link" and kind == "entry":
                f.setdefault("link", ch.get("href", ""))
            elif t in ("title", "link", "pubDate", "date", "updated", "published", "description", "summary"):
                f.setdefault(t, (ch.text or "").strip())
        title = html.unescape(f.get("title", ""))
        pub = (src.text or "").strip() if src is not None and src.text else ""
        if pub and title.endswith(" - " + pub):
            title = title[: -len(pub) - 3]
        link = f.get("link", "")
        dom = urlparse((src.get("url") if src is not None else "") or link).netloc.lower()
        dom = dom[4:] if dom.startswith("www.") else dom
        ts = None
        raw = f.get("pubDate") or f.get("date") or f.get("published") or f.get("updated")
        if raw:
            try:
                ts = email.utils.parsedate_to_datetime(raw).astimezone(timezone.utc)
            except Exception:
                try:
                    ts = datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)
                except Exception:
                    ts = None
        desc = f.get("description", "")
        related = desc.count("<li>") if "news.google." in link else 0
        if title:
            items.append({"title": title, "pub": pub or dom, "related": related,
                          "link": "" if "news.google." in link else link, "ts": ts})
    return items


def build_matchers(cfg):
    comps = []
    for name, aliases in cfg["companies"].items():
        rx = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(a) for a in aliases) + r")(?!\w)", re.I)
        comps.append((max(len(a) for a in aliases), name, rx))
    comps.sort(key=lambda c: -c[0])  # laengste Namen zuerst ("Siemens Energy" vor "Siemens")
    kws = [(k["name"], re.compile(k["pattern"], re.I), float(k["weight"]), bool(k.get("eil")))
           for k in cfg["keywords"]]
    return comps, kws


def match_companies(title, comps):
    found, text = [], title
    for _, name, rx in comps:
        if rx.search(text):
            found.append(name)
            text = rx.sub(" ", text)
    return found


def entry_ts(h):
    t = datetime.fromisoformat(h.get("ts") or (h.get("date", "1970-01-01") + "T00:00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def last_entries(history):
    last = {}
    for h in history:
        c = h.get("company")
        if c and (c not in last or entry_ts(h) > last[c][0]):
            last[c] = (entry_ts(h), h.get("status", "entwurf"))
    return last


def score_groups(items, cfg, now, history, cap_reached=False, eil_frei=True):
    comps, kws = build_matchers(cfg)
    max_age = timedelta(hours=cfg.get("max_age_hours", 48))
    min_score = cfg.get("min_score", 10)
    seen, groups = set(), {}
    for it in items:
        if it["ts"] and now - it["ts"] > max_age:
            continue
        key = (re.sub(r"\W+", " ", it["title"].lower()).strip(), it["pub"].lower())
        if key in seen:
            continue
        seen.add(key)
        hits = [(n, w, e) for n, rx, w, e in kws if rx.search(it["title"])]
        for c in match_companies(it["title"], comps):
            groups.setdefault(c, []).append(dict(it, kw=hits))

    last = last_entries(history)
    interest = set(cfg.get("interest", []))
    out = []
    for c, g in groups.items():
        blocked, wieder_ok = False, True
        if c in last:
            lts, status = last[c]
            hold = (timedelta(days=cfg.get("cooldown_days", 14)) if status in WORK_STATUS
                    else timedelta(hours=cfg.get("skip_hours", 12)))
            if now - lts < hold:
                blocked = True
                wieder_ok = now - lts >= timedelta(hours=cfg.get("wiederholung_fruehestens_stunden", 0))
                g = [i for i in g if i["ts"] and i["ts"] > lts]  # nur neue Entwicklungen zaehlen
                if not g:
                    continue
        pubs = {themen.pub_key(i["pub"]) for i in g}
        kwmap, eil_pubs = {}, set()
        for i in g:
            for n, w, e in i["kw"]:
                kwmap[n] = (w, e)
                if e and i["ts"] and now - i["ts"] < timedelta(hours=6):
                    eil_pubs.add(themen.pub_key(i["pub"]))
        ws = sorted((w for w, _ in kwmap.values()), reverse=True)
        kscore = (ws[0] + 0.3 * sum(ws[1:])) if ws else 0.0
        tss = [i["ts"] for i in g if i["ts"]]
        age = (now - max(tss)).total_seconds() / 3600 if tss else 48.0
        rec = 3.0 if age < 3 else 2.0 if age < 6 else 1.0 if age < 12 else 0.0
        score = 2 * kscore + 1.2 * min(len(pubs), 8) + rec + (1.0 if c in interest else 0.0)
        km = cfg.get("kursmeldung") or {}
        nur_kurs = False
        if km:  # nur der Kurs bewegt sich, kein Anlass aus mindestens 2 Redaktionen
            rx = re.compile(km["muster"], re.I)
            anlass = {themen.pub_key(i["pub"]) for i in g if not rx.search(i["title"])
                      and any(n in km["anlass"] for n, _, _ in i["kw"])}
            nur_kurs = len(anlass) < 2 and sum(1 for i in g if rx.search(i["title"])) >= len(g) / 2
            if nur_kurs:
                score *= km["faktor"]
        eil = not nur_kurs and len(eil_pubs) >= 2 and len(pubs) >= cfg.get("eil_min_sources", 3) and age < 12
        if (score < min_score or blocked or cap_reached) and not eil:
            continue
        if blocked and not wieder_ok:
            continue  # kein zweites Reel zur selben Firma kurz nach dem ersten
        if eil and not eil_frei:  # Wochenkontingent voll: laeuft als normales Tagesthema
            if cap_reached:
                continue
            eil, score = False, max(score, min_score + 4)
        fresh = age < cfg.get("frische_stunden", 12)
        urg = "EIL" if eil else ("HEUTE" if fresh and score >= min_score + 4 else "WOCHE")
        g.sort(key=lambda i: i["ts"] or (now - max_age), reverse=True)
        heads = []
        for i in g[:5]:
            h = {"t": i["title"][:140], "p": i["pub"],
                 "h": round((now - i["ts"]).total_seconds() / 3600, 1) if i["ts"] else None}
            if i["link"]:
                h["u"] = i["link"]
            heads.append(h)
        out.append({"company": c, "score": round(score, 1), "urgency": urg, "sources": len(pubs),
                    "keywords": sorted(kwmap), "neue_entwicklung": blocked, "headlines": heads})
    order = {"EIL": 0, "HEUTE": 1, "WOCHE": 2}
    out.sort(key=lambda x: (order[x["urgency"]], -x["score"]))
    return out[: cfg.get("top_n", 6)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(ROOT, "config.json"))
    ap.add_argument("--out", default=os.path.join(ROOT, "state", "candidates.json"))
    ap.add_argument("--history", default=os.path.join(ROOT, "state", "history.json"))
    ap.add_argument("--files", nargs="*")
    ap.add_argument("--news-files", nargs="*", help="Offline-Test: allgemeine Nachrichten-Feeds")
    ap.add_argument("--trends-files", nargs="*", help="Offline-Test: Google-Trends-RSS, X-Trend-Seite")
    ap.add_argument("--now", help="Testzeit, ISO-Format mit Zeitzone")
    a = ap.parse_args()

    cfg = json.load(open(a.config, encoding="utf-8"))
    now = datetime.fromisoformat(a.now) if a.now else datetime.now(timezone.utc)
    history = json.load(open(a.history, encoding="utf-8")) if os.path.exists(a.history) else []
    sources = [("file", f) for f in a.files] if a.files else [("url", u) for u in feed_urls(cfg)]

    items, ok, bad = [], 0, 0
    for kind, s in sources:
        try:
            items += parse_rss(open(s, "rb").read() if kind == "file" else fetch(s))
            ok += 1
        except Exception as e:
            bad += 1
            print(f"Feed-Fehler: {s[:90]} ({e})", file=sys.stderr)

    local_now = now.astimezone(BERLIN)
    done_today = sum(1 for h in history if h.get("status") in WORK_STATUS
                     and entry_ts(h).astimezone(BERLIN).date() == local_now.date())
    cap = done_today >= cfg.get("max_pro_tag", 4)
    eil_frei = plan.eil_frei(cfg, now)
    cands = score_groups(items, cfg, now, history, cap, eil_frei)

    # Nachsuche: fuer die heissesten Firmen gezielt frische Meldungen holen (kostenlos, ohne KI)
    if not a.files and cands:
        for c in cands[: cfg.get("nachsuche", 5)]:
            name = cfg["companies"][c["company"]][0]
            try:
                items += parse_rss(fetch(gnews(f'"{name}"', "de", "1d")))
            except Exception as e:
                print(f"Nachsuche-Fehler {name}: {e}", file=sys.stderr)
        cands = score_groups(items, cfg, now, history, cap, eil_frei)

    for c in cands:
        c["bereich"] = "finanzen"

    # Allgemeine Nachrichten: Themen buendeln, Trends von Google und X als Signal
    news_items, trends_g, trends_x = [], [], []
    nsrc = ([("file", f) for f in a.news_files] if a.news_files is not None
            else [] if a.files else [("url", u) for u in news_urls(cfg)])
    for kind, s in nsrc:
        try:
            news_items += parse_rss(open(s, "rb").read() if kind == "file" else fetch(s))
            ok += 1
        except Exception as e:
            bad += 1
            print(f"Feed-Fehler: {s[:90]} ({e})", file=sys.stderr)
    nc = cfg.get("news", {})
    tsrc = (list(zip(("g", "x"), a.trends_files)) if a.trends_files
            else [] if a.files or a.news_files is not None
            else [(k, nc[u]) for k, u in (("g", "trends_google"), ("x", "trends_x")) if nc.get("aktiv") and nc.get(u)])
    for kind, s in tsrc:
        try:
            data = open(s, "rb").read() if os.path.exists(s) else fetch(s)
            if kind == "g":
                trends_g = themen.parse_google_trends(data)
            else:
                trends_x = themen.parse_x_trends(data)
        except Exception as e:
            print(f"Trend-Fehler ({kind}): {e}", file=sys.stderr)
    if news_items:
        comps, kws = build_matchers(cfg)
        ncands = themen.score_clusters(news_items, cfg, now, history, kws, trends_g, trends_x,
                                       company_rx=lambda t: bool(match_companies(t, comps)), eil_frei=eil_frei)
        if cap:
            ncands = [c for c in ncands if c["urgency"] == "EIL"]
        # Abwechslung: je Dringlichkeit Finanzen und News im Wechsel, beginnend mit dem Bereich,
        # der zuletzt nicht dran war (Punktzahlen der Bereiche sind nicht vergleichbar)
        last = next((h.get("bereich", "finanzen") for h in reversed(history)
                     if h.get("status") in WORK_STATUS), "finanzen")
        first, second = ("news", "finanzen") if last == "finanzen" else ("finanzen", "news")
        merged = []
        for u in ("EIL", "HEUTE", "WOCHE"):
            a_ = [c for c in cands + ncands if c["urgency"] == u and c.get("bereich") == first]
            b_ = [c for c in cands + ncands if c["urgency"] == u and c.get("bereich") == second]
            for k in range(max(len(a_), len(b_))):
                merged += a_[k:k + 1] + b_[k:k + 1]
        cands = merged
    # Große Nachrichten zuerst, dann was zur Reihe des nächsten Platzes passt, dann nach Dringlichkeit.
    # Heikle Themen stehen nur hinten, wenn sie eine Freigabe brauchen (posten.heikel_automatisch aus).
    freigabe = not plan.heikel_automatisch(cfg)
    platz = plan.platz(cfg, now)
    rang = {"EIL": 0, "HEUTE": 1, "WOCHE": 2}
    for c in cands:
        c["gross"] = plan.gross(cfg, c)
        c["passt_zur_reihe"] = bool(platz) and plan.passt(cfg, platz["reihe"], c)
    cands.sort(key=lambda c: (c["urgency"] != "EIL", freigabe and bool(c.get("heikel")), not c["gross"],
                              not c["passt_zur_reihe"], rang[c["urgency"]]))
    n = cfg.get("top_n_gesamt", 8)
    if len(cands) > n:  # bis zu 2 große heikle Themen bleiben sichtbar, damit Ivan sie freigeben kann
        fest = [c for c in cands if c["gross"] and c.get("heikel")][:2]
        rest = [c for c in cands if not any(c is f for f in fest)][: n - len(fest)]
        cands = [c for c in cands if any(c is x for x in fest + rest)]
    cands = cands[:n]

    urg = {c["urgency"] for c in cands}
    if "EIL" in urg:
        task = "EIL"
    elif "HEUTE" in urg:
        task = "HEUTE"
    elif cands and done_today == 0 and local_now.hour >= cfg.get("fueller_ab_stunde", 16):
        task = "FUELLER"
    else:
        task = "NICHTS"

    if task == "NICHTS" and platz and platz["reihe"] == "woche" and not cap:
        task = "FUELLER"  # der Wochenrueckblick braucht keinen Kandidaten

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump({"stand": now.strftime("%Y-%m-%d %H:%M UTC"), "aufgabe": task, "sendeplatz": platz, "heute_produziert": done_today,
               "feeds_ok": ok, "feeds_fehler": bad, "meldungen": len(items) + len(news_items),
               "trends": {"google": [t for t, _ in trends_g[:10]], "x": trends_x[:10]}, "kandidaten": cands,
               "eil_pruefen": sorted(themen.EIL_PRUEFEN, key=lambda e: -e["redaktionen"])[:6]},
              open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"Aufgabe {task} | {ok} Feeds ok, {bad} Fehler, {len(items) + len(news_items)} Meldungen, "
          f"{len(trends_g)} Google-Trends, {len(trends_x)} X-Trends, {len(cands)} Kandidaten, "
          f"heute {done_today} produziert")
    for d in sorted(themen.DEBUG, reverse=True)[:12]:
        print("  News-Thema (Punkte, Redaktionen, Kategorie, Alter h, Trends, Titel):", d)
    for c in cands:
        print(f"  {c['urgency']:5} {c['score']:5} {c.get('bereich')}: {c.get('company') or c.get('thema')}"
              + (f" [{c.get('kategorie')}]" if c.get("kategorie") else "") + (" GROSS" if c.get("gross") else "") + (" HEIKEL" if c.get("heikel") else "")
              + (f" {c['trend']}" if c.get("trend") else ""))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
