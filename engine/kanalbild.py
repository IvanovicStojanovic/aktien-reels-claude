"""Kanal-Titelbild (Variante K in titelbild.py, S = dasselbe ohne Globus): für jedes Reel dieselbe Vorlage, kein Foto.

Oben Kanalname (bei Eilmeldungen dazu ein rotes Schild), darunter die Schlagzeile, unten der Globus mit dem
Land des Themas in Rot,
weitere Länder hell. Alles Wichtige liegt im Profilausschnitt 3:4 (y 240 bis 1680).
"""
import functools
import json
import math
import os
import re

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from globus import ASSETS, H, W, laender, lage, ringe, schrift

NAME = "LAGEBILD KOMPAKT"
OBEN, UNTEN, ROT, LEUCHTROT, RAND = (5, 10, 26), (13, 35, 80), (229, 32, 43), (255, 58, 52), (47, 123, 255)
LINKS, BREITE = 70, 940
TEXT_OBEN, TEXT_HOEHE, MAX_SCHRIFT, MAX_ZEILEN = 408, 540, 142, 4
RADIUS, MITTE_Y = 720, 1690          # Globus; das Land sitzt etwa auf Höhe 1290
KARTE = (8192, 4096)


def punkte(ring):
    p = np.asarray(ring, np.float64)
    return np.stack([(p[:, 0] + 180) / 360 * KARTE[0], (90 - p[:, 1]) / 180 * KARTE[1]], 1).astype(np.int32)


@functools.lru_cache(None)
def _welt():
    land, grenze = np.zeros(KARTE[::-1], np.uint8), np.zeros(KARTE[::-1], np.uint8)
    for f in json.load(open(os.path.join(ASSETS, "karten", "laender.json"), encoding="utf-8")):
        for poly in [f["c"]] if f["t"] == "Polygon" else f["c"]:
            q = punkte(poly[0])
            cv2.fillPoly(land, [q], 255, cv2.LINE_AA)
            cv2.polylines(grenze, [q], True, 255, 3, cv2.LINE_AA)
    return land, grenze


def erde(orte):
    """Globus als RGBA in voller Bildgröße, orte[0] steht im Blick."""
    lon, lat = lage(orte[0])[:2] if orte else (12, 48)
    lat0 = max(-60.0, min(40.0, lat - math.degrees(math.asin(400 / RADIUS))))
    land, grenze = _welt()
    rot, hell = np.zeros_like(land), np.zeros_like(land)
    for i, k in enumerate(orte):  # nur das erste Land rot, sonst sähen Gegner wie ein Gebiet aus
        for r in ringe(k):
            cv2.fillPoly(hell if i else rot, [punkte(r)], 255, cv2.LINE_AA)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    x, y = (xx + .5 - W / 2) / RADIUS, (MITTE_Y - yy - .5) / RADIUS
    r2 = x * x + y * y
    z, n = np.sqrt(np.clip(1 - r2, 0, 1)), math.radians(lat0)
    Y, Z = y * math.cos(n) + z * math.sin(n), z * math.cos(n) - y * math.sin(n)
    u = ((np.degrees(np.arctan2(x, Z)) + lon + 180) % 360) / 360 * KARTE[0]
    v = (90 - np.degrees(np.arcsin(np.clip(Y, -1, 1)))) / 180 * KARTE[1]

    def holen(m):
        return cv2.remap(m, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_REPLICATE).astype(np.float32)[:, :, None] / 255

    L, G, R, N = holen(land), holen(grenze), holen(rot), holen(hell)
    c = np.array((14, 40, 100), np.float32) * (1 - L) + np.array((74, 110, 170), np.float32) * L
    c = c * (1 - N) + np.array((176, 200, 236), np.float32) * N
    c = c * (1 - .6 * G) + np.array((18, 44, 100), np.float32) * .6 * G
    c *= np.clip(.5 + .75 * (-.3 * x + .55 * y + .75 * z), .35, 1.15)[:, :, None]
    schein = cv2.GaussianBlur((R[:, :, 0] * (r2 < 1)).astype(np.float32), (0, 0), 34)[:, :, None]
    c = c + np.array(LEUCHTROT, np.float32) * schein * .6
    c = c * (1 - R) + np.array(LEUCHTROT, np.float32) * (1 - .35 * G) * R
    f = np.clip(1 - z, 0, 1)[:, :, None] ** 3
    c = c * (1 - .5 * f) + np.array((90, 160, 255), np.float32) * f * .7
    a = np.clip((1 - np.sqrt(r2)) * RADIUS, 0, 1)
    return c, a[:, :, None], np.exp(-np.clip(np.sqrt(r2) - 1, 0, None) / .05)[:, :, None]


def ordnen(text, orte):
    """Höchstens drei bekannte Länder; steht eins mit Namen in der Schlagzeile, kommt es nach vorn (rot)."""
    orte = [k for k in orte or [] if k == "EU" or k in laender()][:3]
    klar = text.replace("*", "").lower()
    return sorted(orte, key=lambda k: k == "EU" or not re.search(rf"\b{re.escape(laender()[k]['name'].lower())}\b", klar))


def woerter(text):
    """[[(Teil, im Kasten?), ...], ...] je Wort; *...* darf mehrere Wörter umfassen."""
    w, rot = [[]], False
    for i, teil in enumerate(text.upper().split("*")):
        rot = i % 2 == 1
        for j, t in enumerate(teil.split(" ")):
            if j:
                w.append([])
            if t:
                w[-1].append((t, rot))
    return [x for x in w if x]


def _lang(wort, f):
    return sum(f.getlength(t) for t, _ in wort) + f.size * .14 * (len(wort) - 1)


def setzen(text, hoechst=MAX_SCHRIFT, platz=TEXT_HOEHE):
    """Größte Schrift, in der die Schlagzeile passt: (Größe, Zeilen)."""
    W_ = woerter(text)
    for s in range(hoechst, 59, -2):
        f, luecke, Z, x = schrift(s, 900, 100), s * .27, [[]], 0
        for w in W_:
            b = _lang(w, f)
            if Z[-1] and x + luecke + b > BREITE - 2 * s * .1:
                Z.append([])
                x = 0
            x += b + (luecke if Z[-1] else 0)
            Z[-1].append(w)
        if len(Z) <= MAX_ZEILEN and len(Z) * s * 1.06 <= platz and max(_lang(w, f) for w in W_) <= BREITE - 2 * s * .1:
            return s, Z
    raise ValueError("Schlagzeile zu lang für das Titelbild")


def schlagzeile(im, text, oben=TEXT_OBEN, **grenzen):
    s, Z = setzen(text, **grenzen)
    if oben is None:  # ohne Globus: mittig im Profilausschnitt
        oben = 1000 - len(Z) * s * .53
    d, f, luecke = ImageDraw.Draw(im), schrift(s, 900, 100), s * .27
    for i, zeile in enumerate(Z):
        y, x, stuecke = oben + s * .8 + i * s * 1.06, float(LINKS), []
        for w in zeile:
            for j, (t, rot) in enumerate(w):
                if j and w[j - 1][1] != rot:  # Satzzeichen nicht an den Kasten kleben
                    x += s * .14
                b = f.getlength(t)
                stuecke.append((x, x + b, t, rot))
                x += b
            x += luecke
        k = 0
        while k < len(stuecke):  # benachbarte rote Wörter teilen sich einen Kasten
            if stuecke[k][3]:
                e = k
                while e + 1 < len(stuecke) and stuecke[e + 1][3]:
                    e += 1
                d.rectangle((stuecke[k][0] - s * .1, y - s * .8, stuecke[e][1] + s * .1, y + s * .1), fill=ROT)
                k = e
            k += 1
        for a, _, t, _r in stuecke:
            d.text((a, y), t, font=f, fill=(255, 255, 255), anchor="ls")


def kopf(im, eil):
    d, f = ImageDraw.Draw(im), schrift(40, 800, 112)
    d.rectangle((LINKS, 292, LINKS + 12, 340), fill=ROT)
    d.text((LINKS + 32, 316), NAME, font=f, fill=(255, 255, 255), anchor="lm")
    if eil:
        f = schrift(38, 900, 112)
        b = f.getlength("EIL") + 44
        d.rectangle((LINKS + BREITE - b, 286, LINKS + BREITE, 346), fill=ROT)
        d.text((LINKS + BREITE - b / 2, 316), "EIL", font=f, fill=(255, 255, 255), anchor="mm")


def bauen(text, orte, ziel, eil=False, globus=True):
    orte = ordnen(text, orte)
    p = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    a = np.repeat(np.array(OBEN, np.float32) * (1 - p) + np.array(UNTEN, np.float32) * p, W, 1)
    if globus:
        c, m, schein = erde(orte)
        a = (a + np.array(RAND, np.float32) * schein * .75) * (1 - m) + c * m
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    kopf(im, eil)
    schlagzeile(im, text) if globus else schlagzeile(im, text, None, hoechst=190, platz=1000)
    im.save(ziel, quality=93)
    return ziel
