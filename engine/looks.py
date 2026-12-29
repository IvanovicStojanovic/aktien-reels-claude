"""Weitere Looks zum Ausprobieren (engine/neugier.py). Gleiche Felder je Satz wie der Stil "blau": foto, film, schild, zahl, wichtig.

  plakat  heller Grund, Foto in Kreis oder Karte, sehr große dunkle Schrift; ein Farbkreis wischt von Satz zu Satz.
  raum    dunkler 3D-Raum, die Bilder stehen darin wie Leinwände und die Kamera fliegt von Bild zu Bild.

Neuer Look: Klasse mit bild(t) und sfx, unten in LOOKS eintragen, dazu eine Variante in config.json (neugier.dimensionen.look).
"""
import functools
import math

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import globus as g
from ausgabe import RAND, Film, filmbild
from globus import H, W, ease, einfuegen, feder, klemm, rund, schatten, schrift, umbruch, weich
from regie import Bild, nur_wort
from weltlage import ableiten

UNTEN = 1590          # tiefer steht kein Text, dort liegt die Leiste von Instagram


# ----------------------------------------------------------------- Bausteine
@functools.lru_cache(4096)
def wortbild(text, s, farbe, kasten=None, licht=False):
    f = schrift(s, 850, 95)
    im = Image.new("RGBA", (int(f.getlength(text)) + 44, int(s * 1.3)))
    d = ImageDraw.Draw(im)
    if kasten:
        d.rounded_rectangle((4, 2, im.width - 4, im.height - 4), s * .14, fill=kasten + (255,))
    elif licht:
        d.text((22, s * 1.0 + 5), text, font=f, fill=(0, 0, 0, 220), anchor="ls", stroke_width=5, stroke_fill=(0, 0, 0, 220))
        im = im.filter(ImageFilter.GaussianBlur(7))
        d = ImageDraw.Draw(im)
    d.text((22, s), text, font=f, fill=farbe + (255,), anchor="ls")
    return np.asarray(im)


def satzbloecke(w, wichtig, y0, unten, smax, farbe, betont, kasten, licht=False, mitte=False):
    """Wörter mit Zeit und Platz. Lange Sätze werden in Blöcke geteilt, die einander ablösen."""
    teile, c = [], []
    for i, x in enumerate(w):
        c.append(x)
        rest = len(w) - i - 1
        if rest >= 3 and (len(c) >= 9 or (x[1][-1] in ".,:?!" and len(c) >= 4)):
            teile.append(c)
            c = []
    teile.append(c)
    aus, breit = [], W - 2 * RAND
    for k, teil in enumerate(teile):
        for s in range(smax, 56, -4):
            f, z = schrift(s, 850, 95), [[]]
            br = lambda x: f.getlength(x) + s * .24 + (24 if kasten and nur_wort(x) in wichtig else 0)  # noqa: B023,E731
            for x in teil:
                if z[-1] and sum(br(q[1]) for q in z[-1]) + br(x[1]) > breit:
                    z.append([])
                z[-1].append(x)
            if len(z) * s * 1.22 <= unten - y0 and max(sum(br(q[1]) for q in r) for r in z) <= breit + s * .24:
                break
        worte = []
        for i, r in enumerate(z):
            x = RAND + (max(0, breit - sum(br(q[1]) for q in r)) / 2 if mitte else 0)
            for t, wort in r:
                an = nur_wort(wort) in wichtig
                im = wortbild(wort, s, betont if an else farbe, kasten if an else None, licht)
                worte.append({"im": im, "x": x - 22 + (12 if an and kasten else 0), "y": y0 + i * s * 1.22, "von": t})
                x += br(wort)
        aus.append({"von": teil[0][0], "bis": teile[k + 1][0][0] - .05 if k + 1 < len(teile) else 1e9, "w": worte})
    return aus


def zeilenbild(texte, farbe, hoechstens=5):
    f = schrift(26, 550)
    z = [x for q in texte if q for x in umbruch(q, f, W - 2 * RAND)][:hoechstens]
    if not z:
        return None
    im = Image.new("RGBA", (W - 2 * RAND, 34 * len(z) + 4))
    for i, x in enumerate(z):
        ImageDraw.Draw(im).text((0, 18 + i * 34), x, font=f, fill=farbe + (255,), anchor="lm")
    return np.asarray(im)


def namensschild(text, sub, grund, farbe):
    s = 50
    while schrift(s, 850, 100).getlength(text) > 760 and s > 28:
        s -= 2
    f, k = schrift(s, 850, 100), schrift(32, 600)
    im = Image.new("RGBA", (int(max(f.getlength(text), k.getlength(sub))) + 52, int(s * 1.45) + (42 if sub else 0)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, im.height - 1), 16, fill=grund + (255,))
    d.text((26, s * 1.08), text, font=f, fill=farbe + (255,), anchor="ls")
    if sub:
        d.text((26, int(s * 1.45) + 10), sub, font=k, fill=farbe + (255,), anchor="lm")
    return np.asarray(schatten(im, 14, .4, 8))


def ausschnitt(bild, b, h, ziel=.42):
    """Foto formatfüllend auf b x h, der Kopf oder Fokus bleibt im Bild."""
    q = bild.im
    s = max(b / q.shape[1], h / q.shape[0])
    q = cv2.resize(q, (int(q.shape[1] * s + 1), int(q.shape[0] * s + 1)), interpolation=cv2.INTER_AREA)
    x = int(min(max(bild.fok[0] * q.shape[1] - b / 2, 0), q.shape[1] - b))
    y = int(min(max(bild.fok[1] * q.shape[0] - h * ziel, 0), q.shape[0] - h))
    return q[y:y + h, x:x + b]


class Buehne:
    """Liest die Sätze ein; die Looks darunter zeichnen sie nur noch."""
    TAUSCH = .5

    def __init__(self, spec, beats, total, audio=None):
        self.total, self.sfx, self.s, self.sz = total, [(0.0, "tief")], [], []
        self.kicker = next((s["kicker"] for s in spec["scenes"] if s.get("kicker")), "Nachrichten")
        quellen = [(sc, q, i) for i, sc in enumerate(spec["scenes"]) for q in ableiten(sc)]
        self.szenen, fotos, letztes = len(spec["scenes"]), {}, None
        for n, (b, w, (sc, q, szene)) in enumerate(zip(beats, g.wortzeiten(beats, audio), quellen)):
            if sc["type"] not in g.KANN or (sc["type"] == "media" and (sc.get("media") or {}).get("kind", "photo") != "photo"):
                raise ValueError(f"Szene '{sc['type']}' kann dieser Look nicht")
            bis = beats[n + 1]["start"] if n + 1 < len(beats) else total + 9
            m, fm = q.get("foto") or q.get("objekt"), q.get("film")
            bild = letztes
            if m:
                person = bool(m.get("person"))
                bild = fotos.get((m["file"], person)) or fotos.setdefault((m["file"], person), Bild(m, person))
            film = Film(fm, min(bis, total) - b["start"] + 2.2) if fm and (fm.get("nur") != "grund" or bild is None) else None
            if bild is None and film is None:
                raise ValueError(f"Satz {n + 1} hat weder Foto noch Film")
            hell = {nur_wort(x) for x in q["wichtig"]}
            if not hell & {nur_wort(x) for _, x in w}:
                hell = {nur_wort(max((x for _, x in w), key=len))}
            sch = q.get("schild") or {}
            nachweise = [(film or bild).nachweis]
            texte = (list(sc.get("lines") or []) if sc["type"] == "question" else [sc.get("source")]) + nachweise
            if n == 0:  # Der Anfang des ersten Satzes steht schon im ersten Bild.
                w = [(-1.0 if i < 9 else t, x) for i, (t, x) in enumerate(w)]
            self.s.append({"n": n, "von": b["start"], "bis": bis, "w": w, "szene": szene, "bild": bild, "film": film, "hell": hell,
                           "name": sch.get("text", ""), "sub": "" if "„" in (sch.get("sub") or "") else sch.get("sub") or "",
                           "zahl": str(q["zahl"]) if q.get("zahl") else "", "frage": sc["type"] == "question", "quellen": texte,
                           "aufruf": "+ Jetzt folgen" if any(nur_wort(x) in ("folg", "folgt") for _, x in w)
                           else "Schreib es in die Kommentare"})
            if n:
                self.sfx.append((b["start"], "plopp"))
            letztes = bild
        for s in self.s:
            self.bauen(s)

    def aktiv(self, t):
        return max(i for i, s in enumerate(self.s) if i == 0 or s["von"] - self.TAUSCH * .5 <= t)

    def dauer(self, s):
        return max(1.0, min(s["bis"], self.total) - s["von"])

    def woerter(self, a, s, t, hub=30):
        for b in s["block"]:
            if b["von"] - .06 <= t < b["bis"]:
                for wo in b["w"]:
                    e = ease((t - wo["von"] + .06) / .18)
                    if e > 0:
                        einfuegen(a, wo["im"], wo["x"], wo["y"] + (1 - e) * hub, e)

    def aufruf(self, a, s, t, im):
        if s["frage"]:
            ende = min(max(x["von"] for b in s["block"] for x in b["w"]) + .4, self.total - 1.5)
            p = klemm((t - ende) / .3)
            if p > 0:
                hoch = s["quelle"].shape[0] if s["quelle"] is not None else 0
                einfuegen(a, im, (W - im.shape[1]) / 2, 1600 - hoch - im.shape[0] / 2 + (1 - feder(p)) * 60, p)

    def fortschritt(self, a, t, leer, voll):
        n = self.szenen
        b = (W - 2 * RAND - 10 * (n - 1)) / n
        for i in range(n):
            teile = [x for x in self.s if x["szene"] == i]
            p = klemm((t - teile[0]["von"]) / max(.1, min(teile[-1]["bis"], self.total) - teile[0]["von"]))
            x = RAND + i * (b + 10)
            cv2.rectangle(a, (int(x), 262), (int(x + b), 268), leer, -1)
            if p > 0:
                cv2.rectangle(a, (int(x), 262), (int(x + b * p), 268), voll, -1)


def marke(text, grund, farbe):
    f = schrift(34, 850, 110)
    im = Image.new("RGBA", (int(f.getlength(text.upper())) + 40, 58), grund + (255,))
    ImageDraw.Draw(im).text((20, 30), text.upper(), font=f, fill=farbe + (255,), anchor="lm")
    return np.asarray(im)


# ----------------------------------------------------------------- plakat
class Plakat(Buehne):
    TAUSCH = .56
    GRUND, TINTE, FARBE, ZART = (243, 243, 236), (15, 17, 26), (255, 90, 54), (231, 226, 216)

    def bauen(self, s):
        voll = bool(s["zahl"]) or s["frage"]          # ganze Seite in Farbe
        s["grund"], s["voll"] = self.FARBE if voll else self.GRUND, voll
        s["quelle"] = zeilenbild(s["quellen"], self.TINTE if voll else (92, 94, 104))
        tief = min(UNTEN, 1650 - (s["quelle"].shape[0] if s["quelle"] is not None else 0) - (130 if s["frage"] else 0))
        if voll:
            s["b"], s["h"], s["rund"], s["mx"], s["my"] = 460, 460, 230, W / 2, 560
        elif s["n"] % 3 == 1:
            s["b"], s["h"], s["rund"], s["mx"], s["my"] = 780, 780, 390, W / 2, 700
        else:
            s["b"], s["h"], s["rund"], s["mx"], s["my"] = 960, 790, 46, W / 2, 705
        b, h = s["b"], s["h"]
        s["laufend"] = s["film"].bilder(b, h) if s["film"] else None
        s["foto"] = None if s["film"] else ausschnitt(s["bild"], int(b * 1.14), int(h * 1.14))
        s["maske"] = np.asarray(rund(b, h, s["rund"]))
        s["schildbild"] = namensschild(s["name"], s["sub"], self.TINTE, (255, 255, 255)) if s["name"] and not voll else None
        weiss = (255, 255, 255)
        y0 = 1160
        if s["zahl"]:
            k = 330
            while schrift(k, 900, 90).getlength(s["zahl"]) > W - 2 * RAND:
                k -= 8
            im = Image.new("RGBA", (int(schrift(k, 900, 90).getlength(s["zahl"])) + 20, int(k * 1.15)))
            ImageDraw.Draw(im).text((10, k * .95), s["zahl"], font=schrift(k, 900, 90), fill=weiss + (255,), anchor="ls")
            s["gross"] = np.asarray(im)
            s["zahl_von"] = next((t for t, x in s["w"] if any(c.isdigit() for c in x)), s["von"])
            y0 = 1210
        elif s["frage"]:
            y0 = 850
        s["block"] = satzbloecke(s["w"], s["hell"], y0, tief, 150, weiss if voll else self.TINTE,
                                 self.TINTE if voll else weiss, weiss if voll else self.FARBE)

    def seite(self, s, t):
        u = t - s["von"]
        p = klemm(u / self.dauer(s))
        a = np.full((H, W, 3), s["grund"], np.uint8)
        # Große Formen im Hintergrund wandern langsam mit, damit die Fläche lebt.
        zart = tuple(int(c * .93) for c in self.FARBE) if s["voll"] else self.ZART
        r = 1 if s["n"] % 2 else -1
        cv2.circle(a, (int(W / 2 + r * (330 - 170 * p)), int(420 + 90 * p)), 620, zart, -1, cv2.LINE_AA)
        cv2.circle(a, (int(W / 2 - r * (420 - 130 * p)), int(1690 - 120 * p)), 400, zart, -1, cv2.LINE_AA)
        q = feder((u + .30) / .5) if s["n"] else 1.0
        b, h = s["b"], s["h"]
        if s["laufend"] is not None:
            im = filmbild(s["laufend"], u)
        else:  # langsame Fahrt in das Foto
            k = 1.14 - .13 * p if s["n"] % 2 else 1.01 + .13 * p
            f = s["foto"]
            fh, fw = f.shape[:2]
            z = k * b / fw
            im = cv2.warpAffine(f, np.float32([[z, 0, b / 2 - z * fw / 2], [0, z, h / 2 - z * fh / 2]]), (b, h), flags=cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_REPLICATE)
        im = np.dstack([im, s["maske"]])
        kipp = (1 - q) * 14 * r + 1.1 * math.sin(t * .8 + s["n"])
        gr = max(.05, q)
        c, si = abs(math.cos(math.radians(kipp))) * gr, abs(math.sin(math.radians(kipp))) * gr
        nw, nh = int(b * c + h * si) + 4, int(b * si + h * c) + 4
        M = cv2.getRotationMatrix2D((b / 2, h / 2), -kipp, gr)
        M[0, 2] += nw / 2 - b / 2
        M[1, 2] += nh / 2 - h / 2
        einfuegen(a, cv2.warpAffine(im, M, (nw, nh), flags=cv2.INTER_LINEAR), s["mx"] - nw / 2, s["my"] - nh / 2)
        if s["schildbild"] is not None:
            e = ease((u + (9 if s["n"] == 0 else -.15)) / .3)
            einfuegen(a, s["schildbild"], RAND - 40 - (1 - e) * 300, 1000 - 60, e)
        if s["zahl"]:
            e = klemm((t - s["zahl_von"] + .05) / .32)
            if e > 0:
                k = .5 + .5 * feder(e)
                im = cv2.resize(s["gross"], None, fx=k, fy=k, interpolation=cv2.INTER_LINEAR)
                einfuegen(a, im, W / 2 - im.shape[1] / 2, 1000 - im.shape[0] / 2, klemm(e * 4))
        self.woerter(a, s, t)
        self.aufruf(a, s, t, namensschild(s["aufruf"], "", self.TINTE, (255, 255, 255)))
        if s["quelle"] is not None:
            einfuegen(a, s["quelle"], RAND, 1672 - s["quelle"].shape[0])
        return a

    def bild(self, t):
        i = self.aktiv(t)
        s = self.s[i]
        q = klemm((t - s["von"] + self.TAUSCH * .5) / self.TAUSCH) if i else 1.0
        if q >= 1:
            a = self.seite(s, t)
        else:  # Ein Kreis in Signalfarbe wächst, in ihm folgt die neue Seite.
            a, neu = self.seite(self.s[i - 1], t), self.seite(s, t)
            mitte = (int(s["mx"]), int(s["my"])) if i % 2 else (W - 120, 1500)
            weit = math.hypot(max(mitte[0], W - mitte[0]), max(mitte[1], H - mitte[1])) + 20
            r1, r2 = int(weit * weich(q / .72)), int(weit * weich((q - .28) / .72))
            zwischen = self.TINTE if s["voll"] or self.s[i - 1]["voll"] else self.FARBE
            if r1 > 0:
                cv2.circle(a, mitte, r1, zwischen, -1, cv2.LINE_AA)
            if r2 > 0:
                m = np.zeros((H, W), np.uint8)
                cv2.circle(m, mitte, r2, 255, -1)
                a[m > 0] = neu[m > 0]
        einfuegen(a, marke(self.kicker, self.TINTE, (255, 255, 255)), RAND, 186)
        self.fortschritt(a, t, (205, 200, 190), self.TINTE)
        return a


# ----------------------------------------------------------------- raum
class Raum(Buehne):
    TAUSCH = 1.0
    AKZENT, GELB = (76, 130, 255), (255, 214, 10)
    B, HO, F = 900, 820, 1150.0        # Leinwand in Pixeln, Brennweite

    def bauen(self, s):
        n, b, h = s["n"], self.B, self.HO
        s["laufend"] = s["film"].bilder(b, h) if s["film"] else None
        s["foto"] = None if s["film"] else ausschnitt(s["bild"], b, h).copy()
        s["schildbild"] = namensschild(s["name"], s["sub"], (10, 14, 28), (255, 255, 255)) if s["name"] else None
        # Leinwände stehen versetzt und leicht gedreht im Raum, jede ein Stück tiefer.
        s["ort"] = np.array([(-1 if n % 2 else 1) * 560.0, (-60.0, 90.0, 0.0)[n % 3], n * 1500.0])
        s["dreh"] = math.radians((-1 if n % 2 else 1) * -17)
        s["quelle"] = zeilenbild(s["quellen"], (184, 198, 232))
        tief = min(UNTEN, 1650 - (s["quelle"].shape[0] if s["quelle"] is not None else 0) - (130 if s["frage"] else 0))
        if s["zahl"]:
            k = 300
            while schrift(k, 900, 90).getlength(s["zahl"]) > 860:
                k -= 8
            im = Image.new("RGBA", (int(schrift(k, 900, 90).getlength(s["zahl"])) + 100, int(k * 1.4)))
            for unschaerfe, farbe in ((26, self.AKZENT), (0, (255, 255, 255))):
                ImageDraw.Draw(im).text((50, k * 1.1), s["zahl"], font=schrift(k, 900, 90), fill=farbe + (255,), anchor="ls")
                if unschaerfe:
                    im = im.filter(ImageFilter.GaussianBlur(unschaerfe))
            s["gross"] = np.asarray(im)
            s["zahl_von"] = next((t for t, x in s["w"] if any(c.isdigit() for c in x)), s["von"])
        s["block"] = satzbloecke(s["w"], s["hell"], 1215, tief, 128, (255, 255, 255), self.GELB, None, licht=True, mitte=True)

    def leinwand(self, s, t):
        """Bild mit leuchtendem Rahmen als RGBA."""
        im = filmbild(s["laufend"], max(0, t - s["von"])) if s["laufend"] is not None else s["foto"]
        r = 60
        o = np.zeros((self.HO + 2 * r, self.B + 2 * r, 4), np.uint8)
        o[..., :3] = self.AKZENT
        o[..., 3] = schein(self.B, self.HO, r)
        o[r:-r, r:-r, :3], o[r:-r, r:-r, 3] = im, 255
        cv2.rectangle(o, (r, r), (r + self.B - 1, r + self.HO - 1), self.AKZENT + (255,), 9)
        if s["schildbild"] is not None:
            teil = o[r:-r, r:-r]
            q = s["schildbild"]
            q = q[:, :self.B - 10]
            y = self.HO - q.shape[0] + 30
            z = teil[y:y + q.shape[0], 0:q.shape[1]]
            q = q[:z.shape[0]]
            al = q[..., 3:].astype(np.float32) / 255
            z[..., :3] = (z[..., :3] * (1 - al) + q[..., :3] * al).astype(np.uint8)
        return o

    def lage(self, i):
        """Kamera so vor Leinwand i, dass sie das obere Bild füllt."""
        s = self.s[i]
        d, w = 1300.0, s["dreh"] * .72
        return np.array([s["ort"][0] - math.sin(w) * d, s["ort"][1] + 8, s["ort"][2] - math.cos(w) * d]), w

    def kamera(self, t):
        i = self.aktiv(t)
        s = self.s[i]
        k, w = self.lage(i)
        q = weich((t - s["von"] + self.TAUSCH * .5) / self.TAUSCH) if i else 1.0
        vor = 150 * klemm((t - s["von"]) / self.dauer(s))    # langsam weiter heran
        k = k + np.array([math.sin(w), 0, math.cos(w)]) * vor
        if q < 1:
            k0, w0 = self.lage(i - 1)
            k0 = k0 + np.array([math.sin(w0), 0, math.cos(w0)]) * 150
            bogen = math.sin(math.pi * q)
            seite = -np.sign(self.s[i - 1]["ort"][0]) * 330 * bogen   # an der alten Leinwand vorbei
            k = k0 * (1 - q) + k * q + np.array([seite, -110 * bogen, 0])
            w = w0 * (1 - q) + w * q
        k = k + np.array([10 * math.sin(t * .7), 7 * math.sin(t * .9), 0])
        return k, w, i, q

    def punkte(self, p, k, w):
        """Weltpunkte (N x 3) in Bildpunkte und Tiefe."""
        d = np.asarray(p, np.float64) - k
        c, s = math.cos(w), math.sin(w)
        x, z = d[:, 0] * c - d[:, 2] * s, d[:, 0] * s + d[:, 2] * c
        zz = np.maximum(z, 1)
        return np.stack([W / 2 + self.F * x / zz, 725 + self.F * d[:, 1] / zz], 1), z

    def strecke(self, a, p, q, k, w, farbe):
        c, s = math.cos(w), math.sin(w)
        d = np.array([p, q], float) - k
        z = d[:, 0] * s + d[:, 2] * c
        if z.max() < 60:
            return
        p, q = np.array(p, float), np.array(q, float)
        if z.min() < 60:      # hinter der Kamera abschneiden
            r = p + (q - p) * (60 - z[0]) / (z[1] - z[0])
            p, q = (r, q) if z[0] < 60 else (p, r)
        xy, _ = self.punkte([p, q], k, w)
        xy = np.clip(xy, -9000, 9000).astype(int)
        cv2.line(a, tuple(map(int, xy[0])), tuple(map(int, xy[1])), farbe, 2, cv2.LINE_AA)

    def bild(self, t):
        k, w, i, q = self.kamera(t)
        a = raumgrund().copy()
        z0 = math.floor(k[2] / 300) * 300
        for j in range(16):   # Boden: Querlinien verblassen in der Tiefe
            hell = (1 - j / 16) ** 1.5
            self.strecke(a, (k[0] - 5000, 700, z0 + j * 300), (k[0] + 5000, 700, z0 + j * 300), k, w,
                         tuple(int(g0 + (f - g0) * hell * .6) for g0, f in zip((8, 14, 40), self.AKZENT)))
        x0 = math.floor(k[0] / 300) * 300
        for j in range(-12, 13):
            self.strecke(a, (x0 + j * 300, 700, k[2] - 200), (x0 + j * 300, 700, k[2] + 4500), k, w, (22, 40, 104))
        xy, z = self.punkte(sterne() + np.array([k[0], 0, math.floor(k[2] / 4000) * 4000]), k, w)
        for (x, y), tiefe in zip(xy[z > 80], z[z > 80]):
            if 0 <= x < W and 0 <= y < H:
                cv2.circle(a, (int(x), int(y)), 1 + int(1400 / (tiefe + 400)), (120, 160, 255), -1, cv2.LINE_AA)
        r = 60
        b, h = self.B / 2 + r, self.HO / 2 + r
        for j in range(min(len(self.s) - 1, i + 2), max(-1, i - 2), -1):     # hinten zuerst
            s = self.s[j]
            c, si = math.cos(s["dreh"]), math.sin(s["dreh"])
            ecken = [s["ort"] + np.array([x * c, y, -x * si]) for x, y in ((-b, -h), (b, -h), (b, h), (-b, h))]
            xy, z = self.punkte(ecken, k, w)
            if z.min() < 140:
                continue
            if xy[:, 0].max() < 0 or xy[:, 0].min() > W:
                continue
            im = self.leinwand(s, t)
            M = cv2.getPerspectiveTransform(np.float32([[0, 0], [im.shape[1], 0], [im.shape[1], im.shape[0]], [0, im.shape[0]]]), np.float32(xy))
            o = cv2.warpPerspective(im, M, (W, H), flags=cv2.INTER_LINEAR)
            nah = klemm((z.min() - 140) / 260)                       # beim Vorbeiflug ausblenden
            fern = 1 if j <= i else .55 - .2 * (j - i - 1)
            al = o[..., 3:].astype(np.float32) * (nah / 255)
            a = (a * (1 - al) + o[..., :3] * al * (fern if j != i else fern + (1 - fern) * q)).astype(np.uint8)
        a = cv2.multiply(a, dunkel_unten(), scale=1 / 255)
        s = self.s[i]
        if s["zahl"]:
            e = klemm((t - s["zahl_von"] + .05) / .35)
            if e > 0:
                gr = .5 + .5 * feder(e)
                im = cv2.resize(s["gross"], None, fx=gr, fy=gr, interpolation=cv2.INTER_LINEAR)
                einfuegen(a, im, W / 2 - im.shape[1] / 2, 1000 - im.shape[0] / 2, klemm(e * 4))
        if q >= .5 or i == 0:
            self.woerter(a, s, t)
            self.aufruf(a, s, t, namensschild(s["aufruf"], "", self.AKZENT, (255, 255, 255)))
            if s["quelle"] is not None:
                einfuegen(a, s["quelle"], RAND, 1672 - s["quelle"].shape[0])
        else:                 # Text des letzten Satzes bleibt, bis die Kamera auf halbem Weg ist
            v = self.s[i - 1]
            self.woerter(a, v, t)
            if v["quelle"] is not None:
                einfuegen(a, v["quelle"], RAND, 1672 - v["quelle"].shape[0])
        einfuegen(a, marke(self.kicker, self.AKZENT, (255, 255, 255)), RAND, 186)
        self.fortschritt(a, t, (40, 54, 100), (255, 255, 255))
        return a


@functools.lru_cache(None)
def schein(b, h, r):
    m = np.zeros((h + 2 * r, b + 2 * r), np.uint8)
    m[r:-r, r:-r] = 255
    return (cv2.GaussianBlur(m, (0, 0), r / 3).astype(np.float32) * .9).astype(np.uint8)


@functools.lru_cache(None)
def raumgrund():
    y = np.arange(H, dtype=np.float32)
    f = np.stack([np.interp(y, [0, 690, 760, H], c) for c in ((4, 14, 18, 4), (6, 24, 32, 7), (18, 74, 96, 22))], 1)
    return np.repeat(f[:, None], W, 1).astype(np.uint8)


@functools.lru_cache(None)
def sterne():
    z = np.random.default_rng(7)
    return np.stack([z.uniform(-2600, 2600, 90), z.uniform(-1500, 500, 90), z.uniform(200, 5200, 90)], 1)


@functools.lru_cache(None)
def dunkel_unten():
    v = np.interp(np.arange(H), [0, 160, 330, 1130, 1260, H], [150, 170, 255, 255, 120, 80]).astype(np.uint8)
    return np.repeat(np.repeat(v[:, None, None], W, 1), 3, 2)


LOOKS = {"plakat": Plakat, "raum": Raum}
