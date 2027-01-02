#!/usr/bin/env python3
"""Eigenes Titelbild für ein Reel: Globus, ein großes freigestelltes Motiv, zwei bis fünf Wörter.

Feld im Auftrag (neben "spec"):
  "titelbild": {
    "oben": "7,50 €",                       Zahl oder Name, höchstens 12 Zeichen (nur Variante B)
    "zeilen": ["REZEPT WIRD", "*TEURER*"],  ein oder zwei Zeilen, *Wort* kommt in den gelben Kasten
    "land": ["DE"],                         Länder in Flaggenfarben (optional, wie bei "ort")
    "foto": {"commons": "File:...", "query": "..."},   optional, sonst das Foto der ersten Szene
    "umriss": [[0.17, 0.25], [0.82, 0.25], ...]        optional: Umriss des Motivs im Foto (0 bis 1)
  }
Ohne "umriss" wird automatisch freigestellt. Gelingt das nicht sauber oder ist "person": true gesetzt,
bleibt das Foto unverändert und füllt die Mitte. Schalter: config.json -> "titelbild": "K", "S", "A", "B", "C" oder "aus".

K = Kanal-Vorlage ohne Foto (engine/kanalbild.py), S = dasselbe ohne Globus. Gebraucht werden nur "zeilen"
(die Umbrüche setzt die Vorlage selbst) und "land" (das erste Land wird rot). Ohne "titelbild" im Auftrag
nimmt sie den Text und den Ort der ersten Szene.

  python3 engine/titelbild.py auftrag.json foto.jpg ziel.jpg [--variante B]
"""
import argparse
import datetime
import hashlib
import json
import os
import sys
import urllib.request
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from globus import GELB, H, ROT, TINTE, W, WEISS, Kamera, Welt, laender, lage, lonlat, schrift, v3, zwischen  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MODELL = os.environ.get("FREISTELL_MODELL") or os.path.join(ROOT, "modelle", "isnet-general-use.onnx")
MODELL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx"
MODELL_MD5 = "fc16ebd8b0c10d971d3513d564d01e29"
NACHT = (6, 9, 20)
REIHEN = {"welt": ("GEOPOLITIK", (255, 92, 84)), "geld": ("DEIN GELD", GELB), "marken": ("MARKEN", (86, 182, 255)),
          "erklaert": ("KURZ ERKLÄRT", (120, 230, 160)), "kurios": ("KURIOS", (255, 150, 60)),
          "woche": ("DIE WOCHE", (200, 160, 255))}
TAGE = ("MO", "DI", "MI", "DO", "FR", "SA", "SO")
MONATE = ("JANUAR FEBRUAR MÄRZ APRIL MAI JUNI JULI AUGUST SEPTEMBER OKTOBER NOVEMBER DEZEMBER").split()


# ----------------------------------------------------------------- Motiv
def _modell():
    if not os.path.exists(MODELL):
        os.makedirs(os.path.dirname(MODELL), exist_ok=True)
        urllib.request.urlretrieve(MODELL_URL, MODELL + ".teil")
        os.replace(MODELL + ".teil", MODELL)
    if hashlib.md5(open(MODELL, "rb").read()).hexdigest() != MODELL_MD5:
        os.remove(MODELL)
        raise RuntimeError("Freistell-Modell beschädigt")
    return MODELL


def maske(im):
    """Vordergrund als Maske 1024x1024, Werte 0 bis 1."""
    import onnxruntime as ort
    s = ort.InferenceSession(_modell(), providers=["CPUExecutionProvider"])
    x = np.asarray(im.resize((1024, 1024), Image.LANCZOS)).astype(np.float32)
    x = (x / max(1.0, float(x.max())) - 0.5).transpose(2, 0, 1)[None]
    m = s.run(None, {s.get_inputs()[0].name: x})[0][0, 0]
    return (m - m.min()) / (m.max() - m.min() + 1e-6)


def freistellen(im):
    """Motiv automatisch vom Hintergrund lösen. None, wenn das Ergebnis nicht sauber aussieht."""
    m = maske(im)
    halb, voll = float(((m > .1) & (m < .9)).mean()), float((m >= .9).mean())
    # Viel Halbdurchsichtiges heißt: das Modell war unsicher, Teile des Motivs fehlen.
    if voll < .08 or voll > .85 or halb > .12 * voll + .02:
        print(f"Freistellen nicht sauber (Motiv {voll:.0%}, unsicher {halb:.0%}), Foto bleibt ganz")
        return None
    m = np.clip((m - .25) / .6, 0, 1)
    return _mit_maske(im, Image.fromarray((m * 255).astype(np.uint8)).resize(im.size, Image.LANCZOS))


def nach_umriss(im, punkte):
    m = Image.new("L", (im.width * 2, im.height * 2))
    ImageDraw.Draw(m).polygon([(x * m.width, y * m.height) for x, y in punkte], fill=255)
    return _mit_maske(im, m.resize(im.size, Image.LANCZOS))


def _mit_maske(im, m):
    o = im.convert("RGBA")
    o.putalpha(m)
    return o.crop(m.point(lambda v: 255 if v > 60 else 0).getbbox())


# ----------------------------------------------------------------- Bausteine
def verlauf(im, punkte):
    a = np.interp(np.arange(H), [p[0] for p in punkte], [p[1] for p in punkte])[:, None, None]
    x = np.asarray(im.convert("RGB")).astype(np.float32)
    return Image.fromarray((x * (1 - a) + np.array(NACHT) * a).astype(np.uint8)).convert("RGBA")


def fuellend(im, hoehe, fokus=(.5, .5)):
    s = max(W / im.width, hoehe / im.height)
    im = im.resize((int(im.width * s + 1), int(im.height * s + 1)), Image.LANCZOS)
    x = int(min(max(0, im.width * fokus[0] - W / 2), im.width - W))
    y = int(min(max(0, im.height * fokus[1] - hoehe / 2), im.height - hoehe))
    return im.crop((x, y, x + W, y + hoehe))


def globus(land):
    land = [k for k in land if k == "EU" or k in laender()][:2]
    if len(land) == 2:
        a, b = lage(land[0]), lage(land[1])
        A, B = v3(a[0], a[1]), v3(b[0], b[1])
        lon, lat = lonlat(zwischen(A, B, .5))
        weite = float(np.degrees(np.arccos(np.clip(A @ B, -1, 1))))
        K = Kamera(lon, lat, min(1.5, max(.45, weite / 45)), 34, 960)
    elif land:
        lon, lat, g = lage(land[0])
        K = Kamera(lon, lat, min(1.5, max(.42, g / 22)), 44, 1000)
    else:
        K = Kamera(10, 48, .9, 40, 1000)
    welt = Welt()
    for k in land:
        welt.flagge(k)
    return Image.fromarray(K.bild(welt, [(k, 1) for k in sorted(land, key=lambda x: x != "EU")])).convert("RGBA")


def motiv_setzen(im, o):
    """Motiv groß in die Mitte, mit dünner heller Kante und weichem Schein."""
    s = min(1000 / o.width, 880 / o.height)
    if o.width / o.height > 1.6:  # breite Motive dürfen seitlich über den Rand
        s = min(1500 / o.width, 880 / o.height)
    o = o.resize((max(1, int(o.width * s)), max(1, int(o.height * s))), Image.LANCZOS)
    x, y = int((W - o.width) / 2), 1410 - o.height
    m = Image.new("L", im.size)
    m.paste(o.getchannel("A"), (x, y))
    schein = Image.new("RGBA", im.size, (150, 195, 255, 0))
    schein.putalpha(m.filter(ImageFilter.GaussianBlur(26)).point(lambda v: int(v * .55)))
    im.alpha_composite(schein)
    kante = Image.new("RGBA", im.size, (255, 255, 255, 0))
    kante.putalpha(m.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(1)))
    im.alpha_composite(kante)
    im.paste(o, (x, y), o)


def kopf(im, gross, farbe, klein):
    d, s = ImageDraw.Draw(im), 230
    while schrift(s, 900, 88).getlength(gross) > 900:
        s -= 2
    d.text((W / 2, 310), klein, font=schrift(40, 700, 112), fill=(226, 231, 242), anchor="mm")
    d.text((W / 2, 348 + s * .8), gross, font=schrift(s, 900, 88), fill=farbe, anchor="ms")


def schlagzeile(im, zeilen):
    """Jede Zeile so breit wie möglich, Unterkante innerhalb des Profilausschnitts; *Wort* im gelben Kasten."""
    d, Z = ImageDraw.Draw(im), []
    for z in zeilen:
        teile = [(x.strip(), i % 2 == 1) for i, x in enumerate(z.upper().split("*")) if x.strip()]
        s = 200
        while _breite(teile, s) > 980:
            s -= 2
        Z.append((teile, s))
    k = min(1, 350 / sum(s * .98 for _, s in Z))
    y = 1630 - sum(s * k * .98 for _, s in Z)
    for teile, s in Z:
        s = int(s * k)
        f, x = schrift(s, 900, 88), (W - _breite(teile, s)) / 2
        y += s * .98
        for t, kasten in teile:
            w = f.getlength(t)
            if kasten:
                d.rectangle((x, y - s * .8, x + w + 20, y + s * .1), fill=GELB)
                d.text((x + 10, y), t, font=f, fill=TINTE, anchor="ls")
                w += 20
            else:
                d.text((x, y), t, font=f, fill=WEISS, anchor="ls", stroke_width=5, stroke_fill=NACHT)
            x += w + s * .28


def _breite(teile, s):
    f = schrift(s, 900, 88)
    return sum(f.getlength(t) + (20 if k else 0) for t, k in teile) + s * .28 * (len(teile) - 1)


# ----------------------------------------------------------------- Zusammenbau
def pruefen(tb, variante="B"):
    """Probleme mit dem Feld "titelbild" (leer = passt)."""
    z = tb.get("zeilen") if isinstance(tb, dict) else None
    if variante in ("K", "S"):
        if not isinstance(z, list) or not z or not all(isinstance(x, str) and x.strip("* ") for x in z):
            return ["titelbild.zeilen braucht eine Schlagzeile"]
        if any(x.count("*") % 2 for x in z):
            return ["titelbild.zeilen: Sternchen immer paarweise"]
        import kanalbild
        try:
            kanalbild.setzen(" ".join(z))
        except ValueError as e:
            return [f"titelbild.zeilen: {e}"]
        return []
    if not isinstance(z, list) or not 1 <= len(z) <= 2 or not all(isinstance(x, str) and x.strip("* ") for x in z):
        return ["titelbild.zeilen braucht ein oder zwei Zeilen Text"]
    p = []
    if any(len(x.replace("*", "")) > 18 for x in z):
        p.append("titelbild.zeilen: höchstens 18 Zeichen je Zeile")
    if any(x.count("*") % 2 for x in z):
        p.append("titelbild.zeilen: Sternchen immer paarweise")
    if variante == "B" and not 1 <= len(str(tb.get("oben") or "")) <= 12:
        p.append("titelbild.oben: Zahl oder Name mit höchstens 12 Zeichen")
    if tb.get("umriss") is not None and not (isinstance(tb["umriss"], list) and len(tb["umriss"]) >= 3):
        p.append("titelbild.umriss braucht mindestens drei Punkte")
    return p


def kanal(item, ziel, variante="K"):
    """Kanal-Vorlage für jedes Reel, auch wenn der Auftrag kein Feld "titelbild" hat."""
    import kanalbild
    tb = item.get("titelbild")
    if not tb:
        erste = item["spec"]["scenes"][0]
        ort = next((b["ort"]["land"] for b in erste.get("beats") or [] if (b.get("ort") or {}).get("land")), None)
        tb = {"zeilen": [str(erste.get("text") or "").rstrip(". ")], "land": [ort] if ort else []}
    probleme = pruefen(tb, variante)
    if probleme:
        raise ValueError("; ".join(probleme))
    return kanalbild.bauen(" ".join(tb["zeilen"]), tb.get("land"), ziel, item.get("urgency") == "EIL", variante == "K")


def heute():
    return datetime.datetime.now(ZoneInfo("Europe/Berlin")).date()


def bauen(item, foto, ziel, variante="B", tag=None, ohne=None):
    """Baut das Titelbild. ohne = zweiter Pfad für dieselbe Fassung ohne Datum (nur Variante A)."""
    tb = item["titelbild"]
    probleme = pruefen(tb, variante)
    if probleme:
        raise ValueError("; ".join(probleme))
    reihe, farbe = REIHEN.get(item.get("reihe"), ("NEWS", ROT))
    if item.get("urgency") == "EIL":
        reihe, farbe = "EILMELDUNG", (255, 92, 84)
    src = Image.open(foto).convert("RGB")
    src.thumbnail((2400, 2400), Image.LANCZOS)
    if variante == "C":
        im = verlauf(fuellend(src, H, tb.get("fokus") or (.5, .45)),
                     [(0, .55), (430, .2), (700, 0), (1000, .05), (1300, .8), (1600, .95), (H, .98)])
        d, f = ImageDraw.Draw(im), schrift(38, 800, 112)
        b = f.getlength(reihe) / 2 + 20
        d.rounded_rectangle((W / 2 - b, 266, W / 2 + b, 334), 10, fill=ROT)
        d.text((W / 2, 301), reihe, font=f, fill=WEISS, anchor="mm")
    else:
        o = nach_umriss(src, tb["umriss"]) if tb.get("umriss") else None if tb.get("person") else freistellen(src)
        im = verlauf(globus(tb.get("land") or []), [(0, .55), (420, .35), (620, 0), (1200, .05), (1420, .75), (H, .98)])
        tag = tag or heute()
        oben = (reihe, farbe, f"{TAGE[tag.weekday()]}, {tag.day}. {MONATE[tag.month - 1]}") if variante == "A" else \
            (str(tb["oben"]).upper(), GELB, reihe)
        if o is None:  # Foto unverändert, läuft oben und unten ins Dunkle aus
            h = 1080
            f = fuellend(src, h, tb.get("fokus") or (.5, .25 if tb.get("person") else .5)).convert("RGBA")
            a = np.interp(np.arange(h), [0, 130, h - 200, h - 1], [0, 255, 255, 0]).astype(np.uint8)
            f.putalpha(Image.fromarray(a[:, None].repeat(W, 1)))
            im.alpha_composite(f, (0, 500))
        else:
            motiv_setzen(im, o)
        fassungen = [(ziel, oben)] + ([(ohne, (*oben[:2], ""))] if ohne and variante == "A" else [])
        for pfad, o3 in fassungen:
            x = im.copy()
            kopf(x, *o3)
            x = verlauf(x, [(0, 0), (1180, 0), (1400, .72), (1560, .93), (H, .98)])
            schlagzeile(x, tb["zeilen"])
            x.convert("RGB").save(pfad, quality=92)
        return ziel
    schlagzeile(im, tb["zeilen"])
    im.convert("RGB").save(ziel, quality=92)
    return ziel


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("auftrag")
    ap.add_argument("foto", help="bei K und S ohne Bedeutung, dann -")
    ap.add_argument("ziel")
    ap.add_argument("--variante", choices=["K", "S", "A", "B", "C"], default="K")
    a = ap.parse_args()
    auftrag = json.load(open(a.auftrag, encoding="utf-8"))
    print(kanal(auftrag, a.ziel, a.variante) if a.variante in ("K", "S") else bauen(auftrag, a.foto, a.ziel, a.variante))
