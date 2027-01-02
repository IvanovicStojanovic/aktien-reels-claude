#!/usr/bin/env python3
"""Neugier: bewusst andere Stile ausprobieren und auswerten, was davon besser ankommt.

40 % der Reels sind ein Experiment (Ivan, 29.12.2026), und man muss es sehen. Seit dem 02.01.2027 steht der Globus-Stil
fest, Look und Animation pausieren deshalb in config.json, variiert wird die Erzählweise. Eilmeldungen zählen nicht mit.
Es gilt eine feste Quote über die geposteten Reels, kein Zufall. Pro Experiment ist genau EINE Sache anders.

  python3 engine/neugier.py vorschlag [--id <reel-id>]   -> JSON fuer den Gehirn-Lauf
  python3 engine/neugier.py auswertung                   -> state/experimente.md

Der Gehirn-Lauf schreibt das Ergebnis von "vorschlag" als item["experiment"] in den Auftrag (oder null).
Look und Animation setzt engine/produce.py selbst um. Fehlt ein fälliges Experiment im Auftrag, ergänzt es
produce.py (Funktion umsetzen). Ausschalten für ein einzelnes Reel: "experiment_aus": true im Auftrag.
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
    "anteil_start": 0.4, "anteil_min": 0.4, "posts_bis_min": 40, "ab": "2026-12-30", "min_posts_pro_variante": 3,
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


def gemacht(item):
    """Experiment eines Auftrags, wenn es im Video auch wirklich umgesetzt wurde."""
    exp = item.get("experiment") or {}
    return {} if exp.get("umgesetzt") is False else exp


def zaehle(c):
    """Wie oft wurde jede Variante schon gepostet (inklusive Standard-Posts als Standardvariante)?"""
    import glob
    cnt = {d: {v: 0 for v in spec["varianten"]} for d, spec in c["dimensionen"].items()}
    for f in glob.glob(os.path.join(ROOT, "done", "*.json")):
        exp = gemacht(load_json(f, {}))
        for d, spec in c["dimensionen"].items():
            v = exp.get("variante") if exp.get("dimension") == d else spec["standard"]
            if v in cnt[d]:
                cnt[d][v] += 1
    return cnt


def stand(c, ohne=""):
    """(Reels, sichtbare Experimente) seit dem Start der Quote."""
    import glob
    items = [load_json(f, {}) for f in glob.glob(os.path.join(ROOT, "done", "*.json"))
             if os.path.basename(f)[:10] >= c["ab"] and os.path.basename(f) != ohne + ".json"]
    items = [i for i in items if i.get("urgency") != "EIL"]
    sichtbar = [i for i in items if (c["dimensionen"].get(gemacht(i).get("dimension")) or {}).get("sichtbar")]
    return len(items), len(sichtbar)


def zufall(key):
    """Reproduzierbarer Wert 0..1 aus der Reel-ID (gleicher Auftrag = gleiche Entscheidung)."""
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def waehle(c, reel_id, nur_technik=False):
    """Nächste Variante: erst alle sichtbaren reihum, bis jede oft genug lief, dann die am wenigsten getestete."""
    cnt, kandidaten = zaehle(c), []
    for nr, (d, spec) in enumerate(c["dimensionen"].items()):
        if spec.get("pausiert") or (nur_technik and not spec.get("technik")):
            continue
        dran = sum(n for v, n in cnt[d].items() if v != spec["standard"])
        for v in spec["varianten"]:
            if v != spec["standard"]:
                neu = spec.get("sichtbar") and cnt[d][v] < c["min_posts_pro_variante"]
                kandidaten.append((not neu, dran, cnt[d][v], nr, zufall(f"{reel_id}:{d}:{v}"), d, v))
    if not kandidaten:
        return None
    d, v = min(kandidaten)[-2:]
    return {"dimension": d, "variante": v, "standard": c["dimensionen"][d]["standard"], "anleitung": c["dimensionen"][d]["varianten"][v]}


def faellig(c, reel_id=""):
    n, e = stand(c, reel_id)
    return e + 1e-9 < anteil(c, gepostet_anzahl()) * (n + 1)


def vorschlag(reel_id):
    c = cfg()
    n, e = stand(c, reel_id)
    out = {"anteil": round(anteil(c, gepostet_anzahl()), 2), "seit": c["ab"], "reels": n, "experimente": e}
    out["experiment"] = waehle(c, reel_id) if faellig(c, reel_id) else None
    if out["experiment"] is None:
        out["hinweis"] = "Kein Experiment: Standard nach state/lessons.md umsetzen."
        return out
    out["hinweis"] = ("Experiment: NUR diese eine Sache anders machen, alles andere wie Standard. Fakten- und "
                      "Qualitätsregeln und das Erfolgsmuster gelten unverändert. Feld 'experiment' in den Auftrag übernehmen. Bei einer Eilmeldung stattdessen null.")
    if c["dimensionen"][out["experiment"]["dimension"]].get("technik"):
        out["hinweis"] += (" Look und Animation setzt der Code um. Je Satz die Felder wie im Stil blau angeben "
                           "(foto, film, schild, zahl, wichtig), auch in der Reihe welt.")
    return out


def umsetzen(item, stil):
    """(Stil, Seitenwechsel) fürs Rendern. Trägt ein fälliges Experiment nach, wenn es im Auftrag fehlt."""
    c = cfg()
    if not item.get("experiment") and not item.get("experiment_aus") and not item.get("stil") and item.get("urgency") != "EIL" and item["id"][:10] >= c["ab"] and faellig(c, item["id"]):
        exp = waehle(c, item["id"], nur_technik=True)
        if exp:
            item["experiment"] = dict(exp, vom_programm=True)
    exp = item.get("experiment") or {}
    spec = c["dimensionen"].get(exp.get("dimension")) or {}
    technik = spec.get("technik") or {}
    if spec.get("pausiert") or exp.get("variante") not in technik:
        return stil, ""
    t = technik[exp["variante"]]
    return t["stil"], t.get("wechsel", "")


def auswertung():
    c = cfg()
    rows = [p for p in posts() if (p.get("h24") or {}).get("reach") is not None]
    L = ["# Experimente (Neugier)", "",
         f"Anteil Experimente gerade: {anteil(c, gepostet_anzahl()) * 100:.0f} %. "
         f"Eine Variante gilt erst ab {c['min_posts_pro_variante']} Posts als belegt. "
         "Verglichen wird der Median nach 24 Stunden.", "",
         "Seit {}: {} Reels, davon {} mit sichtbar anderem Look, anderer Animation oder anderem Format.".format(c["ab"], *stand(c)), ""]
    if not rows:
        L += ["Noch keine Posts mit 24-Stunden-Zahlen.", ""]
    for d, spec in c["dimensionen"].items():
        if spec.get("pausiert"):
            continue
        gruppen = {}
        # Look, Animation und Format nur mit Reels seit dem Start vergleichen, davor sah der Standard anders aus.
        for p in (x for x in rows if not spec.get("sichtbar") or str(x.get("id", ""))[:10] >= c["ab"]):
            exp = gemacht(p)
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
