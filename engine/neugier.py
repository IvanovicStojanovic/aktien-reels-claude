#!/usr/bin/env python3
"""Neugier: bewusst andere Stile ausprobieren und auswerten, was davon besser ankommt.

Ein Anteil der Reels (Einstellung "neugier" in config.json) ist ein Experiment. Pro Experiment
wird genau EINE Sache anders gemacht (z. B. Hook-Art oder Laenge), alles andere bleibt Standard.
Der Anteil sinkt mit der Zahl der Posts, geht aber nie unter anteil_min.

  python3 engine/neugier.py vorschlag [--id <reel-id>]   -> JSON fuer den Gehirn-Lauf
  python3 engine/neugier.py auswertung                   -> state/experimente.md

Der Gehirn-Lauf schreibt das Ergebnis von "vorschlag" als item["experiment"] in den Auftrag
(oder null, wenn dieses Reel kein Experiment ist) und setzt die Variante im Skript um.
"""
import hashlib
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from historie import load_json  # noqa: E402

STANDARD = {
    "anteil_start": 0.4, "anteil_min": 0.2, "posts_bis_min": 40, "min_posts_pro_variante": 3,
    "dimensionen": {},
}


def cfg():
    c = dict(STANDARD)
    c.update(load_json(os.path.join(ROOT, "config.json"), {}).get("neugier", {}))
    return c


def posts():
    tr = load_json(os.path.join(ROOT, "state", "tracker.json"), {"posts": {}})
    return list(tr["posts"].values())


def gepostet_anzahl():
    import glob
    return len(glob.glob(os.path.join(ROOT, "done", "*.json")))


def anteil(c, n):
    """Linear von anteil_start auf anteil_min bis posts_bis_min Posts."""
    if n >= c["posts_bis_min"]:
        return c["anteil_min"]
    return c["anteil_start"] - (c["anteil_start"] - c["anteil_min"]) * n / c["posts_bis_min"]


def zaehle(c):
    """Wie oft wurde jede Variante schon gepostet (inklusive Standard-Posts als Standardvariante)?"""
    import glob
    cnt = {d: {v: 0 for v in spec["varianten"]} for d, spec in c["dimensionen"].items()}
    for f in glob.glob(os.path.join(ROOT, "done", "*.json")):
        exp = load_json(f, {}).get("experiment") or {}
        for d, spec in c["dimensionen"].items():
            v = exp.get("variante") if exp.get("dimension") == d else spec["standard"]
            if v in cnt[d]:
                cnt[d][v] += 1
    return cnt


def zufall(key):
    """Reproduzierbarer Wert 0..1 aus der Reel-ID (gleicher Auftrag = gleiche Entscheidung)."""
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def vorschlag(reel_id):
    c = cfg()
    n = gepostet_anzahl()
    a = anteil(c, n)
    out = {"anteil": round(a, 2), "posts_bisher": n}
    if not c["dimensionen"] or zufall("ja:" + reel_id) >= a:
        out["experiment"] = None
        out["hinweis"] = "Kein Experiment: Standard nach state/lessons.md umsetzen."
        return out
    cnt = zaehle(c)
    # Am wenigsten getestete Nicht-Standard-Variante zuerst; Gleichstand per Reel-ID aufloesen.
    kandidaten = []
    for d, spec in c["dimensionen"].items():
        if spec.get("pausiert"):
            continue
        for v in spec["varianten"]:
            if v != spec["standard"]:
                kandidaten.append((cnt[d][v], zufall(f"{reel_id}:{d}:{v}"), d, v))
    _, _, d, v = min(kandidaten)
    spec = c["dimensionen"][d]
    out["experiment"] = {"dimension": d, "variante": v, "standard": spec["standard"],
                         "anleitung": spec["varianten"][v]}
    out["hinweis"] = ("Experiment: NUR diese eine Sache anders machen, alles andere wie Standard. "
                      "Fakten- und Qualitätsregeln gelten unverändert. Feld 'experiment' in den Auftrag übernehmen.")
    return out


def auswertung():
    c = cfg()
    rows = [p for p in posts() if (p.get("h24") or {}).get("reach") is not None]
    L = ["# Experimente (Neugier)", "",
         f"Anteil Experimente gerade: {anteil(c, gepostet_anzahl()) * 100:.0f} %. "
         f"Eine Variante gilt erst ab {c['min_posts_pro_variante']} Posts als belegt. "
         "Verglichen wird der Median nach 24 Stunden.", ""]
    if not rows:
        L += ["Noch keine Posts mit 24-Stunden-Zahlen.", ""]
    for d, spec in c["dimensionen"].items():
        gruppen = {}
        for p in rows:
            exp = p.get("experiment") or {}
            v = exp.get("variante") if exp.get("dimension") == d else spec["standard"]
            gruppen.setdefault(v, []).append(p["h24"])
        L += [f"## {spec.get('name', d)}", ""]
        basis = gruppen.get(spec["standard"], [])
        b_reach = statistics.median([h["reach"] for h in basis]) if basis else None
        for v in spec["varianten"]:
            g = gruppen.get(v, [])
            if not g:
                L.append(f"- {v}{' (Standard)' if v == spec['standard'] else ''}: noch nicht getestet")
                continue
            reach = statistics.median([h["reach"] for h in g])
            halte = [h["haltequote"] for h in g if h.get("haltequote") is not None]
            urteil = ""
            if v != spec["standard"] and b_reach:
                delta = (reach - b_reach) / b_reach * 100
                belegt = len(g) >= c["min_posts_pro_variante"] and len(basis) >= c["min_posts_pro_variante"]
                urteil = f", {'+' if delta >= 0 else ''}{delta:.0f} % gegenüber Standard" + (
                    " (belegt)" if belegt else " (noch zu wenig Posts)")
            L.append(f"- {v}{' (Standard)' if v == spec['standard'] else ''}: {len(g)} Posts, "
                     f"Median erreicht {reach:.0f}"
                     + (f", Haltequote {statistics.median(halte) * 100:.0f} %" if halte else "") + urteil)
        L.append("")
    L += ["## Für Claude", "",
          "Wenn eine Variante belegt deutlich besser ist (mindestens +20 %), wird sie in config.json zum neuen "
          "Standard und kommt in state/lessons.md. Belegt schlechtere Varianten aus der Liste nehmen.", ""]
    open(os.path.join(ROOT, "state", "experimente.md"), "w", encoding="utf-8").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "auswertung":
        auswertung()
    else:
        rid = sys.argv[sys.argv.index("--id") + 1] if "--id" in sys.argv else "ohne-id"
        print(json.dumps(vorschlag(rid), ensure_ascii=False, indent=1))
