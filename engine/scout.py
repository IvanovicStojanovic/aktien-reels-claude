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
import urllib.request
import xml.etree.ElementTree as ET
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


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (aktien-reels scout)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def parse_rss(data):
    items = []
    for it in ET.fromstring(data).iter("item"):
        title = html.unescape((it.findtext("title") or "").strip())
        src = it.find("source")
        pub = (src.text or "").strip() if src is not None else ""
        if pub and title.endswith(" - " + pub):
            title = title[: -len(pub) - 3]
        link = (it.findtext("link") or "").strip()
        dom = urlparse((src.get("url") if src is not None else "") or link).netloc.lower()
        dom = dom[4:] if dom.startswith("www.") else dom
        try:
            ts = email.utils.parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc)
        except Exception:
            ts = None
        items.append({"title": title, "pub": pub or dom,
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


def score_groups(items, cfg, now, history, cap_reached=False):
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
        blocked = False
        if c in last:
            lts, status = last[c]
            hold = (timedelta(days=cfg.get("cooldown_days", 14)) if status in WORK_STATUS
                    else timedelta(hours=cfg.get("skip_hours", 12)))
            if now - lts < hold:
                blocked = True
                g = [i for i in g if i["ts"] and i["ts"] > lts]  # nur neue Entwicklungen zaehlen
                if not g:
                    continue
        pubs = {i["pub"].lower() for i in g}
        kwmap = {}
        for i in g:
            for n, w, e in i["kw"]:
                kwmap[n] = (w, e)
        ws = sorted((w for w, _ in kwmap.values()), reverse=True)
        kscore = (ws[0] + 0.3 * sum(ws[1:])) if ws else 0.0
        tss = [i["ts"] for i in g if i["ts"]]
        age = (now - max(tss)).total_seconds() / 3600 if tss else 48.0
        rec = 3.0 if age < 3 else 2.0 if age < 6 else 1.0 if age < 12 else 0.0
        score = 2 * kscore + 1.2 * min(len(pubs), 8) + rec + (1.0 if c in interest else 0.0)
        eil = any(e for _, e in kwmap.values()) and len(pubs) >= cfg.get("eil_min_sources", 3) and age < 12
        if (score < min_score or blocked or cap_reached) and not eil:
            continue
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
    cands = score_groups(items, cfg, now, history, cap)

    # Nachsuche: fuer die heissesten Firmen gezielt frische Meldungen holen (kostenlos, ohne KI)
    if not a.files and cands:
        for c in cands[: cfg.get("nachsuche", 5)]:
            name = cfg["companies"][c["company"]][0]
            try:
                items += parse_rss(fetch(gnews(f'"{name}"', "de", "1d")))
            except Exception as e:
                print(f"Nachsuche-Fehler {name}: {e}", file=sys.stderr)
        cands = score_groups(items, cfg, now, history, cap)

    urg = {c["urgency"] for c in cands}
    if "EIL" in urg:
        task = "EIL"
    elif "HEUTE" in urg:
        task = "HEUTE"
    elif cands and done_today == 0 and local_now.hour >= cfg.get("fueller_ab_stunde", 16):
        task = "FUELLER"
    else:
        task = "NICHTS"

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump({"stand": now.strftime("%Y-%m-%d %H:%M UTC"), "aufgabe": task, "heute_produziert": done_today,
               "feeds_ok": ok, "feeds_fehler": bad, "meldungen": len(items), "kandidaten": cands},
              open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"Aufgabe {task} | {ok} Feeds ok, {bad} Fehler, {len(items)} Meldungen, {len(cands)} Kandidaten, "
          f"heute {done_today} produziert")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
