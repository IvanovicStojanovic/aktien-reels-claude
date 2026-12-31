"""Stil v4: die Erde als Bühne.

Eine Kamera fliegt ohne Schnitt über den Globus, Länder leuchten in ihren Flaggenfarben, Fotos stehen als Karten
mit Namensschild davor. Gerechnet wird mit numpy und OpenCV, ohne Grafikkarte.

Aufruf nur über render.py (--stil v4). Optionales Feld je Szene im Auftrag:
  "ort": {"land": "NL"}                      Kamera fliegt hin, Land in Flaggenfarben ("EU" = alle EU-Länder)
  "ort": {"land": "NL", "lon": 5.4, "lat": 51.4}   zusätzlich ein Punkt auf der Karte
  "ort": {"land": "US", "pfeil": "NL"}       Bogen von Land zu Land
Szenen ohne "ort" zeigen das Foto groß, der Globus dreht sich ruhig dahinter.
"""
import functools
import json
import math
import os
import re
import wave

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

cv2.setNumThreads(0)  # sonst hängen die Prozesse nach dem Abzweigen; gerechnet wird je Bild auf einem Kern
W, H = 1080, 1920
HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "assets")
GELB, ROT, TINTE, WEISS = (255, 214, 10), (214, 40, 40), (14, 16, 24), (250, 250, 248)
EU = ("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE").split()
CAPTION_Y = 412       # Grundlinie der Untertitel
FLUG = 1.15           # Dauer eines Kameraflugs


# ----------------------------------------------------------------- Rechnen
def klemm(p):
    return min(1.0, max(0.0, p))


def ease(p):
    return 1 - (1 - klemm(p)) ** 3


def _effekte():
    """Stärke der Effekte: REEL_EFFEKTE oder config.json -> effekte.staerke (1 = voll, 0 = fast ruhig)."""
    wert = os.environ.get("REEL_EFFEKTE")
    if wert is None:
        with open(os.path.join(HERE, "..", "config.json"), encoding="utf-8") as f:
            wert = (json.load(f).get("effekte") or {}).get("staerke", 1.0)
    return klemm(float(wert))


EFFEKT = _effekte()


def weich(p):
    p = klemm(p)
    return p * p * p * (p * (6 * p - 15) + 10)


def feder(p):
    p = klemm(p)
    return 1 + 2.2 * (p - 1) ** 3 + 1.2 * (p - 1) ** 2


def v3(lon, lat, r=1.0):
    a, b = math.radians(lon), math.radians(lat)
    return np.array([math.cos(b) * math.cos(a), math.cos(b) * math.sin(a), math.sin(b)]) * r


def lonlat(x):
    return math.degrees(math.atan2(x[1], x[0])), math.degrees(math.asin(max(-1.0, min(1.0, x[2]))))


def zwischen(a, b, s):
    """Punkt auf dem Großkreis zwischen zwei Einheitsvektoren."""
    w = math.acos(max(-1.0, min(1.0, float(a @ b))))
    if w < 1e-4:
        return a * (1 - s) + b * s
    return (math.sin((1 - s) * w) * a + math.sin(s * w) * b) / math.sin(w)


# ----------------------------------------------------------------- Länder
@functools.lru_cache(None)
def laender():
    iso = json.load(open(os.path.join(ASSETS, "globus", "iso.json"), encoding="utf-8"))
    alle = {f["iso"]: f for f in json.load(open(os.path.join(ASSETS, "karten", "laender.json"), encoding="utf-8"))}
    return {k: alle[v] for k, v in iso.items() if v in alle}


def kasten(r):
    p = np.asarray(r)
    return [p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()]


@functools.lru_cache(None)
def ringe(land):
    """Umrisse des Kernlands: größte Fläche plus alles in der Nähe (ohne Übersee, Alaska, Hawaii)."""
    if land == "EU":
        return [r for k in EU if k in laender() for r in ringe(k)]
    f = laender()[land]
    alle = [p[0] for p in f["c"]] if f["t"] == "MultiPolygon" else [f["c"][0]]
    alle.sort(key=lambda r: -(lambda b: (b[2] - b[0]) * (b[3] - b[1]))(kasten(r)))
    box, drin, rest = kasten(alle[0]), [alle[0]], alle[1:]
    while True:
        neu = [r for r in rest if (lambda b: b[0] <= box[2] + 2.5 and b[2] >= box[0] - 2.5
                                   and b[1] <= box[3] + 2.5 and b[3] >= box[1] - 2.5)(kasten(r))]
        if not neu:
            return drin
        for r in neu:
            b = kasten(r)
            box = [min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3])]
        drin += neu
        rest = [r for r in rest if not any(r is n for n in neu)]


@functools.lru_cache(None)
def lage(land):
    """Mitte und Ausdehnung (in Grad) eines Landes."""
    if land == "EU":
        return 11.0, 50.0, 30.0
    b = [kasten(r) for r in ringe(land)]
    x0, y0, x1, y1 = min(q[0] for q in b), min(q[1] for q in b), max(q[2] for q in b), max(q[3] for q in b)
    lat = (y0 + y1) / 2
    return (x0 + x1) / 2, lat, max(1.5, y1 - y0, (x1 - x0) * math.cos(math.radians(lat)))


@functools.lru_cache(None)
def flaggenbild(land):
    p = os.path.join(ASSETS, "globus", "flaggen", land.lower() + ".png")
    return np.asarray(Image.open(p).convert("RGB")) if os.path.exists(p) else None


class Welt:
    def __init__(self):
        Image.MAX_IMAGE_PIXELS = None
        t = np.asarray(Image.open(os.path.join(ASSETS, "globus", "erde.jpg")).convert("RGB"))
        self.stufen = [t]
        for _ in range(2):
            t = cv2.resize(t, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
            self.stufen.append(t)
        self.flaggen, self.klein = {}, {}
        r = np.random.default_rng(3)
        self.sterne = np.zeros((H, W, 3), np.uint8)
        self.sterne[:] = (3, 5, 12)
        for _ in range(260):
            q = int(r.integers(30, 150))
            cv2.circle(self.sterne, (int(r.integers(W)), int(r.integers(H))), 1, (q, q, min(255, q + 20)), -1, cv2.LINE_AA)

    def flagge(self, land):
        """Bild der Landesform, gefüllt mit der Flagge, mit weißer Kante und durchscheinendem Gelände."""
        if land in self.flaggen:
            return
        P = [np.asarray(r, np.float64) for r in ringe(land)]
        lo, hi = min(p[:, 0].min() for p in P), max(p[:, 0].max() for p in P)
        la, lb = min(p[:, 1].min() for p in P), max(p[:, 1].max() for p in P)
        rand = 0.03 * max(hi - lo, lb - la)
        lo, hi, la, lb = lo - rand, hi + rand, la - rand, lb + rand
        k = min(300, 2600 / max(hi - lo, lb - la))
        w, h = int((hi - lo) * k), int((lb - la) * k)
        Q = [np.stack([(p[:, 0] - lo) * k * 8, (lb - p[:, 1]) * k * 8], 1).astype(np.int32) for p in P]
        maske, kante = np.zeros((h, w), np.uint8), np.zeros((h, w), np.uint8)
        dick = max(2, int(max(w, h) / 260))
        for q in Q:
            cv2.fillPoly(maske, [q], 255, cv2.LINE_AA, 3)
            cv2.polylines(kante, [q], True, 255, dick, cv2.LINE_AA, 3)
        fl = flaggenbild(land)
        f = np.full((h, w, 3), GELB, np.uint8) if fl is None else cv2.resize(fl, (w, h), interpolation=cv2.INTER_AREA)
        T = self.stufen[0]
        s = T.shape[1] / 360
        x = ((np.arange(w) / k + lo + 180) * s).astype(int) % T.shape[1]
        y = np.clip(((90 - lb + np.arange(h) / k) * s).astype(int), 0, T.shape[0] - 1)
        g = cv2.GaussianBlur(T[y[:, None], x[None]].astype(np.float32).mean(2), (0, 0), 1.5)
        g = g / max(1.0, float(np.median(g[maske > 0])))
        f = np.clip(f * np.clip(0.62 + 0.38 * g, 0.5, 1.25)[:, :, None], 0, 255).astype(np.uint8)
        f = np.where(kante[:, :, None] > 0, np.uint8(250), f)
        self.flaggen[land] = (lo, lb, k, np.dstack([f, np.maximum((maske * 0.86).astype(np.uint8), kante)]))

    def flagge_in(self, land, ppg):
        """Flaggenbild passend zur Auflösung im Bild (Pixel pro Grad), sonst flimmert es aus der Ferne."""
        lo, lb, k, o = self.flaggen[land]
        v = max(1, int(k / ppg / 1.6))
        if v > 1:
            if (land, v) not in self.klein:
                self.klein[land, v] = cv2.resize(o, None, fx=1 / v, fy=1 / v, interpolation=cv2.INTER_AREA)
            o, k = self.klein[land, v], k / v
        return lo, lb, k, o


# ----------------------------------------------------------------- Kamera
class Kamera:
    """Blickt auf (lon, lat) aus Abstand d (Erdradien), um neig Grad zum Horizont gekippt; cy = Bildhöhe des Ziels."""

    def __init__(self, lon, lat, d, neig, cy, f=1500):
        T = v3(lon, lat)
        a = math.radians(lon)
        ost = np.array([-math.sin(a), math.cos(a), 0.0])
        nord, n = np.cross(T, ost), math.radians(neig)
        self.P = T + d * (T * math.cos(n) - nord * math.sin(n))
        self.z = (T - self.P) / np.linalg.norm(T - self.P)
        self.x = np.cross(nord, T)
        self.x /= np.linalg.norm(self.x)
        self.y = np.cross(self.x, self.z)
        self.f, self.cy, self.d = f, cy, d

    def punkt(self, lon, lat, hoehe=0.0):
        q = v3(lon, lat, 1 + hoehe)
        r = q - self.P
        z = float(r @ self.z)
        sicht = float(q @ self.P) > 1.0 or hoehe > 0.02
        return W / 2 + self.f * (r @ self.x) / z, self.cy - self.f * (r @ self.y) / z, bool(z > 0 and sicht)

    def bild(self, welt, flaggen=()):
        # Geometrie in halber Auflösung, Textur in voller
        yy, xx = np.mgrid[0:H // 2, 0:W // 2].astype(np.float32)
        dx, dy = (xx * 2 + .5 - W / 2) / self.f, -(yy * 2 + .5 - self.cy) / self.f
        D = [self.z[i] + dx * self.x[i] + dy * self.y[i] for i in range(3)]
        n = np.sqrt(D[0] ** 2 + D[1] ** 2 + D[2] ** 2)
        D = [q / n for q in D]
        P = self.P
        b = D[0] * P[0] + D[1] * P[1] + D[2] * P[2]
        cc = float(P @ P) - 1
        disc = b * b - cc
        hit = (disc > 0) & (b < 0)
        t = -b - np.sqrt(np.maximum(disc, 0))
        X = [P[i] + t * D[i] for i in range(3)]
        lat = np.degrees(np.arcsin(np.clip(X[2], -1, 1)))
        lon0, _ = lonlat(P / np.linalg.norm(P))
        A = math.radians(lon0)  # Länge relativ zur Bildmitte, damit es keine Naht gibt
        rel = np.degrees(np.arctan2(-X[0] * math.sin(A) + X[1] * math.cos(A), X[0] * math.cos(A) + X[1] * math.sin(A)))

        def gross(m):
            return cv2.resize(m.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)

        ppg = self.f * math.pi / 180 / max(0.02, float(self.d))
        T = welt.stufen[0 if ppg > 24 else 1 if ppg > 12 else 2]
        th, tw = T.shape[:2]
        s = tw / 360
        if hit.any():
            lo, hi = float(rel[hit].min()) - 1, float(rel[hit].max()) + 1
            la, lb = float(lat[hit].min()) - 1, float(lat[hit].max()) + 1
        else:
            lo, hi, la, lb = 0, 1, 0, 1
        x0, x1 = int(math.floor((lo + lon0 + 180) * s)), int((hi + lon0 + 180) * s) + 2
        y0, y1 = max(0, int((90 - lb) * s)), min(th, int((90 - la) * s) + 2)
        x1 = min(x1, x0 + tw)
        q = x0 % tw
        S = T[y0:y1, q:q + x1 - x0] if q + x1 - x0 <= tw else \
            np.concatenate([T[y0:y1, q:], T[y0:y1, :x1 - x0 - (tw - q)]], 1)
        rel_, lat_ = gross(np.where(hit, rel, 0)), gross(np.where(hit, lat, 0))
        mx, my = (rel_ + lon0 + 180) * s - x0 - .5, (90 - lat_) * s - y0 - .5
        if max(S.shape[:2]) > 32000:
            raise ValueError("Kartenausschnitt zu groß")
        img = cv2.remap(S, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
        for land, al in flaggen:
            if al <= 0.01:
                continue
            olo, olb, k, o = welt.flagge_in(land, ppg)
            L = (rel_ + lon0 - olo + 540) % 360 - 180
            q = cv2.remap(o, (L * k - .5).astype(np.float32), ((olb - lat_) * k - .5).astype(np.float32),
                          cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
            a = q[:, :, 3:].astype(np.float32) * (al / 255)
            img = img * (1 - a) + q[:, :, :3] * a
        # Licht, Dunst am Horizont, Atmosphäre
        cosi = -(D[0] * X[0] + D[1] * X[1] + D[2] * X[2])
        dunst = gross(np.where(hit, np.clip(1 - cosi * 2.6, 0, 1) ** 2, 1))[:, :, None]
        licht = gross(np.where(hit, np.clip(.62 + .5 * np.clip(cosi, 0, 1), 0, 1.08), .6))[:, :, None]
        nb = np.sqrt(np.maximum(float(P @ P) - b * b, 0))
        kante = np.clip((1 - nb) * self.f / max(.2, float(np.linalg.norm(P))) / 2 + .5, 0, 1) * (b < 0)
        m = gross(kante)[:, :, None]
        gl = np.where(hit, 0, np.exp(-(nb - 1) / (.012 + .03 * min(1, self.d)))) \
            * np.clip(-b / max(.05, .5 * math.sqrt(max(cc, 1e-4))), 0, 1)
        gl = gross(gl)[:, :, None]
        blau = np.array([70, 140, 255], np.float32)
        img = img * licht * (1 - .55 * dunst) + blau * .5 * dunst
        img = img * m + welt.sterne.astype(np.float32) * (1 - m) + blau * gl * .95 * (1 - m)
        return np.clip(img, 0, 255).astype(np.uint8)


# ----------------------------------------------------------------- Bausteine
@functools.lru_cache(None)
def schrift(s, w=800, b=100):
    f = ImageFont.truetype(os.path.join(ASSETS, "fonts", "Archivo.ttf"), s)
    f.set_variation_by_axes([w if b"eight" in x["name"] else b for x in f.get_variation_axes()])
    return f


def einfuegen(a, im, x, y, al=1.0):
    x, y = int(round(x)), int(round(y))
    h, w = im.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0 or al <= .01:
        return
    s = im[y0 - y:y1 - y, x0 - x:x1 - x]
    q = s[:, :, 3:].astype(np.float32) * (al / 255)
    a[y0:y1, x0:x1] = (a[y0:y1, x0:x1] * (1 - q) + s[:, :, :3] * q).astype(np.uint8)


def schatten(im, r=22, k=.65, dy=18):
    p = 60
    o = Image.new("RGBA", (im.width + 2 * p, im.height + 2 * p))
    m = Image.new("L", o.size)
    m.paste(im.getchannel("A"), (p, p + dy))
    s = Image.new("RGBA", o.size, (0, 0, 0, 255))
    s.putalpha(m.filter(ImageFilter.GaussianBlur(r)).point(lambda v: int(v * k)))
    o.paste(im, (p, p))
    s.alpha_composite(o)
    return s


def rund(w, h, r):
    m = Image.new("L", (w * 2, h * 2))
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), r * 2, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def umbruch(text, f, breite):
    zeilen = [[]]
    for w in text.split():
        if zeilen[-1] and f.getlength(" ".join(zeilen[-1] + [w])) > breite:
            zeilen.append([])
        zeilen[-1].append(w)
    return [" ".join(z) for z in zeilen]


@functools.lru_cache(None)
def schild(name, sub="", land="", s=46, breite=900, farbe=WEISS):
    """Dunkles Namensschild: Flagge, Name, kleine Unterzeile."""
    fl = flaggenbild(land) if land else None
    fw = int(s * 1.5) if fl is not None else 0
    platz = breite - 56 - (fw + 22 if fw else 0)
    while s > 28 and len(umbruch(name, schrift(s, 800, 105), platz)) > (1 if s > 40 else 2):
        s -= 2
    f, g = schrift(s, 800, 105), schrift(max(26, int(s * .66)), 500)
    zn, zs = umbruch(name, f, platz), umbruch(sub, g, platz) if sub else []
    w = int(max([f.getlength(z) for z in zn] + [g.getlength(z) for z in zs])) + (fw + 22 if fw else 0) + 56
    h = int(len(zn) * s * 1.2 + len(zs) * g.size * 1.25 + s * .6)
    im = Image.new("RGBA", (w, h))
    im.paste(TINTE + (238,), (0, 0, w, h), rund(w, h, 14))
    d, x, y = ImageDraw.Draw(im), 28, s * .28
    if fw:
        q = Image.fromarray(fl).resize((fw, int(fw * .7)), Image.LANCZOS)
        im.paste(q, (x, (h - q.height) // 2), rund(q.width, q.height, 6))
        x += fw + 22
    for z in zn:
        d.text((x, y + s * .95), z, font=f, fill=farbe, anchor="ls")
        y += s * 1.2
    for z in zs:
        d.text((x, y + g.size * .95), z, font=g, fill=(190, 197, 214), anchor="ls")
        y += g.size * 1.25
    return np.asarray(schatten(im, 12, .5, 6))


@functools.lru_cache(None)
def zahlkarte(wert, label, farbe):
    f = schrift(210, 900, 92)
    s = 210
    while f.getlength(wert) > 820:
        s -= 8
        f = schrift(s, 900, 92)
    g = schrift(44, 650, 105)
    zl = umbruch(label, g, 800)
    w, h = 920, int(s * 1.25 + len(zl) * 56 + 50)
    im = Image.new("RGBA", (w, h))
    im.paste(TINTE + (240,), (0, 0, w, h), rund(w, h, 26))
    d = ImageDraw.Draw(im)
    d.text((w / 2, s * .68), wert, font=f, fill=farbe, anchor="mm")
    for i, z in enumerate(zl):
        d.text((w / 2, s * 1.25 + 24 + i * 56), z, font=g, fill=WEISS, anchor="mm")
    d.rounded_rectangle((w / 2 - 70, h - 14, w / 2 + 70, h - 6), 4, fill=farbe)
    return np.asarray(schatten(im))


class Foto:
    """Foto als Karte mit weißem Rand, Bildnachweis, Schwung beim Erscheinen und langsamem Zoom."""

    def __init__(self, m, w, h, portraet=False):
        self.w, self.h = w, h
        im = Image.open(m["file"]).convert("RGB")
        fok = m.get("focus") if isinstance(m.get("focus"), list) else (0.5, 0.12 if portraet else 0.5)
        s = max(w / im.width, h / im.height) * 1.1 * max(1.0, float(m.get("zoom") or 1.0))
        im = im.resize((int(im.width * s + 1), int(im.height * s + 1)), Image.LANCZOS)
        cw, ch = int(w * 1.1), int(h * 1.1)
        x = int(min(max(0, im.width * fok[0] - cw / 2), im.width - cw))
        y = int(min(max(0, im.height * fok[1] - ch / 2), im.height - ch))
        self.im = np.asarray(im.crop((x, y, x + cw, y + ch)))
        r = Image.new("RGBA", (w + 16, h + 16))
        r.paste((255, 255, 255, 255), (0, 0), rund(w + 16, h + 16, 30))
        self.rahmen = np.asarray(schatten(r))
        self.maske = np.asarray(rund(w, h, 24)).astype(np.float32)[:, :, None] / 255
        teile = [x.strip() for x in str(m.get("credit") or "").replace("Foto:", "").split("·")]
        c = Image.new("RGBA", (w, h))
        f = schrift(18, 550)
        txt = " · ".join(t for t in teile if t and "Wikimedia" not in t)
        txt = ("Foto: " + txt + " · Wikimedia Commons") if txt else ""
        while txt and f.getlength(txt) > w - 40 and len(txt) > 40:
            txt = txt[:12] + "…" + txt[14:] if len(txt) > 160 else txt.replace(" · Wikimedia Commons", "") \
                if "Wikimedia" in txt else txt[:-2]
        ImageDraw.Draw(c).text((w - 18, 24), txt, font=f, fill=(255, 255, 255, 235), anchor="rm",
                               stroke_width=2, stroke_fill=(0, 0, 0, 170))
        self.nachweis = np.asarray(c)

    def zeichne(self, a, cx, cy, t, t0, t1, dauer):
        if t < t0 or t > t1 + .22:
            return 0
        p, w, h = t - t0, self.w, self.h
        s = 1 / 1.1 * (1 + .1 * klemm(p / max(2.0, dauer)))
        M = np.float32([[s, 0, -(self.im.shape[1] * s - w) / 2], [0, s, -(self.im.shape[0] * s - h) / 2]])
        f = cv2.warpAffine(self.im, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        q = self.nachweis[:, :, 3:].astype(np.float32) / 255
        f = f * (1 - q) + self.nachweis[:, :, :3] * q
        o = self.rahmen.copy()
        o[68:68 + h, 68:68 + w, :3] = o[68:68 + h, 68:68 + w, :3] * (1 - self.maske) + f * self.maske
        raus = weich((t - t1) / .22)
        al = klemm(p / .12) * (1 - raus)
        hh, ww = o.shape[:2]
        yaw, sc = (1 - ease(p / .6)) * .5 + .035 * math.sin(t * 1.1), .6 + .4 * feder(p / .42)
        dy = (1 - ease(p / .4)) * 260 - raus * 160 + 6 * math.sin(t * 1.5)
        ecken = np.float32([[0, 0], [ww, 0], [ww, hh], [0, hh]])
        d = (ecken - [ww / 2, hh / 2]) * [math.cos(yaw) * sc, sc]
        d = d * (1 + (ecken[:, 0] - ww / 2) / ww * math.sin(yaw) * .5)[:, None]
        d = (d + [ww / 2 + 40, hh / 2 + 40]).astype(np.float32)
        o = cv2.warpPerspective(o, cv2.getPerspectiveTransform(ecken, d), (ww + 80, hh + 80), flags=cv2.INTER_LINEAR)
        einfuegen(a, o, cx - o.shape[1] / 2, cy - o.shape[0] / 2 + dy, al)
        return dy


def auftritt(a, im, cx, cy, t, t0, t1):
    """Element ploppt auf und verschwindet am Szenenende."""
    if t < t0 or t > t1 + .2:
        return
    k, o = feder((t - t0) / .3) * .5 + .5, im
    if abs(k - 1) > .01:
        o = cv2.warpAffine(im, cv2.getRotationMatrix2D((im.shape[1] / 2, im.shape[0] / 2), 0, k), im.shape[1::-1])
    einfuegen(a, o, cx - o.shape[1] / 2, cy - o.shape[0] / 2, klemm((t - t0) / .1) * (1 - klemm((t - t1) / .2)))


def bogen(a, K, p, q, u):
    """Leuchtender Pfeil im Bogen über die Erdkrümmung."""
    A, B, pts = v3(*p), v3(*q), []
    weite = math.acos(max(-1.0, min(1.0, float(A @ B))))
    for i in range(max(2, int(71 * u))):
        x = K.punkt(*lonlat(zwischen(A, B, i / 70)), min(.16, weite * .16) * math.sin(math.pi * i / 70))
        if x[2] and -3000 < x[0] < 4000 and -3000 < x[1] < 5000:
            pts.append((int(x[0] * 8), int(x[1] * 8)))
    if u <= .02 or len(pts) < 6:
        return a
    V = np.array(pts, np.int32)
    g = np.zeros((H // 4, W // 4, 3), np.uint8)
    cv2.polylines(g, [V // 4], False, GELB, 8, cv2.LINE_AA, 3)
    g = cv2.resize(cv2.GaussianBlur(g, (0, 0), 6), (W, H))
    a = cv2.add(a, (g * .9).astype(np.uint8))
    cv2.polylines(a, [V], False, GELB, 14, cv2.LINE_AA, 3)
    e, r = V[-1] / 8., (V[-1] - V[-5]).astype(float)
    r /= np.linalg.norm(r) + 1e-6
    n = np.array([-r[1], r[0]])
    cv2.fillPoly(a, [np.int32([(e + r * 34) * 8, (e - r * 20 + n * 30) * 8, (e - r * 20 - n * 30) * 8])], GELB, cv2.LINE_AA, 3)
    return a


def nadel(a, K, lon, lat, t, t0):
    x, y, sicht = K.punkt(lon, lat)
    if t < t0 or not sicht:
        return a
    pr, g = ((t - t0) % 1.3) / 1.3, a.copy()
    cv2.ellipse(g, (int(x), int(y)), (int(10 + 90 * pr), int(6 + 54 * pr)), 0, 0, 360, GELB, 5, cv2.LINE_AA)
    a = cv2.addWeighted(g, 1 - pr, a, pr, 0)
    cv2.circle(a, (int(x), int(y)), 13, WEISS, -1, cv2.LINE_AA)
    cv2.circle(a, (int(x), int(y)), 8, GELB, -1, cv2.LINE_AA)
    return a


# ----------------------------------------------------------------- Wortzeiten
def sprechlaenge(w):
    """Ungefähre Länge beim Sprechen: Ziffern und Abkürzungen dauern länger, als sie aussehen."""
    k = w.strip(".,;:!?\"'()„“")
    n = 0.0
    for z in re.findall(r"\d[\d.,]*|[A-ZÄÖÜ]{2,}(?![a-zäöü])|\D", k):
        if z[0].isdigit():
            zi = re.sub(r"\D", "", z)
            n += {1: 4, 2: 10, 3: 18, 4: 24}.get(len(zi), 30)
        else:
            n += len(z) * 2.4 if len(z) > 1 else 1
    return n + 1


def wortzeiten(beats, audio):
    """Startzeit jedes Worts; Satzzeichen werden an den echten Sprechpausen der Tonspur ausgerichtet."""
    laut = None
    if audio and audio.endswith(".wav"):
        try:
            with wave.open(audio) as v:
                r, ch, n = v.getframerate(), v.getnchannels(), v.getnframes()
                if v.getsampwidth() == 2:
                    x = np.frombuffer(v.readframes(n), np.int16).astype(np.float32)[::ch]
                    m = r // 100
                    e = np.sqrt((x[:len(x) // m * m].reshape(-1, m) ** 2).mean(1))
                    laut = e > e.max() * .035
        except (wave.Error, EOFError):
            laut = None
    aus = []
    for b in beats:
        ws, t0 = b["say"].split(), b["start"]
        ln = [sprechlaenge(w) for w in ws]
        anf, ende, pausen = 5, int((b["dur"] - .25) * 100), []
        if laut is not None:
            L = laut[int(t0 * 100):int((t0 + b["dur"]) * 100)]
            idx = np.flatnonzero(L)
            if len(idx) > 20:
                anf, ende, k = int(idx[0]), int(idx[-1]) + 1, int(idx[0])
                while k < ende:
                    if not L[k]:
                        j = k
                        while not L[j]:
                            j += 1
                        if j - k >= 9:
                            pausen.append((k, j))
                        k = j
                    k += 1
        grenzen = [j for j, w in enumerate(ws[:-1]) if w[-1] in ".,:?!"]
        if len(pausen) < len(grenzen):
            grenzen = [j for j in grenzen if ws[j][-1] in ".:?!"]
        pausen = sorted(sorted(pausen, key=lambda p: p[0] - p[1])[:len(grenzen)])
        if len(pausen) < len(grenzen):
            grenzen, pausen = [], []
        z, st, j0 = [], anf, 0
        for j, (k1, k2) in list(zip(grenzen, pausen)) + [(len(ws) - 1, (ende, ende))]:
            summe, c = sum(ln[j0:j + 1]), 0
            for q in range(j0, j + 1):
                z.append((t0 + (st + c / summe * max(1, k1 - st)) / 100, ws[q]))
                c += ln[q]
            st, j0 = k2, j + 1
        aus.append(z)
    return aus


def gruppen(woerter):
    g, c = [], []
    for t, w in woerter:
        if c and len(" ".join([q[1] for q in c] + [w])) > 25:
            g.append(c)
            c = []
        c.append((t, w))
        if w[-1] in ".,:?!" or len(c) == 4:
            g.append(c)
            c = []
    return g + ([c] if c else [])


# ----------------------------------------------------------------- Bühne
FARBEN = {"red": (255, 92, 84), "amber": GELB, "yellow": GELB, "teal": GELB, "green": (74, 222, 128), "white": WEISS}
KANN = {"hook", "question", "cards", "bignumber", "media"}


class Buehne:
    def __init__(self, spec, beats, total, audio=None):
        self.total, self.sz, self.sfx = total, [], []
        for sc in spec["scenes"]:
            kind = (sc.get("media") or {}).get("kind")
            if sc["type"] not in KANN or (sc["type"] == "media" and kind != "photo"):
                raise ValueError(f"Szene '{sc['type']}/{kind or '-'}' kann der Globus-Stil noch nicht")
        self.welt = Welt()
        zeiten = wortzeiten(beats, audio)
        n = len(spec["scenes"])
        for i, sc in enumerate(spec["scenes"]):
            bs = [b for b in beats if b["scene"] == i]
            t0 = bs[0]["start"]
            t1 = total if i == n - 1 else bs[-1]["start"] + bs[-1]["dur"]
            sc = dict(sc, _bs=bs, _t0=t0, _t1=t1, _ort=self._ort(sc.get("ort")))
            w = [x for b, z in zip(beats, zeiten) if b["scene"] == i for x in z]
            sc["_sub"] = [] if sc["type"] in ("hook", "question") else \
                [g for b, z in zip(beats, zeiten) if b["scene"] == i for g in gruppen(z)]
            sc["_wichtig"] = {x.strip(".,;:!?*") for feld in ("text", "title", "value", "label") for x in str(sc.get(feld) or "").split()
                              if len(x.strip(".,;:!?*")) > 3 and not x.strip("*").islower()} | {x[1].strip(".,;:!?") for x in w if any(c.isdigit() for c in x[1])}
            self._bauen(sc, i)
            self.sz.append(sc)
        self._kamera()

    @staticmethod
    def _ort(o):
        if not isinstance(o, dict):
            return None
        land = str(o.get("land") or "").upper()
        if land != "EU" and land not in laender():
            return None
        ziel = str(o.get("pfeil") or "").upper()
        return {"land": land, "pfeil": ziel if ziel in laender() or ziel == "EU" else None,
                "punkt": (float(o["lon"]), float(o["lat"])) if o.get("lon") is not None and o.get("lat") is not None else None}

    def _bauen(self, sc, i):
        """Legt fest, was in der Szene wo und wann zu sehen ist: (Art, Objekt, x, y, von, bis)."""
        t0, t1, ort, typ = sc["_t0"], sc["_t1"], sc["_ort"], sc["type"]
        bis = t1 - (.12 if not ort else .3) if t1 < self.total else self.total + 9
        an = t0 + (.65 if ort and i else .05 if i else -1)
        el = sc["_el"] = []
        bg = next((m for m in (sc.get("media"), sc.get("bg")) if isinstance(m, dict) and m.get("resolved")
                   and m.get("kind", "photo") == "photo"), None)
        if typ == "hook":
            self.sfx.append((0.0, "tief"))

        def foto(m, w, h, cy, portraet=False):
            el.append(("foto", Foto(m, w, h, portraet), W / 2, cy, an, bis))

        def dazu(im, cx, cy, von, ton="plopp"):
            el.append(("bild", im, cx, cy, von, bis))
            if ton and von > .2:
                self.sfx.append((von, ton))

        def stufe(st):
            b = next((b for b in sc["_bs"] if b["stage"] >= st), sc["_bs"][0])
            return an + .22 if b["start"] <= t0 + .01 else b["start"]

        land = ort["land"] if ort else ""
        if typ == "hook":
            sc["_titel"] = self._titel(sc.get("text", ""), 300, 4)
            unten = sc["_titel"][-1]
            if bg:
                h = 560 if not ort else 430
                foto(bg, 860, h, max(unten + 90 + h / 2, 1060 if not ort else 1360))
            if sc.get("sub"):
                dazu(schild(sc["sub"], s=42), W / 2, (1575 if ort else max(unten + 90 + 560, 1340) + 75) if bg else 1250, sc["_bs"][-1]["start"] + sc["_bs"][-1]["dur"] * .55)
        elif typ == "question":
            sc["_titel"] = self._titel(sc.get("text", ""), 330, 4)
            unten = sc["_titel"][-1]
            if bg:
                foto(bg, 800, 470, unten + 350)
            if sc.get("sub"):
                dazu(schild(sc["sub"], s=48), W / 2, unten + 660 if bg else unten + 100, t0 + .9)
        elif typ == "bignumber":
            ziel = FARBEN.get(sc.get("value_color"), GELB)
            m = re.match(r"^(\D*?)(\d+)(\D.*)?$", re.sub(r"(?<=\d)\.(?=\d{3})", "", str(sc.get("value", ""))))
            y = 1330 if bg or ort else 1000
            sc["_zahl"] = (m.groups(default="") if m else None, str(sc.get("value", "")), sc.get("label", ""), ziel, y, an + .15, bis)
            self.sfx.append((an + .15, "plopp"))
            if bg:
                foto(bg, 860, 560, 830) if not ort else None
        elif typ == "cards":
            karten = sc.get("cards") or []
            mit = [c for c in karten if (c.get("photo") or {}).get("resolved")]
            if len(karten) == 1 and mit:
                c = karten[0]
                foto(dict(c["photo"]), 660, 700, 870, True)
                dazu(schild(c["big"], c.get("small", ""), land, 62, 900), W / 2, 1335, an + .25)
            else:
                hoch = bg is not None and not ort and len(karten) <= 3
                if hoch:
                    foto(bg, 860, 440, 740)
                im = [schild(c["big"], c.get("small", ""), "", 60, 880, FARBEN.get(c.get("color"), WEISS)) for c in karten]
                hs = [x.shape[0] - 120 for x in im]
                y = (1040 if hoch else 1330 if ort else 960) - (0 if hoch else sum(hs) / 2 + 13 * (len(hs) - 1))
                if sc.get("title") and not hoch and not ort:
                    dazu(schild(sc["title"], s=44), W / 2, y - 80, an, None)
                for c, x, h in zip(karten, im, hs):
                    dazu(x, W / 2, y + h / 2, stufe(c.get("stage", 0)))
                    y += h + 26
        else:
            txt = sc.get("text") or ""
            if bg:
                if ort:
                    foto(bg, 780, 450, 1290)
                else:
                    foto(bg, 900, 800, 945)
            if txt:
                dazu(schild(txt, "", land, 58, 920), W / 2, (1500 if ort else 1365) if bg else 1000, an + .3)

    @staticmethod
    def _titel(text, y, zeilen):
        """Schlagzeile so groß wie möglich: (Schrift, Zeilen mit Hervorhebung, Oberkante, Unterkante)."""
        w, an = [], False
        for x in text.split():
            w.append((x.replace("*", ""), an or "*" in x))
            an ^= x.count("*") % 2 == 1
        for s in range(146, 58, -4):
            f, z = schrift(s, 850, 92), [[]]
            for x in w:
                if z[-1] and f.getlength(" ".join(q[0] for q in z[-1] + [x])) > 940:
                    z.append([])
                z[-1].append(x)
            if len(z) <= zeilen and max(f.getlength(" ".join(q[0] for q in r)) for r in z) <= 960 and len(z) * s * 1.06 <= 480:
                break
        return f, z, y, y + len(z) * f.size * 1.06

    # ---- Kamerafahrt
    def _kamera(self):
        k, breit = [], [(8, 44), (-38, 34), (28, 30), (60, 38), (-8, 40), (100, 30)]
        for i, sc in enumerate(self.sz):
            o = sc["_ort"]
            if o and o["pfeil"]:
                a, b = lage(o["land"]), lage(o["pfeil"])
                A, B = v3(a[0], a[1]), v3(b[0], b[1])
                weite = math.degrees(math.acos(max(-1.0, min(1.0, float(A @ B)))))
                lon, lat = lonlat(zwischen(A, B, .5))
                d = min(2.3, max(.2, 26.2 * (weite + (a[2] + b[2]) / 2) / 600))  # beide Länder zwischen Untertitel und Foto
                z = (lon, lat, d, 12, 790 if d < 1.2 else 960)
            elif o:
                lon, lat, g = lage(o["land"])
                if o["punkt"]:
                    lon, lat, g = (lon + o["punkt"][0]) / 2, (lat + o["punkt"][1]) / 2, g
                d = min(1.9, max(.10, g * 26.2 / 560))
                z = (lon, lat, d, 40 - 22 * min(1, d), 860 if sc["type"] != "hook" else 1130)
            else:
                lon, lat = breit[i % len(breit)]
                z = (lon, lat, 1.5, 24, 1420)
            if sc["type"] == "question" and not o:
                z = (10, 44, 2.1, 10, 1420)
            k.append((sc["_t0"] + (FLUG * .6 if i else 0), z[0], z[1], z[2] * 1.06, z[3], z[4]))
            ende = sc["_t1"] - (FLUG * .4 if i < len(self.sz) - 1 else 0)
            k.append((max(k[-1][0] + .05, ende), z[0] + (2.5 * z[2] if not o or not o["pfeil"] else 1.5), z[1] + .6 * z[2], z[2] * .94, z[4 - 1] + 3, z[4]))
        self.k = k

    def kamera(self, t):
        k = self.k
        i = max([0] + [j for j, q in enumerate(k) if q[0] <= t])
        i = min(i, len(k) - 2)
        p, q = k[i], k[i + 1]
        roh = klemm((t - p[0]) / (q[0] - p[0]))
        flug = i % 2 == 1
        s = weich(roh) if flug else roh
        A, B = v3(*p[1:3]), v3(*q[1:3])
        w = math.acos(max(-1.0, min(1.0, float(A @ B))))
        hoch = math.sin(math.pi * s) if flug else 0
        d = math.exp(math.log(p[3]) * (1 - s) + math.log(q[3]) * s) * (1 + .9 * min(1.6, w) * hoch)
        lon, lat = lonlat(zwischen(A, B, s))
        return Kamera(lon, lat, min(d, 3.2), (p[4] * (1 - s) + q[4] * s) * (1 - .45 * min(1, w) * hoch), p[5] * (1 - s) + q[5] * s)

    # ---- Ein Bild
    def bild(self, t):
        K, fl = self.kamera(t), {}
        for sc in self.sz:
            o = sc["_ort"]
            if not o:
                continue
            al = klemm((t - sc["_t0"] - (.2 if sc["_t0"] > 0 else -9)) / .35) * (1 - klemm((t - sc["_t1"] - .1) / .3))
            for land in (o["land"], o["pfeil"]):
                if land and al > 0:
                    self.welt.flagge(land)
                    fl[land] = max(fl.get(land, 0), al)
        a = K.bild(self.welt, sorted(fl.items(), key=lambda x: x[0] != "EU"))
        i = max([0] + [j for j, s in enumerate(self.sz) if s["_t0"] <= t])
        for sc in self.sz[max(0, i - 1):i + 1]:
            t0, t1, o = sc["_t0"], sc["_t1"], sc["_ort"]
            if o and t < t1 - .1:
                if o["pfeil"]:
                    a = bogen(a, K, lage(o["land"])[:2], lage(o["pfeil"])[:2], ease((t - t0 - .7) / 1.1))
                if o["punkt"]:
                    a = nadel(a, K, *o["punkt"], t, t0 + .8)
            for art, obj, x, y, von, bis in sc["_el"]:
                if art == "foto":
                    obj.zeichne(a, x, y, t, von, bis, t1 - t0)
                else:
                    auftritt(a, obj, x, y, t, von, bis)
            if sc.get("_zahl"):
                teile, wert, label, farbe, y, von, bis = sc["_zahl"]
                if teile and int(teile[1]) >= 20 and t < von + .9:
                    n = int(int(teile[1]) * ease((t - von) / .9))
                    wert = teile[0] + (f"{n:,}".replace(",", ".") if "." in wert else str(n)) + teile[2]
                auftritt(a, zahlkarte(wert, label, farbe), W / 2, y, t, von, bis)
        return self._schrift(a, self.sz[i], t)

    def _schrift(self, a, sc, t):
        im = Image.fromarray(a).convert("RGBA")
        lay = Image.new("RGBA", im.size)
        d = ImageDraw.Draw(lay)
        t0, t1, letzte = sc["_t0"], sc["_t1"], sc is self.sz[-1]
        if sc.get("_titel"):
            f, zeilen, y, _ = sc["_titel"]
            weg, n = 1 if letzte else 1 - klemm((t - t1 + .22) / .2), 0
            versatz = 9 if t0 == 0 else 0  # Hook steht schon im ersten Bild
            if sc.get("kicker"):
                d.text((W / 2, 272), sc["kicker"].upper(), font=schrift(36, 700, 112), fill=(200, 208, 226, int(255 * weg)), anchor="mm")
            y += f.size * .9
            for z in zeilen:
                x = W / 2 - f.getlength(" ".join(q[0] for q in z)) / 2
                for w, hell in z:
                    p = klemm((t + versatz - t0 - n * .07) / .14) * weg
                    if p > 0:
                        d.text((x, y + (1 - ease(p)) * 30), w, font=f, fill=(GELB if hell else WEISS) + (int(255 * p),),
                               anchor="ls", stroke_width=6, stroke_fill=(6, 8, 16, int(210 * p)))
                    x += f.getlength(w + " ")
                    n += 1
                y += f.size * 1.06
        g = [q for q in sc["_sub"] if q[0][0] - .06 <= t]
        if g:
            g, z = g[-1], 88
            satz = " ".join(w for _, w in g)
            while schrift(z, 800, 96).getlength(satz) > 930:
                z -= 4
            f = schrift(z, 800, 96)
            x = W / 2 - f.getlength(satz) / 2
            for tw, w in g:
                p = klemm((t - tw + .06) / .12)
                if p > 0:
                    hell = w.strip(".,;:!?") in sc["_wichtig"]
                    d.text((x, CAPTION_Y + (1 - ease(p)) * 14), w, font=f, fill=(GELB if hell else WEISS) + (int(255 * p),),
                           anchor="ls", stroke_width=5, stroke_fill=(6, 8, 16, int(200 * p)))
                x += f.getlength(w + " ")
        # Quellen klein unten
        zeilen = sc.get("lines") if sc["type"] == "question" else [sc["source"]] if sc.get("source") else []
        if zeilen:
            f, al = schrift(26, 500), ease((t - t0 - .4) / .4)
            z = [x for l in zeilen for x in umbruch(l, f, 900)][:5]
            y = 1650 - 36 * (len(z) - 1)
            breit = max(f.getlength(l) for l in z) / 2 + 24
            d.rounded_rectangle((W / 2 - breit, y - 28, W / 2 + breit, 1650 + 28), 14, fill=TINTE + (int(205 * al),))
            for l in z:
                d.text((W / 2, y), l, font=f, fill=(226, 231, 242, int(255 * al)), anchor="mm")
                y += 36
        im.alpha_composite(lay)
        a = np.asarray(im.convert("RGB")).copy()
        cv2.rectangle(a, (60, 210), (1020, 214), (70, 76, 92), -1)
        cv2.rectangle(a, (60, 210), (60 + int(960 * klemm(t / self.total)), 214), GELB, -1)
        return a


# ----------------------------------------------------------------- Mehrere Kerne
_B = None


def _eins(t):
    return _B.bild(t).tobytes()


def bilder(buehne, zeiten):
    """Bilder in Reihenfolge, gerechnet auf allen Kernen."""
    global _B
    import multiprocessing as mp
    _B = buehne
    for sc in buehne.sz:  # einmal vorab, damit alle Prozesse sich den Speicher teilen
        if sc["_ort"]:
            for land in (sc["_ort"]["land"], sc["_ort"]["pfeil"]):
                if land:
                    buehne.welt.flagge(land)
    with mp.get_context("fork").Pool(max(1, os.cpu_count() or 1)) as pool:
        for b in pool.imap(_eins, zeiten, chunksize=4):
            yield b
