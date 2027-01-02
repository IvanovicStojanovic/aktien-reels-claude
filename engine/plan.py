#!/usr/bin/env python3
"""Sendeplan: zwei feste Plätze am Tag, jeder Platz hat je Wochentag eine Reihe (config.json -> "plan").

  python3 engine/plan.py              -> Reihe für den nächsten Platz (JSON für den Gehirn-Lauf)
  python3 engine/plan.py --zeit 2026-12-27T14:20:00+01:00

Der Plan ist eine Vorliebe: Passt kein guter Kandidat zur Reihe, gewinnt das stärkste andere Thema.
"""
import glob
import json
import os
import statistics
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from historie import load_json  # noqa: E402

BERLIN = ZoneInfo("Europe/Berlin")
TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def platz(cfg, now):
    """Nächster Platz mit seiner Reihe, oder None ohne Plan. Morgens vor mittag_ab, danach Nachmittag;
    nach ende_ab gilt schon der Morgen des nächsten Tages."""
    p = cfg.get("plan") or {}
    if not p.get("aktiv"):
        return None
    t = now.astimezone(BERLIN)
    if t.hour >= p.get("ende_ab", 20):
        t, name = t + timedelta(days=1), "morgen"
    else:
        name = "morgen" if t.hour < p.get("mittag_ab", 12) else "nachmittag"
    tag = TAGE[t.weekday()]
    key = p[name][tag]
    r = p["reihen"][key]
    return {"datum": t.strftime("%Y-%m-%d"), "tag": tag, "platz": name, "reihe": key,
            "name": r["name"], "anleitung": r["anleitung"]}


def heikel_automatisch(cfg):
    """Heikle Themen (Krieg, Gewalt, Justiz) ohne Freigabe posten? config.json posten.heikel_automatisch."""
    return (cfg.get("posten") or {}).get("heikel_automatisch") is True


def passt(cfg, reihe, kandidat):
    """Passt ein Scout-Kandidat zur Reihe? Finanzkandidaten nach Firma, News nach Kategorie."""
    r = ((cfg.get("plan") or {}).get("reihen") or {}).get(reihe, {})
    if kandidat.get("heikel") and not heikel_automatisch(cfg):
        return False  # wird nicht automatisch gepostet, der Platz bliebe leer
    if kandidat.get("bereich") == "news":
        return kandidat.get("kategorie") in r.get("kategorien", [])
    if r.get("alltagsmarken"):
        return kandidat.get("company") in cfg.get("alltagsmarken", [])
    return bool(r.get("firmen"))


def gross(cfg, kandidat):
    """Große Nachricht: viele Redaktionen berichten. Bei Firmen zusätzlich ein starker Anlass und ein bekannter Name."""
    g = cfg.get("gross") or {}
    if not g or kandidat.get("kleinteilig"):
        return False
    n = kandidat.get("sources", 0)
    if kandidat.get("bereich") == "news":
        if kandidat.get("kategorie") in ("Sport", "Promi & Unterhaltung"):
            return False
        return n >= g["news_quellen"] or (bool(kandidat.get("trend")) and n >= g["news_quellen_mit_trend"])
    return (n >= g["firma_quellen"] and kandidat.get("company") in cfg.get("alltagsmarken", [])
            and any(k in g["firma_anlass"] for k in kandidat.get("keywords", [])))


def _ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00").replace("+0000", "+00:00"))


def gepostet_seit(now, tage):
    """Gepostete Aufträge der letzten Tage, älteste zuerst."""
    out = []
    for f in glob.glob(os.path.join(ROOT, "done", "*.json")):
        item = load_json(f, {})
        ts = (item.get("gepostet") or {}).get("ts")
        if ts and now - timedelta(days=tage) <= _ts(ts) <= now:
            out.append((_ts(ts), os.path.relpath(f, ROOT), item))
    return sorted(out, key=lambda x: x[0])


def eil_frei(cfg, now):
    """Ist das Wochenkontingent für Eilmeldungen noch offen?"""
    grenze = cfg.get("eil_max_pro_woche")
    return grenze is None or sum(1 for _, _, i in gepostet_seit(now, 7) if i.get("urgency") == "EIL") < grenze


def auflagen(ohne=""):
    """Zweite Auflagen in allen Ordnern: {Original-ID: ID der Auflage}. Verworfene (failed) zählen nicht."""
    out = {}
    for ordner in ("queue", "drafts", "done"):
        for f in glob.glob(os.path.join(ROOT, ordner, "*.json")):
            item = load_json(f, {})
            if item.get("auflage_von") and item.get("id") != ohne:
                out[item["auflage_von"]] = item.get("id", "")
    return out


def schwelle(z, posts):
    """Ab so vielen Aufrufen gilt ein Reel als besonders gut."""
    werte = [p["h24"]["views"] for p in sorted(posts, key=lambda p: p["gepostet"]) if (p.get("h24") or {}).get("views") is not None]
    werte = werte[-z["vergleich_reels"]:]
    return max(z["min_aufrufe"], round(z["faktor"] * statistics.median(werte))) if werte else z["min_aufrufe"]


def zweite_auflage(cfg, now):
    """Das stärkste neue Reel über der Schwelle, das noch keine zweite Auflage hat, oder None. Höchstens eine am Tag."""
    z = cfg.get("zweite_auflage") or {}
    if not z.get("aktiv"):
        return None
    posts = list((load_json(os.path.join(ROOT, "state", "tracker.json"), {}).get("posts") or {}).values())
    grenze, schon = schwelle(z, posts), auflagen()
    if any(i.startswith(now.astimezone(BERLIN).strftime("%Y-%m-%d")) for i in schon.values()):
        return None
    zahlen = {p["id"]: p for p in posts}
    gut = []
    for _, datei, item in gepostet_seit(now, z["max_alter_tage"]):
        p = zahlen.get(item.get("id")) or {}
        aufrufe = max(((p.get(s) or {}).get("views") or 0) for s in ("h6", "h24"))
        if aufrufe >= grenze and not item.get("auflage_von") and item["id"] not in schon:
            gut.append({"original": item["id"], "datei": datei, "thema": item.get("company"),
                        "aufrufe": aufrufe, "schwelle": grenze})
    return max(gut, key=lambda g: g["aufrufe"]) if gut else None


def main():
    cfg = load_json(os.path.join(ROOT, "config.json"), {})
    now = (datetime.fromisoformat(sys.argv[sys.argv.index("--zeit") + 1]) if "--zeit" in sys.argv
           else datetime.now(timezone.utc))
    out = platz(cfg, now)
    if out:
        out["eilmeldung_moeglich"] = eil_frei(cfg, now)
        out["zweite_auflage"] = zweite_auflage(cfg, now)
        if out["reihe"] == "woche":
            out["reels_der_woche"] = [{"datei": f, "thema": i.get("company")} for _, f, i in gepostet_seit(now, 7)]
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
