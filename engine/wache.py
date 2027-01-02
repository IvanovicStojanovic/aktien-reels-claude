#!/usr/bin/env python3
"""Eilmeldungs-Wache: zeigt, ob der Scout ein mögliches neues Großereignis gefunden hat (ohne KI).

  python3 engine/wache.py                      NICHTS oder die Vorschläge samt allem, was dazu schon lief
  python3 engine/wache.py melden "Ereignis" --tokens iran angriff israel     Ereignis vormerken, bevor ein Reel gestartet wird
  python3 engine/wache.py geprueft "Grund" --alle                            nichts Neues dabei, 3 Stunden nicht mehr zeigen

Pro Ereignis entsteht höchstens ein Reel: Was schon gemeldet oder geprüft ist (state/eilmeldungen.json), erscheint erst
wieder, wenn die Sperrzeit vorbei ist. Über eine echte Wendung zum selben Thema entscheidet Claude anhand der Titel.
"""
import argparse
import glob
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from historie import HISTORY, ROOT, load_json, save_json  # noqa: E402

MERKER = os.path.join(ROOT, "state", "eilmeldungen.json")
SPERRE = {"gemeldet": 3, "geprueft": 3}   # Stunden, in denen derselbe Vorschlag nicht noch einmal erscheint
GLEICH = 4                                # so viele gemeinsame Stichwörter (von 8) gelten als derselbe Vorschlag


def _ts(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00").replace(" UTC", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def vorschlaege(kandidaten, merker, now):
    """Vorschläge des Scouts ohne die, die vor Kurzem schon gemeldet oder geprüft wurden."""
    alt = [set(m["tokens"]) for m in merker if now - _ts(m["ts"]) < timedelta(hours=SPERRE.get(m["status"], 3))]
    return [k for k in kandidaten if not any(len(set(k["tokens"]) & a) >= min(GLEICH, len(a)) for a in alt)]


def zeigen(now):
    d = load_json(os.path.join(ROOT, "state", "candidates.json"), {})
    alter = (now - _ts(d["stand"])).total_seconds() / 60 if d.get("stand") else 1e9
    if alter > 45:
        print(f"ALT: Die Liste ist {alter:.0f} Minuten alt, der Scout lief nicht.")
        return 2
    merker = load_json(MERKER, [])
    neu = vorschlaege(d.get("eil_pruefen", []), merker, now)
    if not neu:
        print("NICHTS")
        return 0
    print("PRUEFEN")
    for k in neu:
        print(f"\n## {k['redaktionen']} Redaktionen, Stichwörter: {' '.join(k['tokens'])}")
        print("\n".join("  " + t for t in k["titel"]))
    print("\n# Was in den letzten 48 Stunden schon lief oder gerade entsteht")
    for h in load_json(HISTORY, []):
        if h.get("ts") and now - _ts(h["ts"]) < timedelta(hours=48):
            print(f"  {h['ts'][:16]} {h['status']}: {h['company']} ({h['id']})")
    for f in sorted(glob.glob(os.path.join(ROOT, "queue", "*.json"))):
        print("  in Arbeit:", os.path.basename(f)[:-5])
    for m in merker:
        if now - _ts(m["ts"]) < timedelta(hours=48):
            print(f"  {m['ts'][:16]} {m['status']}: {m['ereignis']}")
    return 0


def merken(status, ereignis, tokens, now):
    alt = [m for m in load_json(MERKER, []) if now - _ts(m["ts"]) < timedelta(days=7)]
    save_json(MERKER, alt + [{"ts": now.isoformat(timespec="seconds"), "status": status, "ereignis": ereignis, "tokens": tokens}])
    print(f"{status}: {ereignis}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    for name in ("melden", "geprueft"):
        p = sub.add_parser(name)
        p.add_argument("ereignis")
        p.add_argument("--tokens", nargs="+", default=[])
        p.add_argument("--alle", action="store_true", help="alle gerade angezeigten Vorschläge")
    a = ap.parse_args()
    jetzt = datetime.now(timezone.utc)
    if not a.cmd:
        sys.exit(zeigen(jetzt))
    if a.alle:
        liste = load_json(os.path.join(ROOT, "state", "candidates.json"), {}).get("eil_pruefen", [])
        for k in vorschlaege(liste, load_json(MERKER, []), jetzt):
            merken("geprueft", a.ereignis, k["tokens"], jetzt)
    if not a.tokens:
        sys.exit(0 if a.alle else "Bitte --tokens oder --alle angeben")
    merken({"melden": "gemeldet"}.get(a.cmd, a.cmd), a.ereignis, a.tokens, jetzt)
