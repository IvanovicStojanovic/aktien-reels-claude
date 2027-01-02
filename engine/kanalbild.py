"""Kanal-Titelbild (Variante K in titelbild.py): für jedes Reel dieselbe Vorlage in der Marke „Lagebild kompakt“.

Ivan wählte am 02.01.2027 „3A: Hellblau, Rot nur als Akzent“. Oben Zeichen und Kanalname, darunter die Überschrift,
unten der Globus mit dem Land des Themas in Rot. Eilmeldungen sind dunkelblau. Kein Foto.
Alles Wichtige liegt im Profilausschnitt 3:4 (y 240 bis 1680).
"""
import functools
import json
import math
import os

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, features

from globus import ASSETS, H, W, laender, lage, ringe, schrift

NAME = "Lagebild kompakt"
OBEN = 240                            # Oberkante des Profilausschnitts
RADIUS, MX, MY, LAND_UEBER = 560, 620, OBEN + 1100, 130
TEXT_X, TEXT_Y, BREITE, TEXT_HOEHE, LAUF = 80, OBEN + 174, 920, 350, -4 / 138
GROSS, ZWEI_MIN, KLEIN = 138, 104, 64   # unter ZWEI_MIN lieber drei Zeilen
KARTE = (8192, 4096)
OHNE_LIGATUR = {"features": ["-liga"]} if features.check("raqm") else {}   # ohne libraqm gibt es keine Ligaturen


def _f(*c):
    return [tuple(int(x[i:i + 2], 16) for i in (0, 2, 4)) for x in c]


FELDER = ("oben", "unten", "meer", "land", "grenze", "akzent", "rand", "text", "name")
NORMAL = dict(zip(FELDER, _f("D9E6FB", "BBD1F5", "C2D6F7", "86A8DE", "DFEAFC", "E3122B", "FFFFFF", "0B2050", "466090")),
              schatten=.3)
EIL = dict(zip(FELDER, _f("1B4CC4", "0E338F", "0F3694", "7FA6EC", "1746B8", "FF2338", "86B2FF", "EEF4FF", "EEF4FF")),
           schatten=.4)


# ----------------------------------------------------------------- Globus
def punkte(ring):
    p = np.asarray(ring, np.float64)
    return np.stack([(p[:, 0] + 180) / 360 * KARTE[0], (90 - p[:, 1]) / 180 * KARTE[1]], 1).astype(np.int32)


@functools.lru_cache(None)
def _welt():
    """Flache Weltkarten: Relief, Land, Grenzen."""
    Image.MAX_IMAGE_PIXELS = None
    relief = np.asarray(Image.open(os.path.join(ASSETS, "globus", "erde.jpg")).convert("L"))
    relief = cv2.resize(relief, KARTE, interpolation=cv2.INTER_AREA)
    land, grenze = np.zeros(KARTE[::-1], np.uint8), np.zeros(KARTE[::-1], np.uint8)
    for f in json.load(open(os.path.join(ASSETS, "karten", "laender.json"), encoding="utf-8")):
        for poly in [f["c"]] if f["t"] == "Polygon" else f["c"]:
            q = punkte(poly[0])
            cv2.fillPoly(land, [q], 255, cv2.LINE_AA)
            cv2.polylines(grenze, [q], True, 255, 3, cv2.LINE_AA)
    return relief, land, grenze


def hintergrund(land, farben):
    """Verlauf und Globus als Bild mit Werten von 0 bis 1."""
    F = {k: np.array(v, np.float32) / 255 for k, v in farben.items() if k != "schatten"}
    lon, lat = lage(land)[:2] if land else (12, 48)
    lat0 = max(-55.0, min(40.0, lat - math.degrees(math.asin(LAND_UEBER / RADIUS))))
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    x, y = (xx + .5 - MX) / RADIUS, (MY - yy - .5) / RADIUS
    r2 = x * x + y * y
    z, n = np.sqrt(np.clip(1 - r2, 0, 1)), math.radians(lat0)
    Y, Z = y * math.cos(n) + z * math.sin(n), z * math.cos(n) - y * math.sin(n)
    u = ((np.degrees(np.arctan2(x, Z)) + lon + 180) % 360) / 360 * KARTE[0] - .5
    v = (90 - np.degrees(np.arcsin(np.clip(Y, -1, 1)))) / 180 * KARTE[1] - .5
    u, v = u.astype(np.float32), v.astype(np.float32)

    def holen(m):
        q = cv2.remap(m, u, v, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return q.astype(np.float32)[:, :, None] / 255

    T, L, G = (holen(m) for m in _welt())
    M = np.zeros(KARTE[::-1], np.uint8)
    for r in ringe(land) if land else []:
        cv2.fillPoly(M, [punkte(r)], 255, cv2.LINE_AA)
    M = holen(M)
    x, y, z, r = x[:, :, None], y[:, :, None], z[:, :, None], np.sqrt(r2)[:, :, None]
    al = np.clip((1 - r) * RADIUS, 0, 1)
    c = F["meer"] * (1 - L) + F["land"] * (.66 + .95 * T) * L
    c = c * (1 - .45 * G * L) + F["grenze"] * .45 * G * L
    c = c * (1 - M) + F["akzent"] * (.86 + .35 * T) * (1 - .25 * G) * M
    c = c * np.clip(.66 + .42 * (-.42 * x + .55 * y + .72 * z), .45, 1.06)
    f = (1 - z) ** 3
    c = c * (1 - .35 * f) + F["rand"] * .35 * f
    ys, xs = np.nonzero((M * al)[:, :, 0] > .5)
    if land and len(xs) < 2000:  # sehr kleines Land: roter Ring
        cx, cy = (xs.mean(), ys.mean()) if len(xs) else (MX, MY - LAND_UEBER)
        o = np.clip(5 - np.abs(np.hypot(xx - cx, yy - cy) - 62), 0, 1)[:, :, None]
        c = c * (1 - o) + F["akzent"] * o
    t = np.clip((yy - OBEN) / 1440, 0, 1)[:, :, None]
    a = F["oben"] * (1 - t) + F["unten"] * t
    licht = np.clip(.55 - .36 * (-.42 * x + .55 * y) / np.maximum(r, .01), 0, 1)
    a = a * (1 - farben["schatten"] * np.exp(-np.clip(r - 1, 0, None) / .07) * licht)
    a = a * (1 - al) + c * al
    return a + np.random.default_rng(1).normal(0, .004, (H, W, 1)).astype(np.float32)  # gegen Streifen im Verlauf


# ----------------------------------------------------------------- Überschrift
@functools.lru_cache(None)
def serife(s):
    f = ImageFont.truetype(os.path.join(ASSETS, "fonts", "SourceSerif4.ttf"), s)
    f.set_variation_by_axes([600, 60])
    return f


def _lang(text, s):
    return serife(s).getlength(text, **OHNE_LIGATUR) + LAUF * s * (len(text) - 1)


def _aufteilungen(w, n):
    if n == 1:
        yield [" ".join(w)]
        return
    for i in range(1, len(w) - n + 2):
        for rest in _aufteilungen(w[i:], n - 1):
            yield [" ".join(w[:i])] + rest


def setzen(text):
    """(Schriftgröße, Zeilen): zwei Zeilen, wenn es groß genug geht, sonst drei; möglichst gleich lang."""
    w = text.replace("*", "").split()
    if not w:
        raise ValueError("Überschrift fehlt")

    def groesse(Z, hoechst):
        return next((s for s in range(hoechst, KLEIN - 1, -2) if max(_lang(z, s) for z in Z) <= BREITE), 0)

    best = (0, [])
    for n, hoechst in ((2, GROSS), (3, int(TEXT_HOEHE / 3 / 1.02))) if len(w) > 1 else ((1, GROSS),):
        if n > len(w):
            continue
        Z = min(_aufteilungen(w, n), key=lambda Z: max(_lang(z, 100) for z in Z))
        s = groesse(Z, hoechst)
        if s > best[0]:
            best = (s, Z)
        if s >= ZWEI_MIN:
            break
    if not best[0]:
        raise ValueError("Überschrift zu lang für das Titelbild")
    return best


def schreiben(im, text, farbe):
    s, Z = setzen(text)
    d, f = ImageDraw.Draw(im), serife(s)
    for i, z in enumerate(Z):
        y = TEXT_Y + s * .86 + i * s * 1.02
        for j, ch in enumerate(z):  # einzeln wegen der engen Laufweite, Abstände der Buchstabenpaare bleiben
            d.text((TEXT_X + _lang(z[:j + 1], s) - f.getlength(ch), y), ch, font=f, fill=farbe, anchor="ls")


def kopf(im, farben, eil):
    z = Image.open(os.path.join(ASSETS, "marke", "zeichen_kopfzeile.png")).convert("RGBA").resize((58, 58), Image.LANCZOS)
    im.paste(z, (84, OBEN + 97 - 29), z)
    d = ImageDraw.Draw(im)
    d.text((84 + 58 + 16, OBEN + 97), NAME, font=schrift(34, 600, 104), fill=farben["name"], anchor="lm")
    if eil:
        d.text((W - 84, OBEN + 97), "Eilmeldung", font=schrift(34, 700, 104), fill=(255, 255, 255), anchor="rm")


def bauen(text, orte, ziel, eil=False):
    """orte: Länderkürzel, das erste bekannte wird rot."""
    land = next((k for k in orte or [] if k == "EU" or k in laender()), None)
    farben = EIL if eil else NORMAL
    im = Image.fromarray((np.clip(hintergrund(land, farben), 0, 1) * 255).astype(np.uint8))
    kopf(im, farben, eil)
    schreiben(im, text, farben["text"])
    im.save(ziel, quality=95, subsampling=0)
    return ziel
