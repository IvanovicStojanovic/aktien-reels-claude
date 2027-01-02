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
jahres monats tages alles immer wieder schon sehr viel viele weniger kaum fast bereits dafür damit dabei dann denn doch hier dort eines
the and for with from that this into over after amid says said will have has was were are new news latest watch how
why what who when where more than about just could would their there they them been being also says
""".split())
WEAK_DF = 0.15  # Woerter in mehr als 15 % aller Meldungen zaehlen beim Buendeln nur halb
# Allgemeine Woerter, die verschiedene Geschichten verbinden wuerden: zaehlen nur halb
WEAK = {"deutschland", "deutsch", "deutsche", "weihnachten", "wochenende", "jahresende", "silvester", "regierung", "polizei", "präsident", "praesident", "minister", "berlin",
        "usa", "us", "eu", "trump", "experte", "bericht", "mensch", "menschen", "stadt", "zwei", "drei", "welt",
        "weltweit", "bund", "land", "länder", "streit", "kritik", "plan", "pläne", "woche", "tage", "start",
        "wochenstart", "advent", "jahr", "morgen", "abend"}


def pub_key(pub):
    """'DER SPIEGEL', 'Spiegel', 'spiegel.de' -> 'spiegel' (eine Redaktion zaehlt nur einmal)."""
    p = re.sub(r"^(?:www\.|der |die |das )", "", (pub or "").lower().strip())
    p = re.sub(r"\.(?:de|com|net|org|ch|at|co\.uk|eu|info)$", "", p)
    return re.sub(r"[^a-z0-9äöü]", "", p)


def _stem(w):
    lw = w.lower()
    if len(lw) > 5:
        for suf in ("ern", "en", "er", "es", "e", "s", "n"):
            if lw.endswith(suf) and len(lw) - len(suf) >= 4:
                lw = lw[: -len(suf)]
                break
    return lw[:9]


def words(title, tails=False):
    """(Stamm, Originalwort) fuer bedeutungstragende Woerter eines Titels."""
    out = []
    for w in re.findall(r"[A-Za-zÄÖÜäöüß][A-Za-zÄÖÜäöüß0-9\-]*", title):
        w = w.strip("-")
        lw = w.lower()
        if lw in STOP:
            continue
        if len(w) >= 4 or (w.isupper() and 2 <= len(w) <= 5):
            out.append((_stem(w), w))
            if tails and len(w) >= 11 and "-" not in w:  # Kompositum: "Militärmanöver" passt auch zu "Manöver"
                out.append(("~" + _stem(w[-7:]), w))
    return out


def stems(title):
    return {s for s, _ in words(title)}


def word_groups(title):
    """Je Wort: Hauptstamm und optional Endstamm eines Kompositums (zaehlt zusammen hoechstens einmal)."""
    groups = {}
    for s, w in words(title, tails=True):
        groups.setdefault(w, set()).add(s.lstrip("~"))
    return list(groups.values())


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


WEAK_STEMS = {_stem(w) for w in WEAK}
EIL_PRUEFEN = []  # mögliche Eilmeldungen für die Wache (engine/wache.py), auch zu Themen, die gerade gesperrt sind
DEBUG = []  # alle bewerteten Themen, fuer das Log
MIN_OVERLAP = 2.0


def cluster(items, now, max_age):
    """Gierige Buendelung nach gemeinsamen Stichwoertern. Seltene Woerter zaehlen voll,
    haeufige halb; ein Wort zaehlt hoechstens einmal (auch wenn sein Kompositum-Ende passt)."""
    items = [i for i in items if not i["ts"] or now - i["ts"] <= max_age]
    df = Counter()
    per = []
    for it in items:
        wg = word_groups(it["title"])
        per.append(wg)
        df.update(set().union(*wg) if wg else set())
    n = max(1, len(items))

    def wt(s):
        if s in WEAK_STEMS:
            return 0.5
        f = df[s] / n
        return 1.0 if f <= 0.02 else 0.75 if f <= WEAK_DF else 0.5

    weight = {s: wt(s) for s in df}
    clusters = []
    order = sorted(range(len(items)), key=lambda k: items[k]["ts"] or now - max_age, reverse=True)
    for k in order:
        wg = per[k]
        if len(wg) < 2:
            continue
        best, bo = None, 0.0
        for c in clusters:
            o = sum(max((weight[s] for s in g if s in c["top"]), default=0.0) for g in wg)
            if o > bo:
                best, bo = c, o
        st = set().union(*wg)
        if best is not None and bo >= MIN_OVERLAP:
            best["items"].append(items[k])
            best["stems"].update(st)
            best["top"] = {s for s, _ in best["stems"].most_common(8)}
        else:
            clusters.append({"items": [items[k]], "stems": Counter(st), "top": set(st)})
    return clusters


def eil_kandidat(g, top, nc, now):
    """Sprunghafte Berichterstattung: viele Redaktionen in wenigen Stunden, dazu ein Ereigniswort in mehreren Titeln.

    Nur ein Vorschlag. Ob es ein neues Ereignis ist oder das übliche Kriegsgeschehen, entscheidet die Wache."""
    ew = nc.get("eil_wache") or {}
    if not ew:
        return
    neu = [i for i in g if i["ts"] and now - i["ts"] <= timedelta(hours=ew.get("stunden", 3))]
    pubs = {pub_key(i["pub"]) for i in neu}
    rx = _rx(ew["muster"])
    treffer = {pub_key(i["pub"]) for i in neu if rx.search(i["title"])}
    if len(pubs) < ew.get("min_quellen", 5) or len(treffer) < ew.get("min_treffer", 3):
        return
    neu.sort(key=lambda i: i["ts"], reverse=True)
    EIL_PRUEFEN.append({"redaktionen": len(pubs), "tokens": top, "seit": min(i["ts"] for i in neu).isoformat(timespec="minutes"),
                        "titel": [f'{i["title"][:140]} ({i["pub"]}, {i["ts"]:%H:%M} UTC)' for i in neu[:8]]})


def score_clusters(items, cfg, now, history, kws, trends_g, trends_x, company_rx=None,
                   eil_frei=True):
    nc = cfg.get("news", {})
    max_age = timedelta(hours=nc.get("max_alter_stunden", 36))
    kats = [(name, _rx(k["muster"]), float(k.get("gewicht", 0))) for name, k in nc.get("kategorien", {}).items()]
    heikel_rx, sperre_rx = _rx(nc.get("heikel", "")), _rx(nc.get("sperre", ""))
    # Trendbegriffe aus lauter Allerweltswoertern ("Start in die Woche") zaehlen nicht
    g_trends = [(t, v, st) for t, v in trends_g if (st := trend_stems(t)) - WEAK_STEMS]
    x_trends = [(t, st) for t in trends_x if (st := trend_stems(t)) - WEAK_STEMS]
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

    excl = _rx(nc.get("ausschluss_titel", ""))
    if excl:  # Sammelmeldungen, Liveblogs, Podcasts, Wetter: kein eigenes Thema
        items = [i for i in items if not excl.search(i["title"].strip())]
    out = []
    for c in cluster(items, now, max_age):
        g = c["items"]
        titles = [i["title"] for i in g]
        if sperre_rx and any(sperre_rx.search(t) for t in titles):
            continue
        top = [s for s, _ in c["stems"].most_common(8)]
        topset = set(top)
        eil_kandidat(g, top, nc, now)
        blocked, wieder_ok = False, True
        for t, toks in recent:
            if len(topset & toks) >= 3:
                blocked = True
                if now - t < timedelta(hours=cfg.get("wiederholung_fruehestens_stunden", 0)):
                    wieder_ok = False
                g = [i for i in g if i["ts"] and i["ts"] > t]
        if blocked and not g:
            continue
        pubs = {pub_key(i["pub"]) for i in g}
        if len(pubs) < nc.get("min_quellen", 3):
            continue
        if company_rx and sum(1 for t in titles if company_rx(t)) > len(titles) / 2:
            continue  # Firmenthema: laeuft ueber den Finanzteil des Scouts
        tss = [i["ts"] for i in g if i["ts"]]
        age = (now - max(tss)).total_seconds() / 3600 if tss else 36.0
        rec = 3.0 if age < 3 else 2.0 if age < 6 else 1.0 if age < 12 else 0.0
        coverage = max((i.get("related", 0) for i in g), default=0)
        kat, kw_w = "Allgemein", 0.0
        best = 0
        for name, rx, w in kats:  # Kategorie nach Anzahl der Titel, die passen
            hits = sum(1 for t in titles if rx and rx.search(t))
            if hits > best:
                kat, kw_w, best = name, w, hits
        title_stems = [stems(t) for t in titles]

        def central(st):  # Trendbegriff steht in mindestens 40 % der Titel des Themas
            return st and sum(1 for ts_ in title_stems if st <= ts_) >= max(1, 0.4 * len(titles))

        gt = [t for t, v, st in g_trends if central(st)]
        xt = [t for t, st in x_trends if central(st)]
        kwmap, eil_pubs = {}, set()
        for i in g:
            for name, rx, w, e in kws:
                if rx.search(i["title"]):
                    kwmap[name] = (w, e)
                    if e and i["ts"] and now - i["ts"] < timedelta(hours=6):
                        eil_pubs.add(pub_key(i["pub"]))
        kscore = max((w for w, _ in kwmap.values()), default=0.0)
        score = (1.3 * min(len(pubs), 10) + 0.15 * min(coverage, 40) + rec + (4.0 if gt else 0.0)
                 + (3.0 if xt else 0.0) + kw_w + kscore)
        kl = cfg.get("kleinteilig") or {}
        klein = bool(kl) and sum(1 for t in titles if re.search(kl["muster"], t, re.I)) >= len(titles) / 2
        if klein:
            score *= kl["faktor"]
        heikel = None
        if heikel_rx:
            hits = [t for t in titles if heikel_rx.search(t)]
            if len(hits) >= max(1, math.ceil(len(titles) / 3)):
                heikel = "Gewalt, Tod, Krieg oder Justiz: strengere Regeln beim Schreiben"
        eil = (len(pubs) >= nc.get("eil_min_quellen", 6) and age < 6
               and (gt or xt or len(eil_pubs) >= 2) and kw_w >= 0 and not klein)
        min_score = nc.get("min_score", 14)
        if blocked and not (eil and wieder_ok):
            continue  # dasselbe Thema nur bei einer echten Wendung und nicht kurz nach dem ersten Reel
        if eil and not eil_frei:  # Wochenkontingent voll: laeuft als normales Tagesthema
            eil, score = False, max(score, min_score + 4)
        DEBUG.append((round(score, 1), len(pubs), kat, round(age, 1), (gt + xt)[:2], titles[0][:80]))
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
                    "urgency": urg, "sources": len(pubs), "trend": trend, "heikel": heikel, "kleinteilig": klein,
                    "tokens": top, "stichworte": [orig[s].most_common(1)[0][0] for s in top[:6] if s in orig],
                    "keywords": sorted(kwmap), "neue_entwicklung": blocked, "headlines": heads})
    order = {"EIL": 0, "HEUTE": 1, "WOCHE": 2}
    out.sort(key=lambda x: (order[x["urgency"]], -x["score"]))
    return out[: nc.get("top_n", 6)]
