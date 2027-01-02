"""3D-Figuren und Effekte als fertige Bilder (assets/figuren/, erzeugt von engine/figuren3d/rendern.cjs).

Fahrzeuge liegen in 24 Blickrichtungen vor (alle 15 Grad im Uhrzeigersinn, 0 = nach rechts), feste Figuren in einer Ansicht,
Explosion, Rauch und Feuer als Bildfolge. Jede Figur steht mit weichem Schatten auf der Karte.
"""
import functools
import os

import cv2
import numpy as np
from PIL import Image

from animation_regeln import DREHBAR
from globus import ASSETS, einfuegen, klemm

ORDNER = os.path.join(ASSETS, "figuren")
# Breite im Bild im Verhältnis zur üblichen Größe: Trägerschiffe groß, einzelne Raketen klein
GROESSE = {"traeger": 1.35, "schiff": 1.25, "tanker": 1.25, "lng": 1.25, "kriegsschiff": 1.25, "uboot": 1.15, "zug": 1.3, "boot": 1.05, "bomber": 1.25,
           "transporter": 1.2, "flugzeug": 1.15, "jet": 1.0, "drohne": .8, "aufklaerer": 1.05, "rakete": .8, "abfangrakete": .7, "ballistisch": .95,
           "soldaten": 1.05, "menschen": 1.1, "kiste": .85, "container": .85, "lkw": .95, "militaerlkw": .95, "bus": .95}
STREIFEN = {"explosion": (30, 6), "luftexplosion": (24, 6), "rauch": (20, 5), "feuer": (16, 4)}   # Bilder, Spalten
FUSS = {"explosion": (.5, .70), "luftexplosion": (.5, .5), "rauch": (.52, .82), "feuer": (.5, .80)}   # Punkt im Bild, der am Ort steht


@functools.lru_cache(None)
def _blatt(name):
    return Image.open(os.path.join(ORDNER, name + ".webp")).convert("RGBA")


@functools.lru_cache(600)
def figur(name, grad=0, px=200):
    """Figur als RGBA. grad = Fahrtrichtung im Bild, im Uhrzeigersinn."""
    b = _blatt(name)
    if name in DREHBAR:
        s = b.width // 6
        i = round(grad / 15) % 24
        b = b.crop((i % 6 * s, i // 6 * s, i % 6 * s + s, i // 6 * s + s))
        rest = (grad - round(grad / 15) * 15)
        if abs(rest) > .5:
            b = b.rotate(-rest, Image.BICUBIC)
    return np.asarray(b.resize((px, px), Image.LANCZOS))


@functools.lru_cache(600)
def _schatten(name, grad, px):
    a = cv2.copyMakeBorder(figur(name, grad, px)[:, :, 3], 16, 16, 16, 16, cv2.BORDER_CONSTANT)
    a = cv2.GaussianBlur(a, (0, 0), 5 + px / 60)
    return np.dstack([np.zeros((*a.shape, 3), np.uint8), a])


def setze(a, name, p, px, grad=0, al=1.0, boden=None):
    """Figur mit der Mitte bei p. boden = Punkt am Boden darunter, wenn sie fliegt; False = ohne Schatten."""
    if al <= .01:
        return
    px, grad = int(round(px / 6) * 6), int(round(grad / 3) * 3) % 360
    if px < 12 or not (-px < p[0] < 1080 + px and -px < p[1] < 1920 + px):
        return
    if boden is not False:
        sch = _schatten(name, grad, px)
        q = (p[0] + px * .035, p[1] + px * .05) if boden is None else boden
        einfuegen(a, sch, q[0] - sch.shape[1] / 2, q[1] - sch.shape[0] / 2, (.62 if boden is None else .38) * al)
    einfuegen(a, figur(name, grad, px), p[0] - px / 2, p[1] - px / 2, al)


@functools.lru_cache(400)
def _bild(name, i, px, spiegel):
    n, sp = STREIFEN[name]
    b = _blatt(name)
    s = b.width // sp
    q = b.crop((i % sp * s, i // sp * s, i % sp * s + s, i // sp * s + s)).resize((px, px), Image.BICUBIC)
    return np.asarray(q)[:, ::-1] if spiegel else np.asarray(q)


def effekt(a, name, p, px, lauf, al=1.0, spiegel=False):
    """Bild der Folge bei lauf = 0..1, mit dem Fuß am Ort p."""
    if al <= .01 or lauf < 0 or not (-px < p[0] < 1080 + px and -px < p[1] < 1920 + px):
        return
    px, n = int(round(px / 6) * 6), STREIFEN[name][0]
    fx, fy = FUSS[name]
    einfuegen(a, _bild(name, min(n - 1, int(lauf * n)), px, spiegel), p[0] - px * (1 - fx if spiegel else fx), p[1] - px * fy, klemm(al))


def rauch(a, p, px, u, al=1.0, n=0):
    """Rauchsäule, die nicht aufhört: zwei versetzte Folgen blenden ineinander über."""
    lauf = u / 2.2 + .37 * n
    w = abs(1 - 2 * (lauf % 1))
    effekt(a, "rauch", p, px, lauf % 1, al * min(1, 2 * (1 - w)), n % 2 == 1)
    effekt(a, "rauch", p, px, (lauf + .5) % 1, al * min(1, 2 * w), n % 2 == 1)


def feuer(a, p, px, u, al=1.0, n=0):
    effekt(a, "feuer", p, px, (u / .9 + .31 * n) % 1, al, n % 2 == 1)
