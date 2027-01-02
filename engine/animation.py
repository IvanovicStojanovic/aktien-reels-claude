"""Animationen für den Stil "geo": Was gesagt wird, passiert sichtbar auf dem Globus (Ivan, 02.01.2027).

Feld je Satz (beat): "animation": [{"art": ..., ...}], höchstens zwei je Satz. Orte sind Länderkürzel ("CN", "EU") oder [lon, lat].
  route    {"art": "route", "von": "CN", "nach": "DE", "fahrzeug": "schiff", "ueber": "asien-europa", "anzahl": 3}
           Fahrzeuge fahren oder fliegen von A nach B: schiff, tanker, kriegsschiff, lkw, panzer (am Boden),
           flugzeug, transporter (Militär), jet, hubschrauber (in der Luft), waffen (Kisten), container, geld (im Bogen).
           Schiffe brauchen "ueber": einen fertigen Seeweg ("asien-europa", Liste in animation_regeln.py) oder Wegpunkte auf dem Meer. "stopp": true hält sie vor dem Ziel auf.
  mauer    {"art": "mauer", "land": "US"}            leuchtende Mauer wächst aus der Grenze: Zölle, Einreisestopp, Sanktionen
  sperre   {"art": "sperre", "ort": [56.3, 26.5], "text": "Hormus"}   rotes Sperrschild fällt auf den Ort
  gipfel   {"art": "gipfel", "ort": [6.1, 46.2], "laender": ["US", "RU"], "text": "Genf"}   Flaggen fliegen zum Treffpunkt
  saeulen  {"art": "saeulen", "werte": [{"land": "CN", "wert": "98 %", "hoehe": 98}]}   Zahlen wachsen als Säulen aus den Ländern
  welle    {"art": "welle", "von": "IR", "nach": ["DE", "FR"]}        Folgen breiten sich aus und erreichen die Länder
  grenze   {"art": "grenze", "land": "UA"}           Licht läuft um die Grenze; kommt von selbst, wenn ein Satz nichts anderes zeigt
Raketen und Drohnen mit Einschlag: Feld "einschlaege" (engine/weltlage.py). Anleitung: anleitungen/stil-geopolitik.md.
"""
import functools
import math

import cv2
import numpy as np
from PIL import Image, ImageDraw

import globus as g
from animation_regeln import MILITAER, SEEWEGE, pruefen  # noqa: F401
from globus import H, W, WEISS, ease, einfuegen, feder, klemm, lage, lonlat, schrift, v3, zwischen
from regie import setze, wort

ROT, LICHT, KUEHL = (255, 70, 58), (255, 214, 130), (120, 205, 255)
LUFT = {"flugzeug": .10, "transporter": .10, "jet": .07, "hubschrauber": .03, "waffen": .12, "container": .12, "geld": .14}
SAEULE = .30   # Höhe der höchsten Säule in Erdradien, aus der Nähe weniger


def ort(x):
    """Länderkürzel oder [lon, lat] -> (lon, lat)."""
    return lage(x)[:2] if isinstance(x, str) else (float(x[0]), float(x[1]))


def orte(x):
    """Alle Punkte, die im Bild sein müssen."""
    art = x["art"]
    if art == "route":
        if isinstance(x.get("ueber"), str):   # fertiger Seeweg von Hafen zu Hafen, in Fahrtrichtung
            weg, A, B = SEEWEGE[x["ueber"]], v3(*ort(x["von"])), v3(*ort(x["nach"]))
            return [tuple(p) for p in (weg if float(v3(*weg[0]) @ A + v3(*weg[-1]) @ B) >= float(v3(*weg[-1]) @ A + v3(*weg[0]) @ B) else weg[::-1])]
        return [ort(x["von"])] + [ort(p) for p in x.get("ueber") or []] + [ort(x["nach"])]
    if art == "sperre":
        return [ort(x["ort"])]
    if art == "gipfel":
        return [ort(x["ort"])] + [lage(c)[:2] for c in x["laender"]]
    if art == "saeulen":
        return [ort(w.get("ort") or w["land"]) for w in x["werte"]]
    if art == "welle":
        return [ort(x["von"])] + [lage(c)[:2] for c in x["nach"]]
    lon, lat, gr = lage(x["land"])
    f = gr * .42 / max(.3, math.cos(math.radians(lat)))
    return [(lon - f, lat), (lon + f, lat), (lon, max(-85, lat - gr * .42)), (lon, min(85, lat + gr * .42))]


def laender(x):
    """Länder, die während der Animation in Flaggenfarben leuchten."""
    roh = [x.get("land"), x.get("von"), x.get("nach"), *(x.get("laender") or []), *(w.get("land") for w in x.get("werte") or [])]
    return [c for r in roh for c in (r if isinstance(r, list) else [r]) if isinstance(c, str) and (c == "EU" or c in g.laender())]


def einstellung(liste, oben, unten):
    """Kamera (lon, lat, Abstand, Neigung, Bildhöhe), die alle Animationen zwischen den Bildhöhen oben und unten zeigt."""
    punkte = [p for x in liste for p in orte(x)]
    saeule = [(p, float(w["hoehe"]) / max(1e-6, *(float(q["hoehe"]) for q in x["werte"])))
              for x in liste if x["art"] == "saeulen" for p, w in zip(orte(x), x["werte"])]
    schraeg = 50 if saeule else 34 if any(x["art"] == "mauer" for x in liste) else 12   # schräg, damit Säulen und Mauern aufrecht stehen
    m = sum(v3(*p) for p in punkte)
    if np.linalg.norm(m) < 1e-3:
        m = v3(*punkte[0])
    lon, lat = lonlat(m / np.linalg.norm(m))
    cy, d = (oben + unten) / 2, .16
    while d < 3:
        neig = schraeg * (1 - .2 * min(3, d))
        K = g.Kamera(lon, lat, d, neig, cy)
        q = [K.punkt(*p) for p in punkte] + [K.punkt(*p, SAEULE * min(1, d) * h) for p, h in saeule]
        if all(s and 170 < x < W - 170 and oben < y < unten for x, y, s in q):
            break
        d *= 1.08
    return lon, lat, min(d * 1.04, 3.0), neig, cy


# ----------------------------------------------------------------- Zeichenhilfen
class Licht:
    """Sammelt Leuchtendes einer Farbe in halber Auflösung und trägt es in einem Schritt auf."""

    def __init__(self):
        self.lagen = {}

    def lage(self, farbe):
        return self.lagen.setdefault(farbe, np.zeros((H // 2, W // 2), np.uint8))

    def linie(self, farbe, P, sicht, hell=255, dick=3):
        lay, hell = self.lage(farbe), int(255 * klemm(hell / 255))
        if hell < 4 or len(P) < 2:
            return
        Q = (np.clip(P, -6000, 8000) * 4).astype(np.int32)
        for teil in np.split(np.arange(len(P)), np.flatnonzero(~sicht)):
            teil = teil[sicht[teil]]
            if len(teil) > 1:
                cv2.polylines(lay, [Q[teil]], False, hell, dick, cv2.LINE_AA, 3)

    def punkt(self, farbe, p, r, hell=255):
        cv2.circle(self.lage(farbe), (int(p[0] * 4), int(p[1] * 4)), int(max(1, r) * 4), int(255 * klemm(hell / 255)), -1, cv2.LINE_AA, 3)

    def auftragen(self, a):
        for farbe, lay in self.lagen.items():
            klein = cv2.GaussianBlur(cv2.resize(lay, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA), (0, 0), 3)
            m = cv2.addWeighted(cv2.resize(lay, (W, H)), 1, cv2.resize(klein, (W, H)), 1.5, 0)
            a = cv2.add(a, cv2.multiply(cv2.cvtColor(m, cv2.COLOR_GRAY2RGB), tuple(c / 255 for c in farbe) + (0,), dtype=cv2.CV_8U))
        return a


def sehen(K, X):
    """Punkte im Raum (n, 3) -> Bildpunkte und ob sie vor der Erde liegen."""
    d = X - K.P
    z = d @ K.z
    s = np.clip(-(d @ K.P) / np.maximum((d * d).sum(1), 1e-9), 0, 1)
    frei = np.linalg.norm(K.P + d * s[:, None], axis=1) > .9985
    zs = np.maximum(z, 1e-3)
    return np.stack([W / 2 + K.f * (d @ K.x) / zs, K.cy - K.f * (d @ K.y) / zs], 1), frei & (z > .005)


def kreis(mitte, winkel, n=97):
    M = v3(*mitte)
    q = np.cross(M, [0, 0, 1.0])
    q /= np.linalg.norm(q) + 1e-9
    r, w = np.cross(M, q), np.linspace(0, 2 * math.pi, n)
    return math.cos(winkel) * M + math.sin(winkel) * (np.cos(w)[:, None] * q + np.sin(w)[:, None] * r)


@functools.lru_cache(None)
def umriss(land):
    """Außengrenze eines Landes (bei "EU" ohne Binnengrenzen) als Punktfolgen auf der Erdoberfläche."""
    P = [np.asarray(r, np.float64) for r in g.ringe(land)]
    lo, hi = min(p[:, 0].min() for p in P) - 1, max(p[:, 0].max() for p in P) + 1
    la, lb = min(p[:, 1].min() for p in P) - 1, max(p[:, 1].max() for p in P) + 1
    k = min(60, 1800 / max(hi - lo, lb - la))
    m = np.zeros((int((lb - la) * k) + 1, int((hi - lo) * k) + 1), np.uint8)
    for p in P:
        cv2.fillPoly(m, [np.stack([(p[:, 0] - lo) * k, (lb - p[:, 1]) * k], 1).astype(np.int32)], 255)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    c = sorted(cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=cv2.contourArea, reverse=True)
    aus = []
    for q in c[:12]:
        if cv2.contourArea(q) < .02 * cv2.contourArea(c[0]):
            break
        q = q[:, 0].astype(np.float64)
        q = np.stack([np.convolve(np.r_[q[-3:, i], q[:, i], q[:3, i]], np.ones(7) / 7, "valid") for i in (0, 1)], 1)
        q = q[::max(1, len(q) // 420)]
        q = np.vstack([q, q[:1]])
        a, b = np.radians(q[:, 0] / k + lo), np.radians(lb - q[:, 1] / k)
        aus.append(np.stack([np.cos(b) * np.cos(a), np.cos(b) * np.sin(a), np.sin(b)], 1))
    return aus


def name(a, text, p, k, seite="rechts", z=48):
    f = schrift(z, 850, 100)
    b = f.getlength(text)
    x = p[0] - b / 2 if seite == "mitte" else p[0] - b - 40 if seite == "links" else p[0] + 40
    setze(a, wort(text, z, WEISS, None, 4, 850, 100), min(max(x, 30), W - 30 - b), p[1], z, 1, k)


# ----------------------------------------------------------------- Sinnbilder (von oben, Bug nach rechts)
def _sinnbild(art):
    im = Image.new("RGBA", (480, 480))
    d = ImageDraw.Draw(im)
    hell, mitte, dunkel, rot, oliv, sand = (240, 243, 250), (168, 178, 196), (40, 46, 60), (206, 60, 48), (118, 128, 84), (196, 160, 96)

    def form(p, farbe, rand=7):
        d.polygon(p, fill=farbe + (255,), outline=dunkel + (255,), width=rand)

    def kasten(x0, y0, x1, y1, farbe, rand=6):
        d.rectangle((x0, y0, x1, y1), fill=farbe + (255,), outline=dunkel + (255,), width=rand)
    if art in ("schiff", "tanker", "kriegsschiff"):
        rumpf = {"schiff": (52, 84, 140), "tanker": (164, 52, 44), "kriegsschiff": (128, 138, 152)}[art]
        b = 46 if art == "kriegsschiff" else 62
        form([(45, 240 - b), (330, 240 - b), (445, 240), (330, 240 + b), (45, 240 + b)], rumpf, 9)
        if art == "schiff":
            farben = [(232, 116, 52), (240, 243, 250), (62, 160, 120), (240, 196, 70), (206, 60, 48)]
            for i in range(5):
                for j in range(3):
                    kasten(112 + i * 44, 190 + j * 34, 153 + i * 44, 221 + j * 34, farben[(i * 2 + j) % 5], 4)
            kasten(58, 192, 102, 288, hell)
        elif art == "tanker":
            kasten(58, 190, 112, 290, hell)
            d.line((125, 240, 350, 240), fill=hell + (255,), width=12)
            for i in range(4):
                d.ellipse((140 + i * 52, 196, 172 + i * 52, 228), fill=(214, 112, 100, 255))
                d.ellipse((140 + i * 52, 252, 172 + i * 52, 284), fill=(214, 112, 100, 255))
        else:
            kasten(70, 208, 130, 272, mitte)
            kasten(165, 212, 250, 268, hell)
            d.ellipse((275, 217, 321, 263), fill=mitte + (255,), outline=dunkel + (255,), width=6)
            d.line((310, 240, 385, 240), fill=dunkel + (255,), width=10)
    elif art == "lkw":
        kasten(60, 178, 318, 302, hell, 9)
        d.line((60, 240, 318, 240), fill=mitte + (255,), width=5)
        kasten(330, 184, 415, 296, rot, 9)
        kasten(378, 198, 400, 282, (150, 200, 235), 4)
    elif art == "panzer":
        for y in (150, 286):
            kasten(80, y, 370, y + 44, (70, 76, 56), 8)
        kasten(95, 184, 360, 296, oliv, 8)
        d.ellipse((150, 185, 265, 295), fill=(138, 148, 100, 255), outline=dunkel + (255,), width=8)
        d.line((255, 240, 450, 240), fill=dunkel + (255,), width=22)
        d.line((255, 240, 445, 240), fill=(138, 148, 100, 255), width=10)
    elif art in ("flugzeug", "transporter"):
        f = hell if art == "flugzeug" else (132, 142, 124)
        form([(285, 225), (175, 45), (125, 45), (190, 225)], f)
        form([(285, 255), (175, 435), (125, 435), (190, 255)], f)
        form([(110, 228), (60, 150), (30, 150), (55, 232)], f)
        form([(110, 252), (60, 330), (30, 330), (55, 248)], f)
        d.rounded_rectangle((35, 208, 445, 272), 32, fill=f + (255,), outline=dunkel + (255,), width=7)
        for x, y in ((205, 130), (205, 350), (165, 75), (165, 405)) if art == "transporter" else ((210, 130), (210, 350)):
            d.rounded_rectangle((x, y - 15, x + 58, y + 15), 10, fill=mitte + (255,), outline=dunkel + (255,), width=5)
        d.ellipse((400, 222, 432, 258), fill=(90, 150, 200, 255))
    elif art == "jet":
        form([(450, 240), (330, 212), (210, 205), (95, 100), (70, 100), (110, 210), (50, 180), (40, 240),
              (50, 300), (110, 270), (70, 380), (95, 380), (210, 275), (330, 268)], (150, 160, 176), 9)
        d.ellipse((300, 226, 365, 254), fill=(60, 100, 140, 255))
    elif art == "hubschrauber":
        d.line((40, 240, 190, 240), fill=dunkel + (255,), width=26)
        d.line((45, 240, 190, 240), fill=oliv + (255,), width=14)
        d.line((55, 195, 55, 285), fill=dunkel + (255,), width=12)
        d.ellipse((160, 180, 380, 300), fill=oliv + (255,), outline=dunkel + (255,), width=8)
        d.ellipse((310, 205, 370, 275), fill=(120, 170, 200, 255))
        for w in (.4, .4 + math.pi / 2):
            dx, dy = 190 * math.cos(w), 190 * math.sin(w)
            d.line((265 - dx, 240 - dy, 265 + dx, 240 + dy), fill=(225, 230, 240, 235), width=12)
    elif art == "waffen":   # Kiste mit Raketen
        kasten(90, 130, 390, 350, sand, 10)
        for y in (180, 240, 300):
            d.rounded_rectangle((125, y - 17, 310, y + 17), 8, fill=hell + (255,), outline=dunkel + (255,), width=5)
            d.polygon([(310, y - 17), (358, y), (310, y + 17)], fill=rot + (255,), outline=dunkel + (255,), width=5)
    elif art == "container":
        kasten(70, 160, 410, 320, (232, 116, 52), 10)
        for x in range(110, 400, 42):
            d.line((x, 172, x, 308), fill=(178, 80, 32, 255), width=9)
    else:   # geld
        d.ellipse((110, 110, 370, 370), fill=(240, 190, 60, 255), outline=(140, 96, 20, 255), width=12)
        d.ellipse((145, 145, 335, 335), outline=(176, 128, 30, 255), width=9)
        d.text((240, 240), "€", font=schrift(170, 900, 100), fill=(120, 80, 14, 255), anchor="mm")
    return im


@functools.lru_cache(512)
def sinnbild(art, grad, px):
    im = _bild(art)
    im = im.rotate(-grad, Image.BICUBIC) if grad else im
    return np.asarray(im.resize((px, px), Image.LANCZOS))


_bild = functools.lru_cache(None)(_sinnbild)


@functools.lru_cache(None)
def sperrschild(px):
    im = Image.new("RGBA", (400, 400))
    d = ImageDraw.Draw(im)
    d.ellipse((8, 8, 392, 392), fill=(255, 255, 255, 255))
    d.ellipse((24, 24, 376, 376), fill=(214, 34, 34, 255))
    d.rounded_rectangle((82, 166, 318, 234), 12, fill=(255, 255, 255, 255))
    return np.asarray(im.resize((px, px), Image.LANCZOS))


@functools.lru_cache(None)
def flaggenknopf(land, px=104):
    fl = g.flaggenbild(land)
    im = Image.new("RGBA", (px * 2, px * 2))
    ImageDraw.Draw(im).ellipse((0, 0, px * 2 - 1, px * 2 - 1), fill=(255, 255, 255, 255))
    if fl is not None:
        q = Image.fromarray(fl)
        s = (px * 2 - 16) / q.height
        q = q.resize((max(px * 2 - 16, int(q.width * s)), px * 2 - 16), Image.LANCZOS)
        x = (q.width - px * 2 + 16) // 2
        m = Image.new("L", (px * 2 - 16,) * 2)
        ImageDraw.Draw(m).ellipse((0, 0, px * 2 - 17, px * 2 - 17), fill=255)
        im.paste(q.crop((x, 0, x + px * 2 - 16, px * 2 - 16)), (8, 8), m)
    return np.asarray(im.resize((px, px), Image.LANCZOS))


# ----------------------------------------------------------------- Animationen: (a, L, K, x, u, al, t) -> danach
def route(a, L, K, x, u, al, t):
    art = x.get("fahrzeug", "schiff")
    P = [v3(*p) for p in orte(x)]
    w = [math.acos(max(-1.0, min(1.0, float(p @ q)))) for p, q in zip(P, P[1:])]
    ganz = sum(w) or 1e-6
    hoch = min(LUFT.get(art, 0), ganz * .22)

    def stelle(s):
        r = klemm(s) * ganz
        for i, wi in enumerate(w):
            if r <= wi or i == len(w) - 1:
                return zwischen(P[i], P[i + 1], klemm(r / max(wi, 1e-9))) * (1.0005 + hoch * math.sin(math.pi * klemm(s)))
            r -= wi
    n = 90
    X = np.array([stelle(i / n) for i in range(n + 1)])
    Q, sicht = sehen(K, X)
    s = ease(u / .7)
    k = max(2, int(n * s))
    farbe = ROT if x.get("stopp") else (255, 170, 90) if art in MILITAER else KUEHL
    for i in range(0, k, 3):   # gestrichelte Spur
        L.linie(farbe, Q[i:i + 3], sicht[i:i + 3], 170 * al, 3)
    for i, hell in ((0, 1), (n, ease((u - .6) / .2))):
        if sicht[i] and hell > 0:
            L.punkt(farbe, Q[i], 9 + 2 * math.sin(t * 5), 255 * al * hell)
    # Fahrzeuge sind gleichmäßig über die Strecke verteilt; im Lauf des Satzes legt jedes einen guten Teil davon zurück
    stueck = int(x.get("anzahl") or 3)
    dauer = max(2.2, min(6, (x.get("_dauer") or 4) * (1.1 if art == "jet" else 1.6)))
    px = int(max(150, min(200, 215 - 40 * K.d)))
    laenge = max(1.0, float(np.linalg.norm(np.diff(Q, axis=0), axis=1).sum()))
    stueck = max(1, min(stueck, int(laenge / (px * 1.05))))   # nicht mehr, als nebeneinander passen
    abstand = min(.3, px * .8 / laenge)

    def setzen(a):
        for i in range(stueck):
            p = .03 + i / stueck + u / dauer
            if p > 1:
                p -= 1
            elif p > s:   # erst sichtbar, wenn die Spur dort angekommen ist
                continue
            fertig = .86 - i * abstand * .9 if x.get("stopp") else 1
            if x.get("stopp"):
                p = fertig * ease(u / (.6 * dauer) + .12) if fertig > 0 else -1
            if p <= 0 or p > 1:
                continue
            B, da = sehen(K, np.array([stelle(p), stelle(p + .012), stelle(p - .012)]))
            if not da[0]:
                continue
            v = B[1] - B[2]
            ding = "transporter" if art == "waffen" and i % 2 == 0 else art   # Transportflugzeug und Kiste im Wechsel
            grad = 0 if ding in ("geld", "container", "waffen") else round(math.degrees(math.atan2(v[1], v[0])) / 4) * 4
            sb = sinnbild(ding, grad, px)
            rand = al * klemm(p / .05) * (1 if x.get("stopp") else klemm((1 - p) / .05))
            if hoch:   # Schatten am Boden
                so, s0 = sehen(K, np.array([stelle(p) / np.linalg.norm(stelle(p)) * 1.0005]))
                if s0[0]:
                    dunkel = np.dstack([np.zeros_like(sb[:, :, :3]), sb[:, :, 3]])
                    einfuegen(a, dunkel, so[0][0] - px / 2, so[0][1] - px / 2, .32 * rand)
            einfuegen(a, sb, B[0][0] - px / 2, B[0][1] - px / 2, rand)
        if x.get("stopp") and u > .9:
            B, da = sehen(K, np.array([stelle(.94)]))
            if da[0]:
                schild_fallen(a, B[0], u - .9, al, 120)
        if x.get("text") and u > .5:
            i = n if x.get("text_an", "nach") == "nach" else 0
            if sicht[i]:
                name(a, x["text"], (Q[i][0], Q[i][1] + 16), al * ease((u - .5) / .25), x.get("seite", "rechts"))
        return a
    return setzen


def schild_fallen(a, p, u, al, px):
    k = klemm(u / .22)
    gr = int(px * (1.9 - .9 * k ** 2)) // 4 * 4
    einfuegen(a, sperrschild(gr), p[0] - gr / 2, p[1] - gr / 2, al * k)


def mauer(a, L, K, x, u, al, t):
    """Leuchtende Mauer entlang der Grenze."""
    hoch = .075 * min(1.3, max(.12, K.d)) * feder(u / .8)
    for R in umriss(x["land"])[:5]:
        unten, s0 = sehen(K, R * 1.0005)
        stufen = [sehen(K, R * (1 + hoch * q)) for q in (.34, .67, 1)]
        lay = L.lage(ROT)
        vor, sv = unten, s0
        for (Q, s), hell in zip(stufen, (92, 62, 40)):
            ok = s[:-1] & s[1:] & sv[:-1] & sv[1:]
            F = np.stack([vor[:-1], vor[1:], Q[1:], Q[:-1]], 1)[ok]
            tmp = np.zeros_like(lay)
            for f in (np.clip(F, -4000, 6000) * 4).astype(np.int32):
                cv2.fillConvexPoly(tmp, f, int(hell * al), cv2.LINE_8, 3)
            cv2.add(lay, tmp, lay)
            vor, sv = Q, s
        Q, s = stufen[-1]
        L.linie(ROT, Q, s, 255 * al, 2)
        L.linie(ROT, unten, s0, 200 * al, 2)
        n = len(R)
        for i in range(0, n - 1, max(4, n // 46)):   # Pfosten
            L.linie(ROT, np.stack([unten[i], Q[i]]), np.array([s0[i], s[i]]), (110 + 70 * math.sin(t * 6 - i * .3)) * al, 1)
    return None


def grenze(a, L, K, x, u, al, t):
    """Heller Umriss, um den zwei Lichter laufen."""
    for j, R in enumerate(umriss(x["land"])[:4]):
        Q, s = sehen(K, R * 1.0005)
        n = len(R)
        k = max(2, int(n * ease(u / .9)))
        L.linie(LICHT, Q[:k], s[:k], (70 + 25 * math.sin(t * 3)) * al, 2)
        if j == 0:
            for st in (0, .5):
                i = int(((u * .28 + st) % 1) * (n - 1))
                for z in range(6):
                    idx = np.arange(i - z * n // 60 - n // 60, i - z * n // 60 + 1) % n
                    L.linie(LICHT, Q[idx], s[idx] & (np.r_[True, np.diff(idx) > 0]), (230 - 36 * z) * al, 5 - z // 2)
    return None


def sperre(a, L, K, x, u, al, t):
    p = ort(x["ort"])
    Q, s = sehen(K, np.array([v3(*p, 1.0005)]))
    if not s[0]:
        return None
    for i in range(2):
        f = ((u - .2) * .6 + i / 2) % 1
        if u > .2 + i * .8:
            R, da = sehen(K, kreis(p, .09 * K.d * f))
            L.linie(ROT, R, da, 230 * (1 - f) * al, 3)

    def setzen(a):
        schild_fallen(a, Q[0], u, al, 170)
        if x.get("text") and u > .2:
            name(a, x["text"], (Q[0][0], Q[0][1] + 148), al * ease((u - .2) / .25), "mitte")
        return a
    return setzen


def gipfel(a, L, K, x, u, al, t):
    """Flaggen fliegen aus ihren Ländern zum Treffpunkt und stellen sich dort im Kreis auf."""
    Z, n = ort(x["ort"]), len(x["laender"])
    B = v3(*Z)
    ziel, da = sehen(K, np.array([B * 1.0005]))
    if da[0]:
        L.punkt(LICHT, ziel[0], 12 + 2 * math.sin(t * 5), 255 * al)
        f = (u * .5) % 1
        R, sr = sehen(K, kreis(Z, .12 * K.d * f))
        L.linie(LICHT, R, sr, 190 * (1 - f) * al, 3)
    knoepfe = []
    for i, land in enumerate(x["laender"]):
        v, A = u - .2 - i * .22, v3(*lage(land)[:2])
        if v <= 0:
            continue
        weite = math.acos(max(-1.0, min(1.0, float(A @ B))))
        X = np.array([zwischen(A, B, j / 40) * (1.001 + min(.16, weite * .2) * math.sin(math.pi * j / 40)) for j in range(41)])
        Q, s = sehen(K, X)
        p = g.weich(v / 1.5)
        k = max(2, int(41 * p))
        L.linie(LICHT, Q[:k], s[:k], 150 * al, 3)
        w = -math.pi / 2 + 2 * math.pi * i / n + (math.pi / n if n == 2 else 0)
        r = 84 + 9 * n
        ende = ziel[0] + [math.cos(w) * r, math.sin(w) * r * .9]
        j = min(40, int(40 * p))
        jetzt = Q[j] if p < .8 else Q[j] * (1 - (p - .8) * 5) + ende * (p - .8) * 5
        if s[j] or p > .8:
            knoepfe.append((land, jetzt, klemm(v / .15)))

    def setzen(a):
        for land, q, k in knoepfe:
            einfuegen(a, flaggenknopf(land), q[0] - 52, q[1] - 52, k * al)
        if x.get("text") and da[0] and u > .4:
            name(a, x["text"], (ziel[0][0], ziel[0][1] + 84 + 9 * n + 105), al * ease((u - .4) / .3), "mitte", 54)
        return a
    return setzen


def saeulen(a, L, K, x, u, al, t):
    """Säulen wachsen aus den Ländern, oben steht der Wert."""
    groesste = max(float(w["hoehe"]) for w in x["werte"]) or 1
    teile = []
    for i, w in enumerate(x["werte"]):
        v = u - .15 - i * .35
        if v <= 0:
            continue
        p = ort(w.get("ort") or w["land"])
        h = max(.012, SAEULE * min(1, K.d) * float(w["hoehe"]) / groesste) * feder(v / .7)
        r = .026 * min(1.6, K.d)
        E = kreis(p, r, 25)[:-1]
        unten, s0 = sehen(K, E * 1.0003)
        oben, s1 = sehen(K, E * (1 + h))
        if s0.any() and s1.all():
            teile.append((float(np.linalg.norm(v3(*p) - K.P)), w, unten, oben, v))

    def setzen(a):
        for _, w, unten, oben, v in sorted(teile, key=lambda q: -q[0]):
            lay = a.copy()
            huelle = cv2.convexHull(np.float32(np.vstack([unten, oben]))).reshape(-1, 2)
            x0, x1 = huelle[:, 0].min(), huelle[:, 0].max()
            cv2.fillConvexPoly(lay, (huelle * 8).astype(np.int32), (232, 128, 40), cv2.LINE_AA, 3)
            maske = np.zeros((H, W), np.uint8)
            cv2.fillConvexPoly(maske, (huelle * 8).astype(np.int32), 255, cv2.LINE_AA, 3)
            xs0, xs1 = max(0, int(x0)), min(W, int(x1) + 1)
            if xs1 > xs0:   # Rundung: links hell, rechts dunkel
                q = np.interp(np.arange(xs0, xs1), [x0, x0 + (x1 - x0) * .3, x1], [.85, 1.25, .55])[None, :, None]
                m = maske[:, xs0:xs1, None] > 0
                lay[:, xs0:xs1] = np.where(m, np.clip(lay[:, xs0:xs1] * q, 0, 255), lay[:, xs0:xs1]).astype(np.uint8)
            cv2.fillConvexPoly(lay, (np.float32(oben) * 8).astype(np.int32), (255, 206, 110), cv2.LINE_AA, 3)
            a = cv2.addWeighted(lay, al, a, 1 - al, 0) if al < 1 else lay
            z = 84
            m = oben.mean(0)
            name(a, str(w["wert"]), (m[0], min(oben[:, 1].min() - 22, 1500)), al * ease((v - .2) / .25), "mitte", z)
        return a
    return setzen


def welle(a, L, K, x, u, al, t):
    """Ringe breiten sich vom Ursprung aus; erreichen sie ein Land, blinkt es auf."""
    A = v3(*ort(x["von"]))
    weiten = {c: math.acos(max(-1.0, min(1.0, float(A @ v3(*lage(c)[:2]))))) for c in x["nach"]}
    ganz, dauer = max(weiten.values()) * 1.12, 2.3
    for i in range(4):
        p = (u - .1 - i * .5) / dauer
        if 0 < p < 1:
            R, s = sehen(K, kreis(ort(x["von"]), ganz * p) * 1.0005)
            L.linie((255, 120, 80), R, s, 240 * (1 - p) ** .7 * al, 4 if i % 2 == 0 else 2)
    Q, s = sehen(K, np.array([A * 1.0005]))
    if s[0]:
        L.punkt((255, 120, 80), Q[0], 11 + 2 * math.sin(t * 6), 255 * al)
    for c, w in weiten.items():
        v = u - .1 - dauer * w / ganz
        if v > 0:
            for R in umriss(c)[:4]:
                P, sp = sehen(K, R * 1.0005)
                L.linie((255, 120, 80), P, sp, (110 + 145 * math.exp(-v * 2.5)) * al, 4)
    return None


FUNKTION = {"route": route, "mauer": mauer, "sperre": sperre, "gipfel": gipfel, "saeulen": saeulen, "welle": welle, "grenze": grenze}


def zeichnen(a, K, liste, u, al, t):
    """Alle Animationen eines Satzes: erst das Licht, dann Fahrzeuge und Schrift darüber."""
    if u <= 0 or al <= 0:
        return a
    L = Licht()
    danach = [FUNKTION[x["art"]](a, L, K, x, u, al, t) for x in liste]
    a = L.auftragen(a)
    for f in danach:
        if f:
            a = f(a)
    return a


def satelliten(a, K, t):
    """Aus der Ferne kreisen kleine Satelliten um die Erde: Bewegung ohne Aussage."""
    al = klemm((K.d - .75) / .4)
    if al <= 0:
        return a
    L, koerper = Licht(), []
    for i, (neig, start, tempo) in enumerate(((.9, 0, .22), (-.6, 2.1, .17), (1.3, 4, .2))):
        w = start + t * tempo - np.arange(14) * .022
        X = np.stack([np.cos(w), np.sin(w) * math.cos(neig), np.sin(w) * math.sin(neig)], 1) * (1.16 + .03 * i)
        Q, s = sehen(K, X)
        for j in range(13):
            L.linie((190, 215, 255), Q[j:j + 2], s[j:j + 2], (120 - 9 * j) * al, 2)
        if s[0]:
            koerper.append(Q[0])
    a = L.auftragen(a)
    for q in koerper:
        einfuegen(a, satellit(), q[0] - 24, q[1] - 24, al)
    return a


@functools.lru_cache(None)
def satellit():
    im = Image.new("RGBA", (192, 192))
    d = ImageDraw.Draw(im)
    for x in (14, 124):
        d.rectangle((x, 72, x + 54, 120), fill=(64, 110, 190, 255), outline=(220, 230, 250, 255), width=5)
    d.rectangle((74, 66, 118, 126), fill=(225, 228, 236, 255))
    return np.asarray(im.rotate(25, Image.BICUBIC).resize((48, 48), Image.LANCZOS))
