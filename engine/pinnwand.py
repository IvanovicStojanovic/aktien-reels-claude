"""Stil "pinnwand": eine große Recherchewand, über die die Kamera fliegt.

Jeder Satz ist ein Foto an der Wand, in der Mitte hängt eine Papierkarte. Ein roter Faden läuft dem Gesagten voraus, die Kamera
folgt ihm und kippt dabei im Raum. Bei der Schlussfrage fährt sie zurück und zeigt die ganze Wand auf einmal.

Gleiche Felder je Satz wie im Stil "blau" (engine/ausgabe.py): foto, film, schild, zahl, wichtig. Freiwillig dazu:
  "ort":     {"land": "CU"}     Land auf der Papierkarte in der Mitte; das erste angegebene zählt, rot eingekreist
  "stempel": "BEWEISE"          rotes Stempelwort auf dem Foto, muss im Satz gesprochen werden
Ein Satz mit „folg“ oder „folgt“ in der Schlussszene zeigt den Hinweis zum Folgen.
"""
import functools
import math
import os
import random
import re

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import globus as g
from ausgabe import Film, filmbild, serif, zitat
from globus import ASSETS, EFFEKT, H, W, ease, einfuegen, feder, klemm, schatten, schrift, umbruch, weich
from regie import Bild, nur_wort
from weltlage import ableiten

ROT, PAPIER, TINTE, GELB = (206, 32, 40), (246, 241, 230), (24, 22, 24), (255, 214, 74)
FLUG = .78                   # Dauer einer Kamerafahrt
DX, DY = 1090, 1190          # Abstand der Plätze an der Wand
ZIEL = (W / 2, 690)          # hier steht das Foto im Bild
RAND = 60
# Plätze rund um die Karte, damit der Faden sie einmal umrundet
RING = [(-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0)]


@functools.lru_cache(None)
def stift(s):
    return ImageFont.truetype(os.path.join(ASSETS, "fonts", "PermanentMarker.ttf"), s)


# ----------------------------------------------------------------- Bausteine
@functools.lru_cache(None)
def wandstoff():
    """Dunkler Filz, kachelbar."""
    z = np.random.default_rng(7)
    n = 1024
    a = np.zeros((n, n), np.float32)
    for k, st in ((1, 7.0), (4, 5.0), (22, 6.0), (90, 7.0)):
        r = z.standard_normal((n, n)).astype(np.float32)
        r = cv2.GaussianBlur(np.tile(r, (3, 3)), (0, 0), k)[n:2 * n, n:2 * n] if k > 1 else r
        a += r / r.std() * st
    return np.clip(a[..., None] + np.array((68, 54, 50), np.float32), 0, 255).astype(np.uint8)


def papier(im, r=16):
    return np.asarray(schatten(im.convert("RGBA"), r, .62, 16))


def abzug(bild, b, h):
    """Foto oder Film als weißer Abzug; gibt (Bild, Filmbilder) zurück."""
    o = Image.new("RGB", (b + 44, h + 44), PAPIER)
    lauf = bild.bilder(b, h) if isinstance(bild, Film) else None
    if lauf is None:
        q = bild.im
        s = max(b / q.shape[1], h / q.shape[0])
        im = Image.fromarray(q).resize((int(q.shape[1] * s + 1), int(q.shape[0] * s + 1)), Image.LANCZOS)
        x = int(min(max(bild.fok[0] * im.width - b / 2, 0), im.width - b))
        y = int(min(max(bild.fok[1] * im.height - h * .42, 0), im.height - h))
        o.paste(im.crop((x, y, x + b, y + h)), (22, 22))
    return papier(o), lauf


def zettel(text, sub):
    """Namensschild: gelber Zettel mit Filzstift, darunter die Funktion."""
    s = 74
    while stift(s).getlength(text) > 720 and s > 34:
        s -= 2
    k = schrift(34, 650)
    b = int(max(stift(s).getlength(text), k.getlength(sub or ""))) + 64
    im = Image.new("RGB", (b, int(s * 1.45) + (50 if sub else 12)), GELB)
    d = ImageDraw.Draw(im)
    d.text((32, s * 1.12), text, font=stift(s), fill=TINTE, anchor="ls")
    if sub:
        d.text((34, s * 1.45 + 12), sub, font=k, fill=(84, 66, 16), anchor="lm")
    return papier(im, 12)


def stempel(text):
    """Roter Stempel mit abgenutzter Farbe."""
    s = 150
    while schrift(s, 900, 90).getlength(text) > 700:
        s -= 4
    f = schrift(s, 900, 90)
    im = Image.new("L", (int(f.getlength(text)) + 110, int(s * 1.42)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((8, 8, im.width - 9, im.height - 9), 20, outline=255, width=13)
    d.text((im.width / 2, im.height / 2), text, font=f, fill=255, anchor="mm")
    z = np.random.default_rng(len(text)).standard_normal((im.height, im.width)).astype(np.float32)
    z = cv2.GaussianBlur(z, (0, 0), 2.2)
    a = np.asarray(im, np.float32) * np.clip(1.15 + z / z.std() * .22, .35, 1)
    o = np.zeros((*a.shape, 4), np.uint8)
    o[..., :3], o[..., 3] = (218, 24, 34), np.clip(a, 0, 246)
    return np.asarray(schatten(Image.fromarray(o), 8, .35, 4))


def zahlblatt(z):
    s = 420
    while schrift(s, 900, 90).getlength(z) > 700:
        s -= 8
    f = schrift(s, 900, 90)
    im = Image.new("RGB", (int(f.getlength(z)) + 100, int(s * 1.12)), PAPIER)
    ImageDraw.Draw(im).text((im.width / 2, s * .56), z, font=f, fill=ROT, anchor="mm")
    return papier(im)


def zitatblatt(text):
    s = 104
    while len(umbruch(text, serif(s), 760)) * s * 1.2 > 520 or max(serif(s).getlength(x) for x in text.split()) > 760:
        s -= 4
    z = umbruch(text, serif(s), 760)
    im = Image.new("RGB", (860, int(len(z) * s * 1.2) + 90), PAPIER)
    d = ImageDraw.Draw(im)
    for i, x in enumerate(z):
        d.text((50, 45 + (i + .82) * s * 1.2), x, font=serif(s), fill=TINTE, anchor="ls")
    return papier(im)


def landkarte(land):
    """Flache Papierkarte rund um ein Land. Gibt (Bild, Mitte, Halbachsen des Kringels) zurück."""
    b, h = 940, 1060
    lon, lat, gr = g.lage(land)
    ringe = [np.asarray(r, np.float64) for r in g.ringe(land)]
    alle = np.concatenate(ringe)
    x0, x1, y0, y1 = alle[:, 0].min(), alle[:, 0].max(), alle[:, 1].min(), alle[:, 1].max()
    if x1 - x0 > 120:       # Länder über die Datumsgrenze: nur der Hauptteil
        gross = max(ringe, key=len)
        x0, x1, y0, y1 = gross[:, 0].min(), gross[:, 0].max(), gross[:, 1].min(), gross[:, 1].max()
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    c = max(.2, math.cos(math.radians(my)))
    s = min(b * .56 / max(.5, (x1 - x0) * c), h * .5 / max(.5, y1 - y0))

    def pt(r):
        return np.stack([(r[:, 0] - mx) * c * s + b / 2, h / 2 - (r[:, 1] - my) * s], 1)
    im = np.full((h * 2, b * 2, 3), (140, 172, 184), np.uint8)
    for k in range(-40, 41):    # Gradnetz
        st = 5 if s * 5 > 60 else 15
        x, y = int(((round(mx / st) + k) * st - mx) * c * s * 2 + b), int(h - ((round(my / st) + k) * st - my) * s * 2)
        cv2.line(im, (x, 0), (x, h * 2), (124, 156, 170), 2)
        cv2.line(im, (0, y), (b * 2, y), (124, 156, 170), 2)
    for l2 in g.laender():
        for r in g.ringe(l2):
            p = pt(np.asarray(r, np.float64))
            if p[:, 0].max() < 0 or p[:, 0].min() > b or p[:, 1].max() < 0 or p[:, 1].min() > h or len(p) < 3:
                continue
            q = (p * 2).round().astype(np.int32)
            cv2.fillPoly(im, [q], (214, 44, 40) if l2 == land else (214, 198, 160), cv2.LINE_AA)
            cv2.polylines(im, [q], True, (120, 104, 84), 3, cv2.LINE_AA)
    im = Image.fromarray(im).resize((b, h), Image.LANCZOS)
    a = np.asarray(im, np.float32)
    knick = np.ones((h, b), np.float32)     # Faltkanten
    for x in (b // 3, 2 * b // 3):
        knick *= 1 - .13 * np.exp(-((np.arange(b) - x) / 5.0) ** 2)[None]
        knick *= 1 + .05 * np.exp(-((np.arange(b) - x - 14) / 9.0) ** 2)[None]
    knick *= 1 - .13 * np.exp(-((np.arange(h) - h // 2) / 5.0) ** 2)[:, None]
    o = Image.new("RGB", (b + 36, h + 36), PAPIER)
    o.paste(Image.fromarray(np.clip(a * knick[..., None], 0, 255).astype(np.uint8)), (18, 18))
    return papier(o), ((x1 - x0) * c * s / 2 + 46, (y1 - y0) * s / 2 + 46)


@functools.lru_cache(4096)
def wortbild(text, s, wichtig):
    if wichtig:
        f = schrift(s, 850, 95)
        im = Image.new("RGBA", (int(f.getlength(text)) + 40, int(s * 1.16)), ROT + (255,))
        ImageDraw.Draw(im).text((20, s * .92), text, font=f, fill=(255, 255, 255), anchor="ls")
        return np.asarray(schatten(im, 12, .5, 8))
    f = schrift(s, 850, 95)
    im = Image.new("RGBA", (int(f.getlength(text)) + 40, int(s * 1.35)))
    ImageDraw.Draw(im).text((20, s + 5), text, font=f, fill=(0, 0, 0, 235), anchor="ls", stroke_width=6, stroke_fill=(0, 0, 0, 235))
    im = im.filter(ImageFilter.GaussianBlur(8))
    ImageDraw.Draw(im).text((20, s), text, font=f, fill=(255, 255, 255), anchor="ls")
    return np.asarray(im)


def untertitel(w, wichtig, y0, unten, smax=118):
    """Blöcke aus höchstens drei Zeilen; jedes Wort kommt mit der Stimme."""
    teile, c = [], []
    for i, x in enumerate(w):
        c.append(x)
        rest = len(w) - i - 1
        if rest >= 2 and (len(c) >= 7 or (x[1][-1] in ".,:?!" and len(c) >= 3)):
            teile.append(c)
            c = []
    teile.append(c)
    aus = []
    for k, teil in enumerate(teile):
        for s in range(smax, 56, -4):
            f, z = schrift(s, 850, 95), [[]]

            def breite(x):
                return f.getlength(x) + (58 if nur_wort(x) in wichtig else 25)
            for t, x in teil:
                if z[-1] and sum(breite(q[1]) for q in z[-1]) + breite(x) > W - 2 * RAND + 10:
                    z.append([])
                z[-1].append((t, x))
            if len(z) * s * 1.24 <= unten - y0 and max(sum(breite(q[1]) for q in r) for r in z) <= W - 2 * RAND + 20:
                break
        b = {"von": teil[0][0], "bis": teile[k + 1][0][0] - .05 if k + 1 < len(teile) else 1e9, "w": []}
        for i, r in enumerate(z):
            x = (W - sum(breite(q[1]) for q in r)) / 2 + 4
            for t, wo in r:
                ist = nur_wort(wo) in wichtig
                im, y = wortbild(wo, s, ist), y0 + i * s * 1.24
                b["w"].append({"im": im, "x": x - (54 if ist else 20), "y": y - (52 if ist else 0), "von": t, "ist": ist})
                x += breite(wo)
        aus.append(b)
    return aus


@functools.lru_cache(None)
def licht():
    """Lampenlicht: hell um das Foto, unten dunkel für die Schrift."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = 1.12 * np.exp(-(((xx - W / 2) / 880) ** 2 + ((yy - 660) / 860) ** 2)) + .1
    a *= np.interp(np.arange(H), [0, 150, 330, 1120, 1300, 1700, H], [.35, .5, 1, 1, .5, .36, .25]).astype(np.float32)[:, None]
    return cv2.cvtColor((np.clip(a, 0, 1) * 255).astype(np.uint8), cv2.COLOR_GRAY2RGB)


def kopfzeile(reihe, tag):
    im = Image.new("RGBA", (W, 84))
    d = ImageDraw.Draw(im)
    f = stift(42)
    b = int(f.getlength(reihe)) + 40
    d.rectangle((RAND, 6, RAND + b, 68), fill=ROT)
    d.text((RAND + 20, 52), reihe, font=f, fill=(255, 255, 255), anchor="ls")
    k = 30
    while schrift(k, 650).getlength(tag) > W - 2 * RAND - b - 30 and k > 18:
        k -= 1
    d.text((W - RAND, 38), tag, font=schrift(k, 650), fill=(240, 232, 220), anchor="rm")
    return np.asarray(im)


def quellenzeile(zeilen):
    f = schrift(26, 550)
    z = [x for q in zeilen if q for x in umbruch(q, f, W - 2 * RAND - 24)][:5]
    if not z:
        return None
    im = Image.new("RGBA", (W - 2 * RAND, 34 * len(z) + 6))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 4, 5, im.height - 4), fill=ROT)
    for i, x in enumerate(z):
        d.text((20, 20 + i * 34), x, font=f, fill=(236, 228, 216), anchor="lm")
    return np.asarray(im)


@functools.lru_cache(None)
def folgenknopf(gedrueckt):
    im = Image.new("RGBA", (820, 168))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 819, 167), 34, fill=(255, 255, 255, 255) if gedrueckt else ROT + (255,))
    d.text((410, 86), "Du folgst uns" if gedrueckt else "+ Jetzt folgen", font=schrift(84, 850, 95),
           fill=ROT if gedrueckt else (255, 255, 255), anchor="mm")
    return np.asarray(schatten(im, 24, .6, 16))


# ----------------------------------------------------------------- Wand
class Pinnwand:
    def __init__(self, spec, beats, total, audio=None):
        self.total, self.sfx = total, [(0.0, "tief")]
        self.sz = []
        sz = spec["scenes"]
        self.kopf = kopfzeile(next((s["kicker"] for s in sz if s.get("kicker")), "Nachrichten"), spec.get("tag") or "")
        zeiten, fotos = g.wortzeiten(beats, audio), {}
        quellen = [(sc, q) for sc in sz for q in ableiten(sc)]
        self.dinge, self.b, letztes, platz = [], [], None, 0
        land = next(((q.get("ort") or {}).get("land") for _, q in quellen if (q.get("ort") or {}).get("land")), None)
        for n, (b, w, (sc, q)) in enumerate(zip(beats, zeiten, quellen)):
            if sc["type"] not in g.KANN or (sc["type"] == "media" and (sc.get("media") or {}).get("kind", "photo") != "photo"):
                raise ValueError(f"Szene '{sc['type']}' kann dieser Stil noch nicht")
            frage = sc["type"] == "question"
            m = q.get("foto") or q.get("objekt")
            if m:
                person = bool(m.get("person"))
                if (m["file"], person) not in fotos:
                    fotos[m["file"], person] = Bild(m, person)
                bild = fotos[m["file"], person]
            else:
                bild = letztes
            bis = beats[n + 1]["start"] if n + 1 < len(beats) else total + 9
            wichtig = {nur_wort(x) for x in q["wichtig"]}
            if not wichtig & {nur_wort(x) for _, x in w}:
                k = max(range(len(w)), key=lambda k: len(w[k][1]))
                wichtig = {nur_wort(w[k][1])}
            s = {"von": b["start"], "bis": bis, "frage": frage, "folgen": frage and any(nur_wort(x) in ("folg", "folge", "folgt") for _, x in w),
                 "platz": None}
            nach = []
            if not frage:
                fm = q.get("film")
                film = Film(fm, min(bis, total) - b["start"] + 2) if fm and fm.get("nur") != "grund" else None
                vorn = film or bild
                s["platz"] = platz
                self._platz(s, sc, q, w, vorn, platz, n)
                nach = [vorn.nachweis] if vorn is not None else []
                platz += 1
            letztes = bild or letztes
            s["quelle"] = quellenzeile((sc.get("lines") or []) if frage else [sc.get("source"), *nach])
            tief = 1660 - (s["quelle"].shape[0] if s["quelle"] is not None else 0)
            s["block"] = untertitel([(-1.0, x) for _, x in w] if n == 0 else w, wichtig, 1200, min(1560, tief - 10))
            self.b.append(s)
            if n and (EFFEKT > .5 or sc is not quellen[n - 1][0]):
                self.sfx.append((b["start"], "plopp"))
        self.plaetze = platz
        # Mitte: Papierkarte oder Titelblatt
        self.kringel = None
        if land:
            im, achsen = landkarte(land)
            self._dazu(im, 0, 0, -2, -9, "da")
            self.kringel = achsen
        else:
            self._dazu(zettel(str(sz[0].get("titel") or spec.get("tag") or "").split("·")[0].strip() or "Nachrichten", ""), 0, 0, -3, -9, "da")
        self.dinge.sort(key=lambda o: o["ebene"])
        self._wege()

    @staticmethod
    def ort(i):
        """Mitte des Platzes i; nach einer Runde geht es außen weiter."""
        r, k = divmod(i, len(RING))
        x, y = RING[k]
        z = random.Random(i * 13 + 5)
        return (x * (r + 1) * DX + z.uniform(-50, 50), y * (r + 1) * DY + z.uniform(-60, 60))

    def _dazu(self, im, x, y, rot, von, wie, ebene=0, film=None, start=0.0):
        self.dinge.append({"im": im, "x": x, "y": y, "rot": rot, "von": von, "wie": wie, "ebene": ebene, "film": film, "start": start})

    def _platz(self, s, sc, q, w, bild, i, n):
        x, y = self.ort(i)
        kipp, an = (-1 if i % 2 else 1), (s["von"] - .30 if n else -9)
        z = zitat(sc, w)
        s["mitte"], s["nadel"] = (x, y), (x, y - 372)
        if q.get("zahl"):
            zeit = next((t for t, v in w if any(c.isdigit() for c in v)), s["von"])
            if bild is not None:
                im, lauf = abzug(bild, 800, 640)
                self._dazu(im, x, y - 30, 2.5 * kipp, an, "fall", 0, lauf, s["von"])
            self._dazu(zahlblatt(str(q["zahl"])), x + 150 * kipp, y + 250, -4 * kipp, zeit - .05, "schlag", 2)
        elif z:
            text, zeit = z
            if bild is not None:
                im, lauf = abzug(bild, 620, 560)
                self._dazu(im, x + 110 * kipp, y - 90, 3 * kipp, an, "fall", 0, lauf, s["von"])
            self._dazu(zitatblatt(text), x - 10 * kipp, y + 230, -2 * kipp, zeit - .05, "schlag", 2)
        elif bild is not None:
            hoch = not isinstance(bild, Film) and (bild.person or bild.im.shape[0] > bild.im.shape[1] * 1.05)
            im, lauf = abzug(bild, *((660, 760) if hoch else (860, 700)))
            self._dazu(im, x, y, 2.6 * kipp, an, "fall", 0, lauf, s["von"])
        if q.get("schild") and not z:
            sub = q["schild"].get("sub") or ""
            im = zettel(q["schild"].get("text", ""), "" if "„" in sub else sub)
            self._dazu(im, x - 40 * kipp, y + 372, -3.5 * kipp, s["von"] + (.28 if n else -9), "schlag", 2)
        if q.get("stempel"):
            ziel = nur_wort(str(q["stempel"]))
            zeit = next((t for t, v in w if nur_wort(v) == ziel), s["von"] + .5)
            self._dazu(stempel(str(q["stempel"]).upper()), x + 30, y + 120, -11, zeit, "schlag", 3)
            self.sfx.append((zeit + .1, "tief"))

    # ---- Kamera
    def _wege(self):
        """Je Satz eine ruhige Stellung (Anfang, Ende); dazwischen fliegt die Kamera."""
        self.k = []
        n = max(1, self.plaetze)
        orte = [self.ort(i) for i in range(n)] + [(0, 0)]
        x0, x1 = min(o[0] for o in orte) - 490, max(o[0] for o in orte) + 490
        y0, y1 = min(o[1] for o in orte) - 440, max(o[1] for o in orte) + 480
        ganz = min((W - 20) / (x1 - x0), 950 / (y1 - y0))
        for i, s in enumerate(self.b):
            v = 1 if i % 2 else -1
            if s["frage"]:
                a = ((x0 + x1) / 2, (y0 + y1) / 2 - 60, ganz * .97, 0.0)
                e = ((x0 + x1) / 2, (y0 + y1) / 2 - 60, ganz, .8)
            else:
                x, y = s["mitte"]
                a, e = (x - 26 * EFFEKT * v, y + 14 * EFFEKT, 1.04 - .06 * EFFEKT, -1.4 * EFFEKT * v), \
                    (x + 26 * EFFEKT * v, y - 10 * EFFEKT, 1.04 + .06 * EFFEKT, .8 * EFFEKT * v)
            self.k.append((a, e))

    def kamera(self, t):
        """(x, y, Zoom, Drehung, Kippen quer, Kippen hoch, Flugtempo dx, dy)"""
        def ruhe(j, t):
            a, e = self.k[j]
            p = klemm((t - self.b[j]["von"]) / max(1.2, min(self.b[j]["bis"], self.total) - self.b[j]["von"]))
            return [u + (v - u) * p for u, v in zip(a, e)]
        i = max(j for j, s in enumerate(self.b) if j == 0 or s["von"] - FLUG * .55 <= t)
        z = ruhe(i, t)
        if i == 0:
            q = ease(klemm(t / .9))
            return (*z[:2], z[2] * (1 + .16 * EFFEKT * (1 - q)), z[3] - 2 * EFFEKT * (1 - q), 0, 0, 0, 0)
        q = klemm((t - self.b[i]["von"] + FLUG * .55) / FLUG)
        if q >= 1 or self.k[i] == self.k[i - 1]:
            return (*z, 0, 0, 0, 0)
        v, s = ruhe(i - 1, t), weich(q)
        dx, dy, hoch = z[0] - v[0], z[1] - v[1], math.sin(math.pi * s)
        zoom = math.exp(math.log(v[2]) * (1 - s) + math.log(z[2]) * s) * (1 - (.26 if not self.b[i]["frage"] else 0) * EFFEKT * hoch)
        return (v[0] + dx * s, v[1] + dy * s, zoom, v[3] + (z[3] - v[3]) * s,
                hoch * max(-1, min(1, dx / DX)) * .20 * EFFEKT, hoch * max(-1, min(1, dy / DY)) * .20 * EFFEKT, dx * hoch, dy * hoch)

    @staticmethod
    def matrix(k):
        """Wand -> Bild, mit leichter Perspektive beim Flug."""
        x, y, z, rot, qx, qy = k[:6]
        c, s = math.cos(math.radians(rot)) * z, math.sin(math.radians(rot)) * z
        A = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]]) @ np.array([[1, 0, -x], [0, 1, -y], [0, 0, 1.0]])
        P = np.array([[1, 0, 0], [0, 1, 0], [qx / W, qy / W, 1.0]])
        return np.array([[1, 0, ZIEL[0]], [0, 1, ZIEL[1]], [0, 0, 1.0]]) @ P @ A

    # ---- Bild
    def bild(self, t):
        k = self.kamera(t)
        M = self.matrix(k)
        n = 1024 * 3       # Filzkachel dreifach, die Wand liegt größer dahinter
        Z = M @ np.array([[1.7, 0, math.floor(k[0] / 1740.8) * 1740.8 - 1.7 * n / 2],
                          [0, 1.7, math.floor(k[1] / 1740.8) * 1740.8 - 1.7 * n / 2], [0, 0, 1.0]])
        a = cv2.warpPerspective(self._stoff(), Z, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        self._faden(a, M, t)       # hinter den Fotos, sonst läuft er durch Gesichter
        for o in self.dinge:
            if o["ebene"] < 2:
                self._setzen(a, o, M, t)
        if self.kringel:
            self._kringel(a, M, t)
        self._nadeln(a, M, t)
        for o in self.dinge:
            if o["ebene"] >= 2:
                self._setzen(a, o, M, t)
        i = max(j for j, s in enumerate(self.b) if j == 0 or s["von"] - .05 <= t)
        s = self.b[i]
        weit = weich((t - next((x["von"] for x in self.b if x["frage"]), 1e9) + .3) / .6)
        a = cv2.multiply(a, licht(), scale=(1.22 + .2 * weit) / 255)
        ruck = int(min(30, math.hypot(k[6], k[7]) / 38 * EFFEKT))
        if ruck > 1:       # Bewegungsunschärfe in Flugrichtung
            kern = np.zeros((ruck * 2 + 1,) * 2, np.float32)
            wk = math.atan2(k[7], k[6])
            p = (int(round(ruck + ruck * math.cos(wk))), int(round(ruck + ruck * math.sin(wk))))
            cv2.line(kern, (2 * ruck - p[0], 2 * ruck - p[1]), p, 1.0)
            a = cv2.filter2D(a, -1, kern / kern.sum())
        for block in s["block"]:
            if not block["von"] - .05 <= t < block["bis"]:
                continue
            for wo in block["w"]:
                v = t - wo["von"] + .05
                if v > 0:
                    e = ease(v / .16)
                    einfuegen(a, wo["im"], wo["x"], wo["y"] + (1 - e) * (40 if wo["ist"] else 26) * EFFEKT, e)
        if s["folgen"]:
            v = t - s["von"] - .15
            if v > 0:
                tipp = .75
                im = folgenknopf(v > tipp + .12)
                gr = (.6 + .4 * feder(v / .4)) * (1 - .09 * math.exp(-((v - tipp) / .09) ** 2))
                im = cv2.resize(im, None, fx=gr, fy=gr, interpolation=cv2.INTER_AREA)
                einfuegen(a, im, W / 2 - im.shape[1] / 2, 690 - im.shape[0] / 2, klemm(v / .12))
        if s["quelle"] is not None:
            einfuegen(a, s["quelle"], RAND, 1672 - s["quelle"].shape[0])
        einfuegen(a, self.kopf, 0, 178)
        return a

    @staticmethod
    @functools.lru_cache(None)
    def _stoff():
        return np.tile(wandstoff(), (3, 3, 1))

    def _setzen(self, a, o, M, t):
        v = t - o["von"]
        if v <= 0:
            return
        im, gr, al, rot, y = o["im"], 1.0, 1.0, o["rot"], o["y"]
        if o["wie"] == "fall":
            e = ease(v / .4)
            gr, al, rot = 1 + .35 * EFFEKT * (1 - e), klemm(v / .12), rot + 9 * EFFEKT * (1 - e)
        elif o["wie"] == "schlag":
            e = ease(v / .18)
            gr, al = 1 + .7 * EFFEKT * (1 - e), klemm(v / .06)
        h, w = im.shape[:2]
        c, s = math.cos(math.radians(rot)) * gr, math.sin(math.radians(rot)) * gr
        L = np.array([[c, -s, o["x"]], [s, c, y], [0, 0, 1.0]]) @ np.array([[1, 0, -w / 2], [0, 1, -h / 2], [0, 0, 1.0]])
        G = M @ L
        e = np.array([[0, 0, 1], [w, 0, 1], [w, h, 1], [0, h, 1.0]]) @ G.T
        if (e[:, 2] <= .05).any():
            return
        e = e[:, :2] / e[:, 2:]
        x0, y0 = np.floor(e.min(0)).astype(int)
        x1, y1 = np.ceil(e.max(0)).astype(int)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 - x0 < 2 or y1 - y0 < 2:
            return
        if o["film"] is not None:
            f = filmbild(o["film"], max(0.0, t - o["start"]))
            im = im.copy()
            im[82:82 + f.shape[0], 82:82 + f.shape[1], :3] = f
        klein = max(np.linalg.norm(e[1] - e[0]) / w, .01)
        if klein < .55:    # stark verkleinert: vorher glatt herunterrechnen, sonst flimmert es
            k = max(klein * 1.4, .08)
            if o["film"] is None:
                im = o.setdefault("mini", {}).setdefault(round(k, 1), None)
                if im is None:
                    im = o["mini"][round(k, 1)] = cv2.resize(o["im"], None, fx=max(.1, round(k, 1)), fy=max(.1, round(k, 1)), interpolation=cv2.INTER_AREA)
            else:
                im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
            G = G @ np.diag([w / im.shape[1], h / im.shape[0], 1.0])
        G = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1.0]]) @ G
        einfuegen(a, cv2.warpPerspective(im, G, (int(x1 - x0), int(y1 - y0)), flags=cv2.INTER_LINEAR), x0, y0, al)

    @staticmethod
    def _punkte(M, p):
        q = np.c_[p, np.ones(len(p))] @ M.T
        return q[:, :2] / np.maximum(q[:, 2:], .05)

    def _strich(self, a, M, p, farbe, dick, dunkel=True):
        if len(p) < 2:
            return
        z = abs(np.linalg.det(M[:2, :2])) ** .5
        q = np.clip(self._punkte(M, p), -4000, 6000)
        for f, vers, d in (((26, 18, 16), 7 * z, dick), (farbe, 0, dick)) if dunkel else ((farbe, 0, dick),):
            cv2.polylines(a, [np.round((q + vers) * 16).astype(np.int32)], False, f, max(2, int(d * z)), cv2.LINE_AA, 4)

    def _faden(self, a, M, t):
        """Roter Faden von Nadel zu Nadel; er läuft der Kamera voraus."""
        da = [s for s in self.b if s["platz"] is not None]
        for i, s in enumerate(da):
            if i:
                p, q = np.array(da[i - 1]["nadel"]), np.array(s["nadel"])
                u = ease(klemm((t - s["von"] + FLUG * .62) / (FLUG * .75)))
                if u > 0:
                    x = np.linspace(0, u, 30)[:, None]
                    weg = p + (q - p) * x
                    weg[:, 1] += (4 * x * (1 - x))[:, 0] * 46      # hängt leicht durch
                    self._strich(a, M, weg, (232, 34, 42), 10)

    def _nadeln(self, a, M, t):
        da = [s for s in self.b if s["platz"] is not None]
        z = abs(np.linalg.det(M[:2, :2])) ** .5
        for i, s in enumerate(da):
            if t >= s["von"] - .1 or i == 0:
                x, y = self._punkte(M, np.array([s["nadel"]], float))[0]
                if -60 < x < W + 60 and -60 < y < H + 60:
                    r = max(4, int(21 * z))
                    cv2.circle(a, (int(x + 7 * z), int(y + 11 * z)), r, (22, 14, 12), -1, cv2.LINE_AA)
                    cv2.circle(a, (int(x), int(y)), r, (214, 26, 34), -1, cv2.LINE_AA)
                    cv2.circle(a, (int(x - 6 * z), int(y - 7 * z)), max(1, int(r * .32)), (255, 170, 168), -1, cv2.LINE_AA)

    def _kringel(self, a, M, t):
        """Filzstift-Kringel um das Land, zeichnet sich beim Rückblick über die ganze Wand."""
        von = next((s["von"] for s in self.b if s["frage"]), self.total)
        u = ease(klemm((t - von - .35) / .7))
        if u <= 0:
            return
        w = np.linspace(-2.2, -2.2 + 2 * math.pi * 1.12 * u, 70)
        r = 1 + .05 * np.sin(w * 1.7)
        self._strich(a, M, np.stack([self.kringel[0] * 1.12 * np.cos(w) * r, self.kringel[1] * 1.5 * np.sin(w) * r], 1), (206, 20, 30), 24, False)
