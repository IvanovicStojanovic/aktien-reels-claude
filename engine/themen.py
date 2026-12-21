"""Allgemeine Nachrichten fuer den Scout: Meldungen zu Themen buendeln und bewerten (ohne KI).

Signale fuer "sorgt fuer Aufsehen": viele verschiedene Redaktionen berichten, Google News
buendelt viele Artikel, das Thema steht in den Google-Suchtrends oder in den X-Trends
(Deutschland), frisch, passende Kategorie. X dient nur als Signal, nie als Quelle.
"""
import html
import math
import re
from collections import Counter
from datetime import timedelta

STOP = set("""
der die das den dem des ein eine einer eines einem einen und oder aber auch auf aus bei bis durch fuer für gegen im in
ins mit nach nicht noch nun ob ohne über ueber um unter vom von vor wie wo zu zum zur zwischen ist sind war waren wird
werden wurde wurden hat haben hatte sein seine seiner ihre ihr ihren sich so als am an es er sie wir man mehr neue neuer
neues neuen erste ersten jetzt heute gestern morgen live ticker news update video podcast liveblog newsblog kommentar
analyse interview überblick ueberblick was wer warum wieso welche welcher dieser diese dieses jahr jahre jahren prozent
millionen milliarden euro dollar soll sollen kann können muss müssen will wollen gibt geht macht sagt sagte laut alle
alles immer wieder schon sehr viel viele weniger kaum fast bereits dafür damit dabei dann denn doch hier dort eines
the and for with from that this into over after amid says said will have has was were are new news latest watch how
why what who when where more than about just could would their there they them been being also says
""".split())
WEAK_DF = 0.15  # Woerter in mehr als 15 % aller Meldungen zaehlen beim Buendeln nur halb
# Allgemeine Woerter, die verschiedene Geschichten verbinden wuerden: zaehlen nur halb
WEAK = {"deutschl", "deutsch", "deutsche", "regierung", "polizei", "präsident", "praesident", "minister", "berlin",
        "usa", "us", "eu", "trump", "experte", "bericht", "mensch", "menschen", "stadt", "zwei", "drei", "welt",
        "weltweit", "bund", "land", "länder", "streit", "kritik", "plan", "pläne", "woche", "tage"}


def _stem(w):
    lw = w.lower()
    if len(lw) > 5:
        for suf in ("ern", "en", "er", "es", "e", "s", "n"):
            if lw.endswith(suf) and len(lw) - len(suf) >= 4:
                lw = lw[: -len(suf)]
                break
    return lw[:9]


def words(title):
    """(Stamm, Originalwort) fuer bedeutungstragende Woerter eines Titels."""
    out = []
    for w in re.findall(r"[A-Za-zÄÖÜäöüß][A-Za-zÄÖÜäöüß0-9\-]*", title):
        w = w.strip("-")
        lw = w.lower()
        if lw in STOP:
            continue
        if len(w) >= 4 or (w.isupper() and 2 <= len(w) <= 5):
            out.append((_stem(w), w))
            if len(w) >= 11 and "-" not in w:  # deutsches Kompositum: "Militärmanöver" passt auch zu "Manöver"
                out.append((_stem(w[-7:]), w))
    return out


def stems(title):
    return {s for s, _ in words(title)}


def _rx(pattern):
    return re.compile(pattern, re.I) if pattern else None


def parse_google_trends(data):
    """Google-Suchtrends (RSS): Liste von (Suchbegriff, ungefaehre Suchen)."""
    import xml.etree.ElementTree as ET
    out = []
    for it in ET.fromstring(data).iter():
        if not (it.tag == "item" or it.tag.endswith("}item")):
            continue
        term = traffic = None
        for ch in it:
            tag = ch.tag.split("}")[-1]
            if tag == "title":
                term = (ch.text or "").strip()
            elif tag == "approx_traffic":
                traffic = int(re.sub(r"\D", "", ch.text or "0") or 0)
        if term:
            out.append((term, traffic or 0))
    return out


def parse_x_trends(data):
    """X-Trends Deutschland von einer oeffentlichen Trend-Seite: Liste der aktuellsten Begriffe."""
    text = data.decode("utf-8", "replace") if isinstance(data, bytes) else data
    found = re.findall(r'href="https?://(?:twitter|x)\.com/search\?q=[^"]*"[^>]*>([^<]{2,60})</a>', text)
    out, seen = [], set()
    for t in found:
        t = html.unescape(t).strip()
        if t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:40]


def trend_stems(term):
    term = re.sub(r"([a-zäöü])([A-ZÄÖÜ])", r"\1 \2", term.lstrip("#"))  # #BundesligaHeute -> Bundesliga Heute
    return stems(term)


def cluster(items, now, max_age):
    """Gierige Buendelung nach gemeinsamen Stichwoertern (gewichtet nach Seltenheit)."""
    items = [i for i in items if not i["ts"] or now - i["ts"] <= max_age]
    df = Counter()
    per = []
    for it in items:
        st = stems(it["title"])
        per.append(st)
        df.update(st)
    n = max(1, len(items))
    weight = {s: (0.5 if (c / n > WEAK_DF or s in WEAK) else 1.0) for s, c in df.items()}
    clusters = []
    order = sorted(range(len(items)), key=lambda k: items[k]["ts"] or now - max_age, reverse=True)
    for k in order:
        st = per[k]
        if len(st) < 2:
            continue
        best, bo = None, 0.0
        for c in clusters:
            o = sum(weight[s] for s in st & c["top"])
            if o > bo:
                best, bo = c, o
        if best is not None and bo >= 2.0:
            best["items"].append(items[k])
            best["stems"].update(st)
            best["top"] = {s for s, _ in best["stems"].most_common(12)}
        else:
            clusters.append({"items": [items[k]], "stems": Counter(st), "top": set(st)})
    return clusters


def score_clusters(items, cfg, now, history, kws, trends_g, trends_x, company_rx=None):
    nc = cfg.get("news", {})
    max_age = timedelta(hours=nc.get("max_alter_stunden", 36))
    kats = [(name, _rx(k["muster"]), float(k.get("gewicht", 0))) for name, k in nc.get("kategorien", {}).items()]
    heikel_rx, sperre_rx = _rx(nc.get("heikel", "")), _rx(nc.get("sperre", ""))
    g_trends = [(t, v, trend_stems(t)) for t, v in trends_g]
    x_trends = [(t, trend_stems(t)) for t in trends_x]
    cool = timedelta(hours=nc.get("cooldown_stunden", 36))
    skip = timedelta(hours=cfg.get("skip_hours", 12))

    recent = []
    for h in history:
        if h.get("tokens"):
            ts = h.get("ts", "")
            try:
                from datetime import datetime, timezone
                t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            hold = cool if h.get("status") in ("entwurf", "gepostet") else skip
            if now - t < hold:
                recent.append((t, set(h["tokens"])))

    out = []
    for c in cluster(items, now, max_age):
        g = c["items"]
        titles = [i["title"] for i in g]
        if sperre_rx and any(sperre_rx.search(t) for t in titles):
            continue
        top = [s for s, _ in c["stems"].most_common(8)]
        topset = set(top)
        blocked = False
        for t, toks in recent:
            if len(topset & toks) >= 3:
                blocked = True
                g = [i for i in g if i["ts"] and i["ts"] > t]
        if blocked and not g:
            continue
        pubs = {i["pub"].lower() for i in g}
        if len(pubs) < nc.get("min_quellen", 3):
            continue
        if company_rx and sum(1 for t in titles if company_rx(t)) > len(titles) / 2:
            continue  # Firmenthema: laeuft ueber den Finanzteil des Scouts
        tss = [i["ts"] for i in g if i["ts"]]
        age = (now - max(tss)).total_seconds() / 3600 if tss else 36.0
        rec = 3.0 if age < 3 else 2.0 if age < 6 else 1.0 if age < 12 else 0.0
        coverage = max((i.get("related", 0) for i in g), default=0)
        joined = " | ".join(titles)
        kat, kw_w = "Allgemein", 0.0
        best = 0
        for name, rx, w in kats:
            hits = len(rx.findall(joined)) if rx else 0
            if hits > best:
                kat, kw_w, best = name, w, hits
        gt = [t for t, v, st in g_trends if st and st <= topset | set(c["stems"])]
        xt = [t for t, st in x_trends if st and st <= topset | set(c["stems"])]
        kwmap = {}
        for t in titles:
            for name, rx, w, e in kws:
                if rx.search(t):
                    kwmap[name] = (w, e)
        kscore = max((w for w, _ in kwmap.values()), default=0.0)
        score = (1.3 * min(len(pubs), 10) + 0.15 * min(coverage, 40) + rec + (4.0 if gt else 0.0)
                 + (3.0 if xt else 0.0) + kw_w + kscore)
        heikel = None
        if heikel_rx:
            hits = [t for t in titles if heikel_rx.search(t)]
            if len(hits) >= max(1, math.ceil(len(titles) / 3)):
                heikel = "Gewalt, Tod, Krieg oder Justiz: strengere Regeln, nur Posten per Freigabe"
        eil = (len(pubs) >= nc.get("eil_min_quellen", 6) and age < 6
               and (gt or xt or any(e for _, e in kwmap.values())) and kw_w >= 0)
        min_score = nc.get("min_score", 14)
        if score < min_score and not eil:
            continue
        urg = "EIL" if eil else ("HEUTE" if age < cfg.get("frische_stunden", 12) and score >= min_score + 4 else "WOCHE")
        # Titel, der das Thema am besten beschreibt: enthaelt die meisten Top-Stichwoerter
        label = max(g, key=lambda i: (len(stems(i["title"]) & topset), i["ts"] or now - max_age))["title"]
        orig = {}
        for t in titles:
            for s, w in words(t):
                orig.setdefault(s, Counter())[w] += 1
        g.sort(key=lambda i: i["ts"] or (now - max_age), reverse=True)
        heads = []
        for i in g[:5]:
            h = {"t": i["title"][:140], "p": i["pub"],
                 "h": round((now - i["ts"]).total_seconds() / 3600, 1) if i["ts"] else None}
            if i.get("link"):
                h["u"] = i["link"]
            heads.append(h)
        trend = [f"Google-Suche: {t}" for t in gt[:2]] + [f"X-Trend: {t}" for t in xt[:2]]
        out.append({"bereich": "news", "thema": label[:110], "kategorie": kat, "score": round(score, 1),
                    "urgency": urg, "sources": len(pubs), "trend": trend, "heikel": heikel,
                    "tokens": top, "stichworte": [orig[s].most_common(1)[0][0] for s in top[:6] if s in orig],
                    "keywords": sorted(kwmap), "neue_entwicklung": blocked, "headlines": heads})
    order = {"EIL": 0, "HEUTE": 1, "WOCHE": 2}
    out.sort(key=lambda x: (order[x["urgency"]], -x["score"]))
    return out[: nc.get("top_n", 6)]
