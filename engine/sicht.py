#!/usr/bin/env python3
"""Sichtkontrolle durch Claude: offene Entwuerfe auflisten und das Ergebnis eintragen.

  python3 engine/sicht.py offen                  Entwuerfe ohne Sichtkontrolle, mit Bildbogen und Bildtexten
  python3 engine/sicht.py eintragen ID --ok
  python3 engine/sicht.py eintragen ID --problem "Szene 3: Text abgeschnitten" [--problem ...]
"""
import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from historie import load_json, save_json  # noqa: E402


def bildtexte(sc):
    t = [sc.get(k) for k in ("kicker", "label", "value", "title", "text", "sub") if sc.get(k)]
    t += [p.get("text") for p in sc.get("pills", [])]
    t += [f"{c.get('big')} / {c.get('small')}" for c in sc.get("cards", [])]
    t += [f"{r.get('label')}: {r.get('value')}" for r in sc.get("rows", [])]
    return [re.sub(r"\*", "", x) for x in t if x]


def offen():
    n = 0
    for f in sorted(glob.glob(os.path.join(ROOT, "drafts", "*.json"))):
        item = load_json(f, {})
        if item.get("sichtkontrolle") or not (item.get("technik") or {}).get("ok"):
            continue
        n += 1
        bogen = os.path.join(ROOT, "drafts", item["id"] + "_bogen.jpg")
        print(f"## {item['id']} ({item.get('urgency')}, {item.get('company')})")
        print(f"Bildbogen: {bogen if os.path.exists(bogen) else 'FEHLT'}")
        cover = bogen.replace("_bogen.jpg", "_cover.jpg")
        print(f"Cover: {cover if os.path.exists(cover) else 'fehlt (Instagram nimmt dann ein beliebiges Bild)'}")
        if item.get("titelbild_datei"):
            print(f"Eigenes Titelbild (wird gepostet): {os.path.join(ROOT, item['titelbild_datei'])}")
        exp = item.get("experiment") or {}
        if exp:
            print(f"Experiment: {exp.get('dimension')} = {exp.get('variante')}, gerendert in Stil {item.get('stil_benutzt')}"
                  + (" (NICHT umgesetzt, Ersatzstil)" if exp.get("umgesetzt") is False else ""))
        w = item["technik"].get("werte", {})
        print(f"Technik: {w.get('dauer')} s, {w.get('lautheit_lufs')} LUFS, Hinweise: {item['technik'].get('hinweise') or 'keine'}")
        for r in item.get("medien", []):
            print(f"Bild: {r}")
        for i, sc in enumerate(item["spec"]["scenes"], 1):
            m = sc.get("media") or sc.get("bg") or {}
            extra = f" (Bild: {m.get('kind')} {m.get('url') or m.get('commons') or m.get('query') or m.get('symbol') or m.get('countries')})" if m else ""
            print(f"Szene {i} [{sc.get('type')}]{extra}: " + " | ".join(bildtexte(sc)))
            for b in sc.get("beats", []):
                print(f"   gesprochen: {b.get('say')}")
        print()
    if not n:
        print("Keine offenen Entwürfe.")


def eintragen(item_id, ok, probleme):
    path = os.path.join(ROOT, "drafts", item_id + ".json")
    item = load_json(path, None)
    if item is None:
        sys.exit(f"Entwurf {item_id} nicht gefunden")
    if ok and probleme:
        sys.exit("Entweder --ok oder --problem, nicht beides")
    item["sichtkontrolle"] = {"ok": bool(ok), "probleme": probleme, "durch": "claude",
                              "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    save_json(path, item)
    print(json.dumps(item["sichtkontrolle"], ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("offen")
    e = sub.add_parser("eintragen")
    e.add_argument("id")
    e.add_argument("--ok", action="store_true")
    e.add_argument("--problem", action="append", default=[])
    a = ap.parse_args()
    offen() if a.cmd == "offen" else eintragen(a.id, a.ok, a.problem)
