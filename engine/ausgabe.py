"""Stil "blau" für normale Nachrichten: Zeitungsseite bei Nacht.

Gerissene Fotoabzüge und Papierstreifen wie in einer Collage, dazu große klare Schrift auf dunklem Blau. Jeder Satz ist eine
eigene Seite, die Kamera fährt von Seite zu Seite. Hinter jeder Seite läuft ein Video (oder fährt das Foto) groß in Blau, davor
Raster, laufende Textspalten und ein riesiges Stichwort, damit nie eine leere oder starre Fläche bleibt.

Gleiche Felder je Satz wie im Kartenstil (engine/weltlage.py): foto, schild, zahl, wichtig. "ort" wird nicht gebraucht. Dazu
"film": läuft im Fotorahmen und im Hintergrund, mit "nur": "grund" allein im Hintergrund hinter dem Foto.
"""
import functools
import math
import os
import random
import re
import subprocess
import zlib

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import globus as g
from globus import ASSETS, H, W, ease, einfuegen, feder, klemm, schatten, schrift, umbruch, weich
from regie import Bild, nachweis, nur_wort
from weltlage import ableiten

NACHT, TIEF = (7, 12, 32), (12, 24, 66)
BLAU, HELL = (44, 104, 255), (126, 174, 255)
PAPIER, TINTE = (246, 242, 233), (14, 18, 34)
FAHRT = .62
RICHTUNG = ((1, 0), (0, 1), (1, 0), (0, -1))
RAND = 60


@functools.lru_cache(None)
def serif(s, fett=900):
    f = ImageFont.truetype(os.path.join(ASSETS, "fonts", "PlayfairDisplay.ttf"), s)
    f.set_variation_by_axes([fett])
    return f


class Film:
    """Stummer Ausschnitt, der im Fotorahmen und hinter der Seite läuft."""

    def __init__(self, m, dauer):
        self.datei, self.dauer, self.person = m["file"], dauer, bool(m.get("person"))
        self.fok = m.get("focus") or (.5, .5)
        self.nachweis = nachweis(m).replace("Video:", "Archivvideo:") if self.person else nachweis(m)

    def bilder(self, b, h, grau=False):
        """Alle Bilder, formatfüllend auf b x h beschnitten."""
        fx, fy = self.fok
        vf = (f"scale={b}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
              f"crop={b}:{h}:'max(0,min(iw-ow,iw*{fx}-ow/2))':'max(0,min(ih-oh,ih*{fy}-oh/2))'")
        roh = subprocess.run(["ffmpeg", "-v", "error", "-i", self.datei, "-t", f"{self.dauer:.2f}", "-vf", vf, "-f", "rawvideo",
                              "-pix_fmt", "gray" if grau else "rgb24", "-"], capture_output=True, check=True).stdout
        return np.frombuffer(roh, np.uint8).reshape((-1, h, b) if grau else (-1, h, b, 3))


def filmbild(bilder, u):
    """Bild zur Zeit u (Sekunden seit Satzbeginn); am Ende läuft der Film rückwärts weiter, statt stehenzubleiben."""
    i, n = max(0, int((u + FAHRT) * 30 + 1e-6)), len(bilder)
    i %= max(1, 2 * n - 2)
    return bilder[i if i < n else 2 * n - 2 - i]


# ----------------------------------------------------------------- Bausteine
def riss(im, rau=6):
    """Kante wie von Hand gerissen, mit weichem Schatten."""
    w, h = im.size
    z, p, n = random.Random(w * 7 + h), [], 20
    for x in range(0, w, n):
        p.append((x, z.uniform(0, rau)))
    for y in range(0, h, n):
        p.append((w - 1 - z.uniform(0, rau), y))
    for x in range(w, 0, -n):
        p.append((x, h - 1 - z.uniform(0, rau)))
    for y in range(h, 0, -n):
        p.append((z.uniform(0, rau), y))
    m = Image.new("L", (w * 2, h * 2))
    ImageDraw.Draw(m).polygon([(a * 2, b * 2) for a, b in p], fill=255)
    o = im.convert("RGBA")
    o.putalpha(m.resize((w, h), Image.LANCZOS))
    return np.asarray(schatten(o, 22, .6, 14))


def abzug(bild, b, h, ziel=.42, unterzeile=True):
    """Fotoabzug mit Papierrand, der Bildnachweis steht wie in der Zeitung darunter."""
    o = Image.new("RGB", (b + 40, h + (66 if unterzeile else 42)), PAPIER)
    filmbilder = bild.bilder(b, h) if isinstance(bild, Film) else None
    if filmbilder is None:
        q = bild.im
        s = max(b / q.shape[1], h / q.shape[0])
        im = Image.fromarray(q).resize((int(q.shape[1] * s + 1), int(q.shape[0] * s + 1)), Image.LANCZOS)
        x = int(min(max(bild.fok[0] * im.width - b / 2, 0), im.width - b))
        y = int(min(max(bild.fok[1] * im.height - h * ziel, 0), im.height - h))
        o.paste(im.crop((x, y, x + b, y + h)), (20, 20))
    if bild.nachweis and unterzeile:
        t = 22
        while schrift(t, 550).getlength(bild.nachweis) > b and t > 15:
            t -= 1
        ImageDraw.Draw(o).text((22, h + 44), bild.nachweis, font=schrift(t, 550), fill=(92, 96, 110), anchor="lm")
    return riss(o, 7), filmbilder


def papierschrift(text, s):
    """Serifen für Wörter, Grotesk für Zahlen (die Ziffern der Serifenschrift tanzen auf der Zeile)."""
    return schrift(s, 850, 95) if any(c.isdigit() for c in text) else serif(s)


def streifen(text, s, art):
    """Ein Wort auf Papier (serif) oder auf blauem Block (Grotesk)."""
    f = papierschrift(text, s) if art == "papier" else schrift(s, 850, 95)
    im = Image.new("RGB", (int(f.getlength(text)) + 40, int(s * 1.24)), PAPIER if art == "papier" else BLAU)
    ImageDraw.Draw(im).text((20, s * .95), text, font=f, fill=TINTE if art == "papier" else (255, 255, 255), anchor="ls")
    return riss(im, 5) if art == "papier" else np.asarray(schatten(im.convert("RGBA"), 16, .5, 10))


def schild(text, sub):
    """Namensschild: blauer Block, darunter Papierzeile."""
    z = 54
    while schrift(z, 850, 105).getlength(text.upper()) > 700 and z > 30:
        z -= 2
    f, k = schrift(z, 850, 105), schrift(34, 600)
    b1, b2 = int(f.getlength(text.upper())) + 44, int(k.getlength(sub)) + 36 if sub else 0
    o = Image.new("RGBA", (max(b1, b2), int(z * 1.5) + (52 if sub else 0)))
    d = ImageDraw.Draw(o)
    d.rectangle((0, 0, b1, int(z * 1.5)), fill=BLAU)
    d.text((22, z * 1.12), text.upper(), font=f, fill=(255, 255, 255), anchor="ls")
    if sub:
        d.rectangle((0, int(z * 1.5), b2, o.height), fill=PAPIER)
        d.text((18, int(z * 1.5) + 27), sub, font=k, fill=TINTE, anchor="lm")
    return np.asarray(schatten(o, 16, .5, 10))


@functools.lru_cache(4096)
def wortbild(text, s):
    f = schrift(s, 850, 95)
    im = Image.new("RGBA", (int(f.getlength(text)) + 40, int(s * 1.35)))
    sch = Image.new("RGBA", im.size)
    ImageDraw.Draw(sch).text((20, s + 6), text, font=f, fill=(0, 4, 20, 230), anchor="ls", stroke_width=5, stroke_fill=(0, 4, 20, 230))
    im = sch.filter(ImageFilter.GaussianBlur(8))
    ImageDraw.Draw(im).text((20, s), text, font=f, fill=(255, 255, 255), anchor="ls")
    return np.asarray(im)


@functools.lru_cache(None)
def raster():
    """Abstand jedes Bildpunkts zur Mitte seines Druckpunkts und das Licht über die Höhe."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u, v, zelle = (xx + yy) * .7071, (xx - yy) * .7071, 11.0
    d = np.hypot(u % zelle - zelle / 2, v % zelle - zelle / 2)
    licht = np.interp(np.arange(H), [0, 200, 560, 960, 1400, H], [.5, .8, 1, .66, .46, .34]).astype(np.float32)
    ton = np.arange(256, dtype=np.float32)[:, None] / 255
    tab = np.array(NACHT, np.float32) * (1 - ton) + np.array((56, 112, 255), np.float32) * ton
    return d, np.repeat(licht[:, None], W, 1), tab.astype(np.uint8).reshape(1, 256, 3)


class Grund:
    """Hintergrund einer Seite: Film oder Foto in Blau, Druckraster, laufende Textspalten, riesiges Stichwort."""
    B, HO = 450, 780    # Bilder in kleiner Größe, das Raster macht daraus wieder ein scharfes Bild

    def __init__(self, bild, film, text, stichwort, nr):
        b, h = self.B, self.HO
        self.richtung = -1 if nr % 2 else 1
        self.film = film is not None
        if film is not None:
            q = film.bilder(b, h, grau=True)
            lo, hi = np.percentile(q[::10], (2, 98))
            tab = np.clip((np.arange(256) - lo) * 235 / max(hi - lo, 40) + 12, 0, 255).astype(np.uint8)
            self.grau = [cv2.GaussianBlur(cv2.LUT(x, tab), (0, 0), 4 if film.person else .7) for x in q]
        elif bild is not None:
            q = bild.im
            s = max(b / q.shape[1], h / q.shape[0]) * 1.25
            q = cv2.resize(q, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            x = int(min(max(bild.fok[0] * q.shape[1] - b / 2, 0), q.shape[1] - b))
            y = int(min(max(bild.fok[1] * q.shape[0] - h * .4, 0), q.shape[0] - h))
            g1 = cv2.createCLAHE(2.0, (4, 4)).apply(cv2.cvtColor(q[y:y + h, x:x + b], cv2.COLOR_RGB2GRAY))
            self.grau = [cv2.GaussianBlur(g1, (0, 0), 7 if bild.person else 2.2)]
        else:
            self.grau = [np.full((h, b), 76, np.uint8)]
        # Satzspiegel: drei Spalten mit dem eigenen Text, sie laufen langsam nach oben
        lay = Image.new("RGB", (W, 1100))
        dr = ImageDraw.Draw(lay)
        f, spalte = serif(30, 500), W // 3
        z = umbruch(" ".join([text] * 16), f, spalte - 50)
        for k in range(3):
            for j in range(25):
                dr.text((24 + k * spalte, j * 44), z[(j + k * 17) % len(z)], font=f, fill=(15, 19, 26))
            if k:
                dr.line((k * spalte, 0, k * spalte, 1100), fill=(22, 28, 38), width=2)
        self.spalten = np.asarray(lay)
        # Riesiges Stichwort, nur als Umriss, zieht quer durchs Bild
        s = 520
        while serif(s).getlength(stichwort) > W * 1.5 and s > 200:
            s -= 10
        lay = Image.new("RGB", (int(serif(s).getlength(stichwort)) + 80, int(s * 1.3)))
        ImageDraw.Draw(lay).text((lay.width / 2, lay.height / 2), stichwort, font=serif(s), fill=(8, 11, 18), anchor="mm",
                                 stroke_width=3, stroke_fill=(36, 48, 70))
        self.wort = np.asarray(lay)

    def zeichnen(self, u, p, ox):
        d, licht, tab = raster()
        q = filmbild(self.grau, u)
        z = W / 405 * ((1.0 + .06 * p) if self.film else (1.02 + .20 * p))
        mx = (self.B * z - W) / 2 - ox * .35 + self.richtung * (20 if self.film else 80) * (p - .5)
        my = (self.HO * z - H) * (.5 if self.film else .5 - .3 * (p - .5))
        g1 = cv2.warpAffine(q, np.float32([[z, 0, -mx], [0, z, -my]]), (W, H), flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_REFLECT).astype(np.float32) / 255
        punkt = np.clip(g1 * 7.2 - d + .5, 0, 1)
        fest, dazu = (.62, .52) if self.film else (.42, .30)
        ton = np.minimum(g1 * (fest + dazu * punkt), 1) * licht * 255
        a = cv2.LUT(cv2.cvtColor(ton.astype(np.uint8), cv2.COLOR_GRAY2RGB), tab)
        # Wort und Spalten liegen als Licht obenauf
        ho, br = self.wort.shape[:2]
        x = int((W - br) / 2 + self.richtung * 46 * (u - 1.5) + ox * .6)
        x0, x1 = max(0, x), min(W, x + br)
        if x1 > x0:
            y = 330
            a[y:y + ho, x0:x1] = cv2.add(a[y:y + ho, x0:x1], self.wort[:, x0 - x:x1 - x])
        j = int((u + 1) * 26) % 396    # reicht für 15 Sekunden, so lang ist kein Satz
        a[1230:] = cv2.add(a[1230:], self.spalten[j:j + H - 1230])
        return a


# ----------------------------------------------------------------- Seiten
class Ausgabe:
    wechsel = ""    # "" = Kamera fährt zur nächsten Seite, "zoom" und "stapel" sind Varianten zum Ausprobieren

    def __init__(self, spec, beats, total, audio=None):
        self.total, self.sfx = total, [(0.0, "tief")]
        self.sz = []
        self.kopf = kopfzeile(next((s["kicker"] for s in spec["scenes"] if s.get("kicker")), "Nachrichten"), spec.get("tag") or "")
        self.los = zlib.crc32(str(spec["scenes"][0].get("text", "")).encode())
        zeiten, fotos = g.wortzeiten(beats, audio), {}
        quellen = [(sc, q, i) for i, sc in enumerate(spec["scenes"]) for q in ableiten(sc)]
        self.szenen = len(spec["scenes"])
        self.s, letztes, px, py = [], None, 0, 0
        for n, (b, w, (sc, q, szene)) in enumerate(zip(beats, zeiten, quellen)):
            if sc["type"] not in g.KANN or (sc["type"] == "media" and (sc.get("media") or {}).get("kind", "photo") != "photo"):
                raise ValueError(f"Szene '{sc['type']}' kann dieser Stil noch nicht")
            m = q.get("foto") or q.get("objekt")
            if m:
                person = bool(m.get("person"))
                if (m["file"], person) not in fotos:
                    fotos[m["file"], person] = Bild(m, person)
                bild = fotos[m["file"], person]
            else:
                bild = letztes
            if n:
                dx, dy = RICHTUNG[(n - 1 + self.los) % 4]
                px, py = px + dx * 1500, py + dy * 2300
            fm = q.get("film")
            film = Film(fm, (beats[n + 1]["start"] if n + 1 < len(beats) else total) - b["start"] + 2 * FAHRT) if fm else None
            s = {"von": b["start"], "bis": beats[n + 1]["start"] if n + 1 < len(beats) else total + 9, "x": px, "y": py, "w": w,
                 "o": [], "szene": szene}
            vorn = film if film and fm.get("nur") != "grund" else bild
            self._seite(s, sc, q, bild, vorn, film, vorn is letztes and n > 0, n)
            letztes = vorn if vorn is bild else letztes or bild
            self.s.append(s)

    # ---- Seite aufbauen
    def _seite(self, s, sc, q, foto, bild, film, gleich, n):
        """bild steht im Rahmen (Foto oder Film), film läuft im Hintergrund, ohne Film fährt dort das Foto."""
        an, w = (s["von"] - .28 if n else -9), s["w"]
        name = (q.get("schild") or {}).get("text", "")
        art = "frage" if sc["type"] == "question" else "zahl" if q.get("zahl") else "zitat" if zitat(sc, w) else "foto"
        s["art"] = art
        s["folgen"] = art == "frage" and any(nur_wort(x) in ("folg", "folgt") for _, x in w)
        gross = [k for k, (_, x) in enumerate(w) if k and x[:1].isupper() and len(nur_wort(x)) > 3]
        k = max(gross or range(len(w)), key=lambda k: len(w[k][1]))
        haupt = w[k][1]
        s["grund"] = Grund(foto, film, " ".join(x for _, x in w), (name.split()[-1] if name else haupt.strip(".,:;!?„“\"")), n)
        wichtig = {nur_wort(x) for x in q["wichtig"]}
        if not wichtig & {nur_wort(x) for _, x in w}:
            wichtig = {nur_wort(w[j][1]) for j in (k - 1, k, k + 1) if j == k or j in gross}  # Vor- und Nachname zusammen
        unter = (q.get("schild") or {}).get("sub") or ""
        unter = "" if "„" in unter else unter   # Zitate stehen groß auf der eigenen Seite
        o, kipp = s["o"], -1 if n % 2 else 1
        # Verdeckt etwas den Rand des Abzugs, steht der Bildnachweis unten bei der Quelle.
        frei = art == "frage" or (art == "foto" and not q.get("schild") and not gleich)
        s["quelle"] = zeile_quelle(sc, "" if frei or bild is None else bild.nachweis,
                                    film.nachweis if film and film is not bild else "")

        def dazu(im, x, y, rot, von, wie, tiefe=1.0):
            im, laufend = im if isinstance(im, tuple) else (im, None)
            o.append({"film": laufend, "im": im, "x": x, "y": y, "rot": rot, "von": von, "wie": wie, "t": tiefe})
        # Der Text endet über der Quellenzeile, auch wenn sie mit Bildnachweisen drei und mehr Zeilen hat.
        tief = 1664 - (s["quelle"].shape[0] if s["quelle"] is not None else 0)
        y0, unten, smax = 1150, min(1590, tief), 144
        if art == "zahl":
            z = str(q["zahl"])
            gr = 380
            while schrift(gr, 900, 90).getlength(z) > 850:
                gr -= 8
            f = schrift(gr, 900, 90)
            im = Image.new("RGB", (int(f.getlength(z)) + 90, int(gr * 1.22)), PAPIER)
            ImageDraw.Draw(im).text((45, gr * .97), z, font=f, fill=TINTE, anchor="ls")
            von = next((t for t, x in w if any(c.isdigit() for c in x)), s["von"])
            if bild is not None:
                dazu(abzug(bild, 760, 520, unterzeile=frei), W / 2 + 60 * kipp, 585, 3 * kipp, an, "druck")
            dazu(riss(im, 9), W / 2, 900, -3 * kipp, von - .05, "stempel", 1.06)
            y0 = 1160
        elif art == "zitat":
            text, von = zitat(sc, w)
            if bild is not None:
                dazu(abzug(bild, 520, 560, unterzeile=frei), W / 2 + 190, 615, 4, an, "druck")
            z = 170
            while max(serif(z).getlength(x) for x in text.split()) > 860 or len(umbruch(text, serif(z), 880)) * z * 1.2 > 460:
                z -= 6
            for i, zl in enumerate(umbruch(text, serif(z), 880)):
                dazu(streifen(zl, z, "papier"), W / 2 - 30 + 40 * (i % 2), 1000 + i * z * 1.2, -2 + 3 * (i % 2), von + .16 * i, "stempel", 1.05)
            dazu(anfuehrung(), 190, 600, -4, an + .15, "druck")
            davor = [x for x in w if x[0] < von - .05]
            danach = w[len(davor) + len(text.split()):]
            s["block"] = bloecke(davor, wichtig, 1310, min(1535, tief), 96)
            if len(danach) > 1:  # nach dem Zitat geht der Satz weiter
                if s["block"]:
                    s["block"][-1]["bis"] = danach[0][0] - .06
                s["block"] += bloecke(danach, wichtig, 1310, min(1535, tief), 96)
            if name:
                dazu(schild(name, unter), 330, 850, 0, an + .3, "wisch", 1.08)
            return
        elif art == "frage":
            if bild is not None:
                dazu(abzug(bild, 880, 520), W / 2, 585, 2 * kipp, an, "druck")
            y0, unten, smax = 945, 1365, 150
        elif bild is not None:
            hoch = not isinstance(bild, Film) and (bild.person or bild.im.shape[0] > bild.im.shape[1] * 1.05)
            v = (n + self.los) % 3
            if gleich:  # gleiches Foto wie davor: anderer Ausschnitt, zwei Abzüge übereinander
                dazu(abzug(bild, 470, 560, .5, unterzeile=frei), W / 2 - 215 * kipp, 640, -6 * kipp, an, "druck", .94)
                dazu(abzug(bild, 600, 700, unterzeile=frei), W / 2 + 130 * kipp, 676, 4 * kipp, an + .12, "druck")
            elif hoch:
                x = W / 2 + (110 if v == 0 else -110 if v == 1 else 0)
                dazu(blaublock(640, 760), x + 46 * kipp, 690 + 40, 5 * kipp, an, "druck", .95)
                dazu(abzug(bild, 660, 720, unterzeile=frei), x, 690, -3 * kipp, an + .08, "druck")
            else:
                dazu(blaublock(860, 600), W / 2 + 40 * kipp, 680, 4 * kipp, an, "druck", .95)
                dazu(abzug(bild, 900, 640, unterzeile=frei), W / 2, 645, -2 * kipp, an + .08, "druck")
        if q.get("schild") and art == "foto":
            im = schild(name, unter)
            dazu(im, 40 + im.shape[1] / 2, 1035, 0, s["von"] + (.25 if n else 0), "wisch", 1.08)
            y0 = 1185
        s["block"] = bloecke(w, wichtig, y0, unten, smax)
        if n == 0 and s["block"]:  # Der Anfang des ersten Satzes steht schon im ersten Bild, der Rest kommt mit der Stimme.
            erster = s["block"][0]
            erster["von"] = -1.0
            for wo in erster["w"]:
                wo["von"] = -1.0
        if n:
            self.sfx.append((s["von"], "plopp"))

    # ---- Bild
    def bild(self, t):
        i = max(j for j, s in enumerate(self.s) if j == 0 or s["von"] - FAHRT * .5 <= t)
        s = self.s[i]
        q = weich((t - s["von"] + FAHRT * .5) / FAHRT) if i else 1.0
        if q >= 1:
            a = self._seite_zeichnen(s, t, 0, 0)
        elif self.wechsel:
            a = getattr(self, "_" + self.wechsel)(self._seite_zeichnen(self.s[i - 1], t, 0, 0), self._seite_zeichnen(s, t, 0, 0), q, i)
        else:  # Kamera fährt: alte Seite hinaus, neue herein
            v = self.s[i - 1]
            dx, dy = s["x"] - v["x"], s["y"] - v["y"]
            dx, dy = (W if dx else 0), (H if dy > 0 else -H if dy < 0 else 0)
            a = self._seite_zeichnen(v, t, -dx * q, -dy * q)
            b = self._seite_zeichnen(s, t, dx * (1 - q), dy * (1 - q))
            if dx:
                x = int(W * (1 - q))
                a[:, x:] = b[:, x:]
                cv2.rectangle(a, (x - 7, 0), (x + 7, H), BLAU, -1)
            else:
                y = int(H * (1 - q)) if dy > 0 else int(H * q)
                if dy > 0:
                    a[y:] = b[y:]
                else:
                    a[:y] = b[:y]
                cv2.rectangle(a, (0, y - 7), (W, y + 7), BLAU, -1)
            n = 1 + 2 * int(17 * math.sin(math.pi * q))
            if n > 1:
                a = cv2.blur(a, (n, 1) if dx else (1, n))
        self._kopf(a, s, t)
        return a

    @staticmethod
    def _zoom(alt, neu, q, i):
        """Die Kamera stürzt in die alte Seite hinein, dahinter öffnet sich die neue."""
        def nah(im, k, dreh):
            M = cv2.getRotationMatrix2D((W / 2, 645), dreh, k)
            return cv2.warpAffine(im, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        r = 1 if i % 2 else -1
        a = nah(alt, 1 + 3.2 * q * q, 9 * q * r)
        b = nah(neu, .55 + .45 * q, -7 * (1 - q) * r)
        al = weich((q - .3) / .4)
        a = cv2.addWeighted(a, 1 - al, b, al, 0)
        blitz = int(70 * math.exp(-((q - .5) / .12) ** 2))
        return cv2.add(a, np.full_like(a, 1) * np.array([blitz // 3, blitz // 2, blitz], np.uint8)) if blitz else a

    @staticmethod
    def _stapel(alt, neu, q, i):
        """Die neue Seite fällt wie ein Blatt auf den Stapel, die alte rutscht nach hinten."""
        r = 1 if i % 2 else -1
        M = cv2.getRotationMatrix2D((W / 2, H / 2), -5 * q * r, 1 - .16 * q)
        a = cv2.warpAffine(alt, M, (W, H), flags=cv2.INTER_LINEAR, borderValue=TIEF)
        a = cv2.convertScaleAbs(a, alpha=1 - .6 * q)
        M = cv2.getRotationMatrix2D((W / 2, H / 2), 16 * (1 - q) * r, 1 + .25 * (1 - q))
        M[0, 2] += (1 - q) * 500 * r
        M[1, 2] -= (1 - q) * H * 1.15
        blatt = neu.copy()
        rand = int(26 * min(1, (1 - q) * 6))     # Papierrand, der beim Aufliegen verschwindet
        if rand:
            cv2.rectangle(blatt, (0, 0), (W - 1, H - 1), PAPIER, rand * 2)
        maske = cv2.warpAffine(np.full((H, W), 255, np.uint8), M, (W, H), flags=cv2.INTER_LINEAR)
        dunkel = cv2.GaussianBlur(cv2.warpAffine(maske, np.float32([[1, 0, 0], [0, 1, 40]]), (W, H)), (0, 0), 30)
        a = cv2.multiply(a, cv2.cvtColor(255 - (dunkel * .6).astype(np.uint8), cv2.COLOR_GRAY2RGB), scale=1 / 255)
        b = cv2.warpAffine(blatt, M, (W, H), flags=cv2.INTER_LINEAR)
        m = cv2.cvtColor(maske, cv2.COLOR_GRAY2RGB)
        return cv2.add(cv2.multiply(a, 255 - m, scale=1 / 255), cv2.multiply(b, m, scale=1 / 255))

    def _seite_zeichnen(self, s, t, ox, oy):
        u = t - s["von"]
        p = klemm(u / max(1.5, min(s["bis"], self.total) - s["von"]))
        a = s["grund"].zeichnen(u, p, ox)
        for k, o in enumerate(s["o"]):
            v = t - o["von"]
            if v <= 0:
                continue
            im, kx, drehen, al = o["im"], 1.0, o["rot"], 1.0
            if o["film"] is not None:  # Bild des Films in den Rahmen legen (60 Schattenrand, 20 Papierrand)
                f = filmbild(o["film"], u)
                im = im.copy()
                im[80:80 + f.shape[0], 80:80 + f.shape[1], :3] = f
            x, y = o["x"] + ox * o["t"], o["y"] + oy * o["t"]
            if o["wie"] == "druck":
                e = ease(v / .42)
                y += (1 - e) * 260
                drehen += (1 - e) * (10 if k % 2 else -10)
                kx = 1 + .035 * p * o["t"]
                al = klemm(v / .1)
            elif o["wie"] == "stempel":
                e = ease(v / .2)
                kx, al = 1.45 - .45 * e + .02 * p, klemm(v / .07)
            else:  # wisch: von links freilegen
                e = ease(v / .32)
                b = max(1, int(im.shape[1] * e))
                x -= (im.shape[1] - b) / 2
                im = im[:, :b]
            drehen += .5 * math.sin(t * .9 + k)
            self._setzen(a, im, x, y, drehen, kx, al)
        for block in s["block"]:
            if not block["von"] - .06 <= t < block["bis"]:
                continue
            for wo in block["w"]:
                v = t - wo["von"] + .06
                if v <= 0:
                    continue
                e = ease(v / .2)
                im = wo["im"]
                if wo["fest"]:
                    self._setzen(a, im, wo["x"] + im.shape[1] / 2 + ox, wo["y"] + im.shape[0] / 2 + oy, wo["rot"], 1.25 - .25 * e, klemm(v / .06))
                else:
                    einfuegen(a, im, wo["x"] + ox, wo["y"] + oy + (1 - e) * 34, e)
        if s["art"] == "frage":
            ende = min(max(x["von"] for b in s["block"] for x in b["w"]) + .4, self.total - 1.5)
            v = t - ende
            if v > 0:
                text = "+ Jetzt folgen" if s["folgen"] else "Schreib es in die Kommentare"
                im = eingabe(text[:int(len(text) * klemm((v - .15) / .7))] + ("|" if int(t * 3) % 2 else ""))
                hoch = s["quelle"].shape[0] if s["quelle"] is not None else 0
                self._setzen(a, im, W / 2 + ox, 1590 - hoch + oy, 0, .7 + .3 * feder(v / .3), klemm(v / .1))
        if s["quelle"] is not None:
            einfuegen(a, s["quelle"], RAND + ox, 1672 - s["quelle"].shape[0] + oy)
        return a

    @staticmethod
    def _setzen(a, im, x, y, rot, k, al):
        h, w = im.shape[:2]
        if abs(rot) < .05 and abs(k - 1) < .004:
            einfuegen(a, im, x - w / 2, y - h / 2, al)
            return
        c, s = abs(math.cos(math.radians(rot))) * k, abs(math.sin(math.radians(rot))) * k
        nw, nh = int(w * c + h * s) + 2, int(w * s + h * c) + 2
        if x + nw / 2 < 0 or x - nw / 2 > W or y + nh / 2 < 0 or y - nh / 2 > H:
            return
        fx, fy = x - nw / 2, y - nh / 2
        M = cv2.getRotationMatrix2D((w / 2, h / 2), -rot, k)
        M[0, 2] += nw / 2 - w / 2 + fx - math.floor(fx)   # Bruchteile von Pixeln mitnehmen, sonst zittert die Bewegung
        M[1, 2] += nh / 2 - h / 2 + fy - math.floor(fy)
        einfuegen(a, cv2.warpAffine(im, M, (nw + 1, nh + 1), flags=cv2.INTER_LINEAR), math.floor(fx), math.floor(fy), al)

    def _kopf(self, a, s, t):
        """Zeitungskopf mit Fortschritt je Szene."""
        einfuegen(a, self.kopf, 0, 178)
        n, b = self.szenen, (W - 2 * RAND - 10 * (self.szenen - 1)) / self.szenen
        for i in range(n):
            teile = [x for x in self.s if x["szene"] == i]
            p = klemm((t - teile[0]["von"]) / (min(teile[-1]["bis"], self.total) - teile[0]["von"]))
            x = RAND + i * (b + 10)
            cv2.rectangle(a, (int(x), 262), (int(x + b), 267), (58, 76, 130), -1)
            if p > 0:
                cv2.rectangle(a, (int(x), 262), (int(x + b * p), 267), HELL, -1)


def bloecke(w, wichtig, y0, unten, smax):
    """Untertitel als große Schlagzeile: höchstens drei bis vier Zeilen, dann kommt der nächste Block."""
    if not w:
        return []
    # an Satzzeichen oder nach 8 Wörtern teilen
    teile, c = [], []
    for i, x in enumerate(w):
        c.append(x)
        rest = len(w) - i - 1
        if rest and (len(c) >= 8 or (x[1][-1] in ".,:?!" and len(c) >= 4 and rest >= 2)) and rest >= 2:
            teile.append(c)
            c = []
    teile.append(c)
    aus = []
    for k, teil in enumerate(teile):
        for s in range(smax, 60, -4):
            f, z = schrift(s, 850, 95), [[]]

            def breite(x):
                return (papierschrift(x, s).getlength(x) + 52) if nur_wort(x) in wichtig else f.getlength(x) + 24
            for t, x in teil:
                if z[-1] and sum(breite(q[1]) for q in z[-1]) + breite(x) > W - 2 * RAND + 10:
                    z.append([])
                z[-1].append((t, x))
            if len(z) * s * 1.24 <= unten - y0 and max(sum(breite(q[1]) for q in r) for r in z) <= W - 2 * RAND + 20:
                break
        b = {"von": teil[0][0], "bis": teile[k + 1][0][0] - .06 if k + 1 < len(teile) else 1e9, "w": []}
        n = 0
        for i, r in enumerate(z):
            x = RAND
            for t, wort in r:
                y = y0 + i * s * 1.24
                if nur_wort(wort) in wichtig:
                    im = streifen(wort, s, "papier")
                    rand = (im.shape[1] - (int(papierschrift(wort, s).getlength(wort)) + 40)) / 2
                    hoch = (im.shape[0] - int(s * 1.24)) / 2
                    b["w"].append({"im": im, "x": x - rand, "y": y - hoch - s * .02, "von": t, "fest": True, "rot": (-1.6, 1.2)[n % 2]})
                    n += 1
                else:
                    b["w"].append({"im": wortbild(wort, s), "x": x - 20, "y": y, "von": t, "fest": False, "rot": 0})
                x += breite(wort)
        aus.append(b)
    return aus


def zitat(sc, w):
    """(Zitat, Zeit), wenn ein Zitat aus dem Bildtext in diesem Satz wörtlich gesprochen wird."""
    texte = [sc.get("text") or ""] + [c.get("small") or "" for c in sc.get("cards") or []]
    m = next((m.group(1) for x in texte for m in [re.search(r"„([^“”\"]+)[“”\"]", x)] if m), None)
    if not m:
        return None
    ziel, da = [nur_wort(x) for x in m.split()], [nur_wort(x) for _, x in w]
    k = next((i for i in range(len(da)) if da[i:i + len(ziel)] == ziel), None)
    return None if k is None else ("„" + m + "“", w[k][0])


@functools.lru_cache(None)
def anfuehrung():
    im = Image.new("RGBA", (330, 330), BLAU + (255,))
    ImageDraw.Draw(im).text((165, 400), "“", font=serif(520), fill=(255, 255, 255), anchor="ms")
    return np.asarray(schatten(im, 22, .55, 14))


@functools.lru_cache(None)
def blaublock(b, h):
    im = Image.new("RGBA", (b, h), BLAU + (255,))
    d = ImageDraw.Draw(im)
    for x in range(-h, b, 26):
        d.line((x, h, x + h, 0), fill=(70, 128, 255, 255), width=5)
    return np.asarray(schatten(im, 24, .55, 16))


def kopfzeile(reihe, tag):
    im = Image.new("RGBA", (W, 84))
    d = ImageDraw.Draw(im)
    f = serif(44)
    b = int(f.getlength(reihe)) + 34
    d.rectangle((RAND, 6, RAND + b, 66), fill=PAPIER)
    d.text((RAND + 17, 51), reihe, font=f, fill=TINTE, anchor="ls")
    k = 30
    while schrift(k, 650).getlength(tag) > W - 2 * RAND - b - 30 and k > 18:
        k -= 1
    d.text((W - RAND, 38), tag, font=schrift(k, 650), fill=(214, 226, 255), anchor="rm")
    return np.asarray(im)


def zeile_quelle(sc, *nachweise):
    z = list(sc.get("lines") or []) if sc["type"] == "question" else [sc["source"]] if sc.get("source") else []
    z += [x for x in nachweise if x]
    if not z:
        return None
    f = schrift(26, 550)
    z = [x for q in z for x in umbruch(q, f, W - 2 * RAND - 24)][:5]
    im = Image.new("RGBA", (W - 2 * RAND, 34 * len(z) + 6))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 4, 5, im.height - 4), fill=BLAU)
    for i, x in enumerate(z):
        d.text((20, 20 + i * 34), x, font=f, fill=(206, 218, 246), anchor="lm")
    return np.asarray(im)


@functools.lru_cache(64)
def eingabe(text):
    im = Image.new("RGBA", (920, 116), PAPIER + (255,))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 14, 116), fill=BLAU)
    d.text((44, 60), text, font=schrift(48, 650), fill=TINTE, anchor="lm")
    return np.asarray(schatten(im, 18, .5, 12))
