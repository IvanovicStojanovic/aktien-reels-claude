"""Weitere Animationen für den Globus: Krieg, Politik, Technik, Energie und Katastrophen.

Gleicher Aufbau wie in animation.py: (a, L, K, x, u, al, t) -> Funktion, die nach dem Licht zeichnet. Felder je Art:
  vormarsch    {"von", "nach", "ueber": [..], "fahrzeug": "panzer"}     breiter Pfeil, auf dem Truppen vorrücken
  front        {"linie": [[lon, lat], ..], "text"}                      glühende Frontlinie mit Artillerie auf beiden Seiten
  aufmarsch    {"ort", "fahrzeug": "soldaten", "anzahl": 6, "gegen": "UA", "text"}   Einheiten sammeln sich an einem Ort
  luftabwehr   {"ort", "text"}                                          Schutzkuppel, Abfangraketen zerstören Anfliegendes
  blockade     {"linie": [[lon, lat], ..], "text"}                      Kriegsschiffe riegeln ein Seegebiet ab
  start        {"ort", "nach", "text"}                                  Rakete hebt ab (Test), mit nach fliegt sie im hohen Bogen
  aufklaerung  {"ort", "fahrzeug": "satellit", "text"}                  Satellit oder Drohne tastet den Ort ab
  gebiet       {"land"} oder {"punkte": [[lon, lat], ..], "text"}       schraffiertes, umstrittenes oder besetztes Gebiet
  cyber        {"land", "von", "text"}                                  Datenströme und Störungen legen sich über das Land
  stromausfall {"land", "text"}                                         die Lichter des Landes gehen aus
  protest      {"ort", "text"}     putsch {"land", "ort", "text"}     wahl {"land", "ort", "text"}
  waffenruhe   {"laender": [..]} oder {"linie": [..]}, "text"           Rot wird Grün, eine Taube fliegt
  abkommen     {"laender": [..], "ort", "text"}                         Vertrag zwischen Ländern
  buendnis     {"laender": [..], "text"}                                Netz aus Licht zwischen den Partnern
  pipeline     {"von", "nach", "ueber": [..], "inhalt": "gas", "stopp": true, "leck": true, "text"}
  atom         {"ort", "modus": "anlage" | "bunker" | "test", "text"}
  katastrophe  {"ort", "typ": "erdbeben" | "sturm" | "flut" | "brand" | "vulkan", "text"}
  ausbreitung  {"von", "nach": [..], "figur": "virus"}                  etwas greift auf andere Länder über
  abwurf       {"ort", "text"}                                          Hilfsgüter am Fallschirm
  kurs         {"ort", "figur": "fass", "richtung": "hoch", "text"}     Preis oder Kurs steigt oder fällt
  figur        {"ort", "figur": "hammer", "text"}                       eine Figur wächst am Ort aus der Karte
"""
import functools
import math

import cv2
import numpy as np
from PIL import Image, ImageDraw

import animation as an
import figuren as f3
import globus as g
from globus import H, W, ease, einfuegen, feder, klemm, lage, lonlat, v3, zwischen

ROT, WARM, KUEHL, GRUEN, GELB = (255, 70, 58), (255, 214, 130), (120, 205, 255), (90, 235, 140), (255, 205, 40)
RADIUS = {"aufmarsch": 2.6, "luftabwehr": 2.4, "start": 3.2, "aufklaerung": 2.6, "protest": 2.4, "putsch": 2.6, "wahl": 3, "atom": 2.6,
          "katastrophe": 3.2, "abwurf": 2.4, "kurs": 4, "figur": 3.2}   # Umkreis im Bild in Grad


def mitte(x):
    o = x.get("ort") or x.get("land")
    return an.ort(o) if o else None


def orte(x):
    """Punkte, die im Bild sein müssen, oder None, wenn animation.py es selbst weiß."""
    art = x["art"]
    if art in ("vormarsch", "pipeline"):
        return [an.ort(x["von"])] + [an.ort(p) for p in x.get("ueber") or []] + [an.ort(x["nach"])]
    if x.get("linie") or x.get("punkte"):
        P = [an.ort(p) for p in x.get("linie") or x["punkte"]]
        r = max(.8, .18 * max(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a in P for b in P))
        return [(p[0] + s * r, min(85, max(-85, p[1] + s * r * .6))) for p in P for s in (-1, 1)]
    if art in ("waffenruhe", "abkommen", "buendnis"):
        return [lage(c)[:2] for c in x["laender"]] + ([an.ort(x["ort"])] if x.get("ort") else [])
    if art == "ausbreitung":
        return [an.ort(x["von"])] + [lage(c)[:2] for c in x["nach"]]
    if art == "sperre" and x.get("figur"):
        return [lonlat(rund(an.ort(x["ort"]), 8, w * math.pi / 2)) for w in range(4)]
    if art in RADIUS:
        p, r = mitte(x), float(x.get("radius") or RADIUS[art])
        if not x.get("ort"):
            r = max(r, lage(x["land"])[2] * .3)
        q = [lonlat(rund(p, r, w * math.pi / 2)) for w in range(4)]
        return q + ([an.ort(x["nach"])] if x.get("nach") else [])
    return None


def stoesse(x):
    """Zeitpunkte (Sekunden nach Beginn) für einen tiefen Ton."""
    return {"start": [.5], "putsch": [1.3], "atom": [.6] if x.get("modus") == "test" else [], "stromausfall": [.8], "aufmarsch": [.9],
            "katastrophe": [.4], "luftabwehr": [1.3]}.get(x["art"], [])


# ----------------------------------------------------------------- Helfer
def rund(p, grad, w):
    """Punkt im Abstand grad um p, w = Richtung (0 = Osten, pi/2 = Norden)."""
    M, lo = v3(*p), math.radians(p[0])
    ost = np.array([-math.sin(lo), math.cos(lo), 0])
    r = math.radians(grad)
    return math.cos(r) * M + math.sin(r) * (math.cos(w) * ost + math.sin(w) * np.cross(M, ost))


def eins(K, X):
    Q, s = an.sehen(K, np.asarray(X, np.float64)[None])
    return Q[0], bool(s[0])


def gross(K):
    """Übliche Größe einer Figur im Bild."""
    return max(180, min(240, 258 - 48 * K.d))


def weg(P, n=70):
    """Kette von Punkten -> gleichmäßig verteilte Punkte auf der Oberfläche."""
    V = [v3(*p) for p in P]
    w = [math.acos(max(-1., min(1., float(a @ b)))) for a, b in zip(V, V[1:])]
    aus = []
    for a, b, wi in zip(V, V[1:], w):
        k = max(2, int(n * wi / max(1e-9, sum(w))))
        aus += [zwischen(a, b, i / k) for i in range(k)]
    return np.array(aus + [V[-1]]) * 1.0005


def bogen(K, A, B, n=40, h=.2):
    A, B = v3(*A), v3(*B)
    w = math.acos(max(-1., min(1., float(A @ B))))
    return an.sehen(K, np.array([zwischen(A, B, j / n) * (1.001 + min(.16, w * h) * math.sin(math.pi * j / n)) for j in range(n + 1)]))


def richtung(q0, q1):
    return math.degrees(math.atan2(q1[1] - q0[1], q1[0] - q0[0]))


def flaeche(Q):
    """Maske (Ausschnitt, x0, y0) für ein oder mehrere Vielecke."""
    Q = [np.clip(q, -3000, 5000) for q in Q if len(q) > 2]
    if not Q:
        return None
    alle = np.vstack(Q)
    x0, y0 = max(0, int(alle[:, 0].min()) - 3), max(0, int(alle[:, 1].min()) - 3)
    x1, y1 = min(W, int(alle[:, 0].max()) + 4), min(H, int(alle[:, 1].max()) + 4)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return None
    m = np.zeros((y1 - y0, x1 - x0), np.uint8)
    for q in Q:
        cv2.fillPoly(m, [((q - (x0, y0)) * 8).astype(np.int32)], 255, cv2.LINE_AA, 3)
    return m, x0, y0


def faerben(a, F, farbe, al):
    """Fläche einfärben; al ist eine Zahl oder ein Feld in der Größe des Ausschnitts."""
    if F is None:
        return
    m, x0, y0 = F
    h, w = m.shape
    k = (m.astype(np.float32) / 255 * al)[:, :, None]
    s = a[y0:y0 + h, x0:x0 + w]
    a[y0:y0 + h, x0:x0 + w] = (s * (1 - k) + np.asarray(farbe, np.float32) * k).astype(np.uint8)


def landflaeche(K, land):
    return flaeche([Q[s] for Q, s in (an.sehen(K, R * 1.0003) for R in an.umriss(land)) if s.sum() > 3])


def rand(L, K, land, farbe, hell, dick=3):
    for R in an.umriss(land)[:5]:
        Q, s = an.sehen(K, R * 1.0005)
        L.linie(farbe, Q, s, hell, dick)


def wellen(L, K, p, r, u, al, farbe, n=3, takt=1.6, dick=4):
    """Ringe, die sich auf dem Boden ausbreiten (r in Grad)."""
    for i in range(n):
        f = u / takt - i / n
        if f > 0:
            f %= 1
            R, s = an.sehen(K, an.kreis(p, math.radians(r) * (.12 + .88 * f)) * 1.0005)
            L.linie(farbe, R, s, 235 * (1 - f) * al, dick)


@functools.lru_cache(4000)
def land_bei(lon, lat):
    """Liegt der Punkt auf Land? Panzer und Brände gehören nicht ins Meer."""
    for c in g.laender():
        for q in g.ringe(c):
            x0, y0, x1, y1 = _kasten(c, id(q), q)
            if x0 <= lon <= x1 and y0 <= lat <= y1 and cv2.pointPolygonTest(np.float32(q), (float(lon), float(lat)), False) >= 0:
                return True
    return False


_KASTEN = {}


def _kasten(c, k, q):
    if (c, k) not in _KASTEN:
        _KASTEN[c, k] = g.kasten(q)
    return _KASTEN[c, k]


def band(a, Q, s, farbe, dick, al, kern=None):
    """Deckende Linie mit dunklem Rand, bleibt auch auf hellen Flaggen erkennbar."""
    b = a if al >= 1 else a.copy()
    teile = [t_ for t_ in np.split(Q, np.flatnonzero(~s)) if len(t_) > 2]
    for f, d, dy in (((8, 10, 18), dick + 8, 5), (farbe, dick, 0), (kern, max(2, dick // 3), 0)):
        for q in teile:
            if f:
                cv2.polylines(b, [np.int32((np.clip(q[1:], -3000, 5000) + (0, dy)) * 8)], False, f, d, cv2.LINE_AA, 3)
    if b is not a:
        cv2.addWeighted(b, al, a, 1 - al, 0, a)


def text(a, x, p, u, al, dy=150, ab=.5, z=48):
    if x.get("text") and u > ab:
        an.name(a, x["text"], (p[0], p[1] + dy), al * ease((u - ab) / .25), "mitte", z)


def auseinander(K, liste):
    """Zwei Figuren an nahen Orten rücken zur Seite, damit keine die andere oder deren Namen verdeckt."""
    for x in liste:
        x["_schub"] = 0.0
    paar = [x for x in liste if x["art"] in ("figur", "atom") and x.get("modus") != "test"]
    if len(paar) == 2:
        (p, _), (q, _) = (eins(K, v3(*mitte(x), 1.0005)) for x in paar)
        fehlt = 330 - abs(p[0] - q[0])
        if fehlt > 0 and abs(p[1] - q[1]) < 330:
            links = 1 if p[0] <= q[0] else -1
            paar[0]["_schub"], paar[1]["_schub"] = -links * fehlt / 2, links * fehlt / 2


def versetzt(p, x):
    """Platz der Figur; ist sie verschoben, zeigt eine Linie auf den wirklichen Ort."""
    if not x.get("_schub"):
        return p
    q = p + (x["_schub"], 0)
    x["_linie"] = np.linspace(p, q, 5)
    return q


def hinweis(a, x, al):
    """Punkt am wirklichen Ort und Linie zur verschobenen Figur."""
    if x.get("_schub"):
        band(a, x["_linie"], np.ones(5, bool), (255, 196, 60), 6, al)
        cv2.circle(a, tuple(np.int32(x["_linie"][0]).tolist()), 12, (20, 22, 30), -1, cv2.LINE_AA)
        cv2.circle(a, tuple(np.int32(x["_linie"][0]).tolist()), 8, (255, 196, 60), -1, cv2.LINE_AA)


def steht(a, name, p, px, v, al=1.0, t=0.0):
    """Figur wächst federnd aus dem Ort; der Fuß bleibt am Ort."""
    if v <= 0:
        return
    gr = px * (.2 + .8 * feder(v / .6))
    f3.setze(a, name, (p[0], p[1] - gr * .18), gr, 0, al * klemm(v / .12))


def zufall(i, k=0):
    return (math.sin(i * 127.1 + k * 311.7) * 43758.5453) % 1


@functools.lru_cache(None)
def verbotsring(px):
    im = Image.new("RGBA", (400, 400))
    d = ImageDraw.Draw(im)
    d.line((72, 72, 328, 328), fill=(255, 255, 255, 255), width=54)
    d.ellipse((6, 6, 394, 394), outline=(255, 255, 255, 255), width=58)
    d.line((78, 78, 322, 322), fill=(222, 30, 34, 255), width=36)
    d.ellipse((15, 15, 385, 385), outline=(222, 30, 34, 255), width=40)
    return np.asarray(im.resize((px, px), Image.LANCZOS))


@functools.lru_cache(None)
def zettel(grad, px=104):
    im = Image.new("RGBA", (200, 200))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((45, 25, 155, 175), 8, fill=(250, 250, 246, 255), outline=(120, 130, 150, 255), width=4)
    d.ellipse((80, 50, 120, 90), outline=(40, 50, 70, 255), width=5)
    d.line((86, 56, 114, 84), fill=(214, 34, 34, 255), width=9)
    d.line((114, 56, 86, 84), fill=(214, 34, 34, 255), width=9)
    for y in (112, 130, 148):
        d.line((64, y, 136, y), fill=(160, 168, 182, 255), width=6)
    return np.asarray(im.rotate(-grad, Image.BICUBIC).resize((px, px), Image.LANCZOS))


@functools.lru_cache(None)
def datenmuster():
    """Leuchtende Nullen und Einsen, die sich in Spalten verschieben."""
    im = Image.new("L", (W, H + 400))
    d, r = ImageDraw.Draw(im), np.random.default_rng(5)
    f = g.schrift(30, 700, 100)
    for i, sx in enumerate(range(0, W, 27)):
        hell = int(r.integers(90, 255))
        for y in range(0, H + 400, 34):
            if r.random() < .8:
                d.text((sx, y), "01"[int(r.integers(2))], font=f, fill=int(hell * (.45 + .55 * r.random())))
    return np.asarray(im)


# ----------------------------------------------------------------- Krieg und Militär
def vormarsch(a, L, K, x, u, al, t):
    X = weg(orte(x), 60)
    n = len(X)
    T = np.gradient(X, axis=0)
    N = np.cross(X, T)
    N /= np.linalg.norm(N, axis=1)[:, None] + 1e-12
    ganz = float(np.linalg.norm(np.diff(X, axis=0), axis=1).sum())
    s = .12 + .88 * ease(u / max(1.6, .55 * (x.get("_dauer") or 4)))
    k = max(5, int((n - 1) * s))
    kopf = max(2, int(k * .72)) if k < 14 else k - max(5, int(n * .17))
    b = min(ganz * .2, .13 * K.d)
    br = b * (1.0 - .42 * np.linspace(0, 1, kopf + 1))[:, None]
    li, re = X[:kopf + 1] + N[:kopf + 1] * br, X[:kopf + 1] - N[:kopf + 1] * br
    form = np.vstack([li, X[kopf] + N[kopf] * b * 1.35, X[k], X[kopf] - N[kopf] * b * 1.35, re[::-1]])
    Q, sicht = an.sehen(K, form)
    M, sm = an.sehen(K, X)
    F = flaeche([Q[sicht]])
    L.linie(ROT, np.vstack([Q, Q[:1]]), np.r_[sicht, sicht[:1]], 235 * al, 4)
    px = gross(K) * .8

    def danach(a):
        if F is not None:
            m, x0, y0 = F
            v = M[k] - M[0]
            yy, xx = np.mgrid[0:m.shape[0], 0:m.shape[1]].astype(np.float32)
            p = np.clip(((xx + x0 - M[0][0]) * v[0] + (yy + y0 - M[0][1]) * v[1]) / max(1, float(v @ v)), 0, 1)
            streif = .10 * (np.sin(p * max(6, np.linalg.norm(v) / 26) - t * 7) > .2)
            faerben(a, F, (224, 36, 32), (.22 + .52 * p + streif) * al)
        for i in range(3):
            j = kopf - i * max(5, int(px * .85 / max(1, np.linalg.norm(M[-1] - M[0])) * n)) + 1
            if j > 1 and sm[j]:
                f3.setze(a, x.get("fahrzeug", "panzer"), M[j], px, richtung(M[j - 2], M[j]), al * klemm((j - 1) / 4))
        if sm[-1]:
            text(a, x, M[-1], u, al, 70, .8)
        return a
    return danach


def front(a, L, K, x, u, al, t):
    X = weg([an.ort(p) for p in x["linie"]], 80)
    Q, s = an.sehen(K, X)
    n = len(X)
    w = np.arange(n)
    Nq = np.gradient(Q, axis=0)[:, ::-1] * (1, -1)
    Nq /= np.linalg.norm(Nq, axis=1)[:, None] + 1e-9
    Z = Q + Nq * (9 * np.sin(w * 1.7) + 6 * np.sin(w * .61 + 1))[:, None]
    k = max(2, int(n * ease(u / .8)))
    L.linie((255, 90, 40), Z[:k], s[:k], (150 + 50 * math.sin(t * 9)) * al, 9)
    px = gross(K) * .8
    T3 = np.gradient(X, axis=0)
    N3 = np.cross(T3, X)
    N3 /= np.linalg.norm(N3, axis=1)[:, None] + 1e-12
    stellen = []
    for i, (ant, seite) in enumerate(((.15, 1), (.5, 1), (.85, 1), (.2, -1), (.55, -1), (.9, -1))):
        j = int(ant * (n - 1))
        for weit in (.75, .55):   # näher heran, falls dort Wasser ist
            P3 = X[j] + N3[j] * seite * weit * px * K.d / K.f
            lo, la = lonlat(P3 / np.linalg.norm(P3))
            if land_bei(round(lo, 2), round(la, 2)):
                stellen.append((i, j, P3))
                break
    feuer = []
    for i in range(int(u / .32) + 1):   # Einschläge beiderseits der Linie
        v, j, seite = u - .5 - i * .32, int(zufall(i) * (n - 1)), 1 if zufall(i, 2) > .5 else -1
        if 0 < v < 1.3 and s[j]:
            feuer.append((Z[j] + Nq[j] * seite * (40 + 70 * zufall(i, 3)), v, i))

    def danach(a):
        band(a, Z[:k], s[:k], ROT, 9, al, (255, 236, 200))
        for i, j, P3 in stellen:
            p, da = eins(K, P3)
            if da and u > .2 + .1 * i:
                w = Z[j] - p
                f3.setze(a, "haubitze" if i % 2 else "panzer", p - w / (np.linalg.norm(w) + 1e-9) * 9 * math.exp(-6 * ((t + .5 * i) % 1.3)), px, richtung(p, Z[j]),
                         al * klemm((u - .2 - .1 * i) / .2))
        for q, v, i in feuer:
            f3.effekt(a, "explosion", q, px * .95, v / 1.3, al, i % 2 == 1)
        text(a, x, Q[n // 2], u, al, 60, .6)
        return a
    return danach


def aufmarsch(a, L, K, x, u, al, t):
    p, da = eins(K, v3(*mitte(x), 1.0005))
    if not da:
        return None
    wellen(L, K, mitte(x), RADIUS["aufmarsch"] * .8, u, al, (255, 170, 90), 2, 2.2)
    grad = -28.0
    if x.get("gegen"):
        z, _ = an.sehen(K, v3(*an.ort(x["gegen"]), 1.0005)[None])
        grad = richtung(p, z[0])
    c, s = math.cos(math.radians(grad)), math.sin(math.radians(grad))
    n, px = int(x.get("anzahl") or 6), gross(K) * .88
    stellen = []
    for i in range(n):   # Reihen quer zur Marschrichtung, von oben schräg gesehen
        q, r = (i % 3) - (min(n, 3) - 1) / 2, i // 3 - ((n - 1) // 3) / 2
        ziel = p + np.array([-s * q - c * r, (c * q - s * r) * .8]) * px * .74
        v = ease((u - .1 - .13 * i) / 1.3)
        stellen.append((ziel - np.array([c, s * .8]) * 420 * (1 - v), klemm((u - .1 - .13 * i) / .3)))

    def danach(a):
        for q, k in sorted(stellen, key=lambda z: z[0][1]):
            f3.setze(a, x.get("fahrzeug", "soldaten"), q, px, grad, al * k)
        text(a, x, p, u, al, px * .74 * (1 + (n - 1) // 3) / 2 + 105)
        return a
    return danach


def luftabwehr(a, L, K, x, u, al, t):
    o = mitte(x)
    M, r = v3(*o), math.radians(float(x.get("radius") or RADIUS["luftabwehr"]))
    o1 = v3(o[0] + 90, 0)
    o2 = np.cross(M, o1)
    auf = ease(u / .9)

    def kuppel(w, e):
        return M + r * (math.cos(e) * (math.cos(w) * o1 + math.sin(w) * o2) + math.sin(e) * M)
    q, da = eins(K, M * 1.0005)
    if not da:
        return None
    ww = np.linspace(0, 2 * math.pi, 65)
    for i in range(5):
        e = i * math.pi / 10 * auf
        R, s = an.sehen(K, np.array([kuppel(w, e) for w in ww]))
        L.linie(KUEHL, R, s, (210 if i == 0 else 95) * al, 4 if i == 0 else 2)
    for w in np.linspace(0, math.pi, 7)[:-1]:
        R, s = an.sehen(K, np.array([kuppel(w, e) for e in np.linspace(0, math.pi, 41) * auf]))
        L.linie(KUEHL, R, s, (70 + 25 * math.sin(t * 3 + w * 4)) * al, 2)
    huelle = an.sehen(K, np.array([kuppel(w, e) for e in np.linspace(0, 1.57, 6) * auf for w in ww[::4]]))[0]
    F = flaeche([cv2.convexHull(np.float32(huelle)).reshape(-1, 2)])
    px, teile = gross(K), []
    for i in range(6):   # Anfliegendes trifft auf Abfangrakete
        t0 = .9 + i * .85
        v = u - t0 + 1.1
        if v < 0 or v > 2.3:
            continue
        w, e = zufall(i, 4) * 2.6 + .25, .75 + .35 * zufall(i, 5)
        Z = kuppel(w, e)
        ziel, _ = an.sehen(K, Z[None])
        aus, _ = an.sehen(K, (M + (Z - M) * 2.6)[None])
        teile.append((ziel[0], aus[0], v, i))
        if v < 1.1:
            for A, B, farbe, st in ((aus[0], ziel[0], (255, 140, 70), 0), (q, ziel[0], KUEHL, .45)):
                p = klemm((v / 1.1 - st) / (1 - st))
                if p > 0:
                    L.linie(farbe, np.array([A + (B - A) * max(0, p - .5), A + (B - A) * p]), np.array([True, True]), 200 * al, 4)

    def danach(a):
        faerben(a, F, (90, 180, 255), .13 * al * auf)
        steht(a, "luftabwehr", q, px * 1.25, u - .1, al)
        for ziel, aus, v, i in teile:
            if v < 1.1:
                p = v / 1.1
                f3.setze(a, "drohne" if i % 2 else "rakete", aus + (ziel - aus) * p, px * .6, richtung(aus, ziel), al * klemm(v / .15), aus + (ziel - aus) * p + (30, 90))
                p2 = klemm((p - .45) / .55)
                if p2 > 0:
                    f3.setze(a, "abfangrakete", q + (ziel - q) * p2, px * .55, richtung(q, ziel), al, q + (ziel - q) * p2 + (20, 60))
            else:
                f3.effekt(a, "luftexplosion", ziel, px * 1.25, (v - 1.1) / 1.2, al, i % 2 == 1)
        text(a, x, q, u, al, 130)
        return a
    return danach


def blockade(a, L, K, x, u, al, t):
    X = weg([an.ort(p) for p in x["linie"]], 80)
    Q, s = an.sehen(K, X)
    n = len(X)
    k = max(2, int(n * ease(u / .9)))
    for i in range(0, k, 4):
        L.linie(ROT, Q[i:i + 3], s[i:i + 3], (200 + 50 * math.sin(t * 4 - i * .3)) * al, 6)
    px = gross(K) * 1.15
    laenge = float(np.linalg.norm(np.diff(Q, axis=0), axis=1).sum())
    zahl = max(1, min(int(x.get("anzahl") or 4), int(laenge / (px * .7)) + 1))

    def danach(a):
        for i in range(zahl):
            p = (i + .5) / zahl + .05 * math.sin(u * .55 + i)
            j = min(n - 3, max(2, int(p * (n - 1))))
            v = u - .25 - i * .15
            if v > 0 and s[j]:
                bug = richtung(Q[j - 2], Q[j + 2]) + (0 if math.cos(u * .55 + i) > -.2 else 180)
                f3.setze(a, "kriegsschiff", Q[j], px, bug if i % 2 == 0 else bug + 180, al * klemm(v / .3))
        if s[n // 2] and u > 1.1:
            an.schild_fallen(a, Q[n // 2], u - 1.1, al, 130)
        text(a, x, Q[n // 2], u, al, 130, 1.2)
        return a
    return danach


def start(a, L, K, x, u, al, t):
    o = mitte(x)
    p0, da = eins(K, v3(*o, 1.0005))
    if not da:
        return None
    px, v = gross(K) * 1.1, u - .55
    if x.get("nach"):
        A, B = v3(*o), v3(*an.ort(x["nach"]))
        w = math.acos(max(-1., min(1., float(A @ B))))
        h, dauer = min(.3, .08 + w * .45), max(2.2, .62 * (x.get("_dauer") or 4))
        P, s = an.sehen(K, np.array([zwischen(A, B, j / 60) * (1.0005 + h * math.sin(math.pi * j / 60)) for j in range(61)]))
        q = klemm(v / dauer) ** 1.35
        P = P[:max(2, int(60 * q) + 1)]
        kopf, grad = P[-1], richtung(P[-2], P[-1]) if len(P) > 2 else -90
    else:
        y = -260 * max(0, v) ** 2.1
        P = np.array([p0 + (0, y * i / 20) for i in range(21)])
        s, q, kopf, grad = np.ones(61, bool), 0, p0 + (0, y - px * .3), -90
    if v > 0:
        m = max(0, len(P) - 26)
        L.linie((255, 170, 90), P[m:], s[:len(P)][m:], 240 * al * (1 - q ** 8), 9)
        L.punkt((255, 190, 110), P[-1], 20 + 5 * math.sin(t * 40), 255 * al * (1 - q ** 8))
        wellen(L, K, o, 1.6, v, al * klemm(1.6 - v), WARM, 2, 1.1)

    def danach(a):
        if v > 0:
            for i in range(5):   # Rauch bleibt am Startplatz liegen
                f3.rauch(a, p0 + ((i - 2) * 34, 12 + 8 * (i % 2)), px * .9 * ease(v / .7), u, al * .9 * klemm(v / .2), i)
        if q < 1 and kopf[1] > -300:
            f3.setze(a, "ballistisch", kopf if v > 0 else p0 - (0, px * .3), px, grad if v > 0 else -90, al * klemm(u / .25), p0 if v <= 0 else None)
        elif q >= 1:
            wasser = u - .55 - dauer
            f3.effekt(a, "luftexplosion", kopf, px * .7, wasser / .8, al * .8)
        if 0 < v < .9:
            f3.effekt(a, "explosion", p0, px * 1.3, .12 + v * .6, al * klemm((.9 - v) / .3))
        text(a, x, p0, u, al, 100, .3)
        return a
    return danach


def aufklaerung(a, L, K, x, u, al, t):
    o, name = mitte(x), x.get("fahrzeug", "satellit")
    p = -1 + 2 * klemm(u / max(3, (x.get("_dauer") or 4)))
    r = float(x.get("radius") or RADIUS["aufklaerung"])
    q, da = eins(K, v3(*o, 1.0005))
    if not da:
        return None
    oben = q + np.array([p * 330, -430 + 40 * p * p])
    wink = math.sin(u * 1.9) * r * .5
    Z = lonlat(rund(o, abs(wink) + .01, 0 if wink > 0 else math.pi))
    R, s = an.sehen(K, an.kreis(Z, math.radians(r * .38)) * 1.0005)
    L.linie(KUEHL, R, s, 250 * al, 4)
    for i in range(4):   # Raster, das beim Abtasten aufleuchtet
        X = np.array([rund(o, r * .9 * q_, i * math.pi / 4) for q_ in np.linspace(-1, 1, 21)])
        P, sp = an.sehen(K, X)
        L.linie(KUEHL, P, sp, 60 * al, 1)
    wellen(L, K, o, r, u, al * .6, KUEHL, 2, 2)
    unten = [R[np.argmin(R[:, 0])], R[np.argmax(R[:, 0])]]
    px = gross(K) * 1.15

    def danach(a):
        F = flaeche([np.array([oben + (-8, 30), oben + (8, 30), unten[1], unten[0]])])
        if F is not None:
            verl = np.linspace(.75, .34, F[0].shape[0])[:, None]
            faerben(a, F, (60, 170, 255), verl * al * (.85 + .15 * math.sin(t * 20)))
            band(a, np.vstack([R, R[:2]]), np.r_[s, s[:2]], (80, 190, 255), 6, al, (225, 245, 255))
        f3.setze(a, name, oben, px, 0, al, False)
        text(a, x, q, u, al, 130)
        return a
    return danach


def gebiet(a, L, K, x, u, al, t):
    if x.get("punkte"):
        R = [weg([an.ort(p) for p in x["punkte"] + x["punkte"][:1]], 90)]
    else:
        R = [r * 1.0005 for r in an.umriss(x["land"])]
    proj = [an.sehen(K, r) for r in R]
    for Q, s in proj[:5]:
        L.linie(ROT, Q, s, (200 + 50 * math.sin(t * 4)) * al, 4)
    F = flaeche([Q[s] for Q, s in proj])

    def danach(a):
        if F is not None:
            m, x0, y0 = F
            yy, xx = np.mgrid[0:m.shape[0], 0:m.shape[1]]
            streif = ((xx + yy + x0 + y0 + int(t * 26)) % 44 < 22) * .38 + .2
            weit = np.clip(ease(u / .9) * 1.3 - xx / max(1, m.shape[1]) * .3, 0, 1)
            faerben(a, F, (226, 40, 34), streif.astype(np.float32) * weit * al)
            text(a, x, (x0 + m.shape[1] / 2, y0 + m.shape[0] / 2), u, al, 16, .5, 54)
        return a
    return danach


# ----------------------------------------------------------------- Technik
def cyber(a, L, K, x, u, al, t):
    land = x["land"]
    c, da = eins(K, v3(*an.ort(x.get("ort") or land), 1.0005))
    F, auf = landflaeche(K, land), ease((u - (.7 if x.get("von") else .1)) / 1.0)
    rand(L, K, land, (70, 255, 190), (150 + 90 * (zufall(int(t * 11)) > .5)) * al, 3)
    punkte = []
    if x.get("von"):
        Q, s = bogen(K, an.ort(x["von"]), an.ort(x.get("ort") or land), 60)
        L.linie((70, 255, 190), Q, s, 90 * al * ease(u / .5), 2)
        for i in range(14):
            j = int(((u * .8 + i / 14) % 1) * 60)
            if s[j] and j / 60 < u / .7:
                punkte.append(Q[j])

    def danach(a):
        for q in punkte:
            g_ = int(7 + 3 * zufall(int(q[0])))
            cv2.rectangle(a, (int(q[0]) - g_, int(q[1]) - g_), (int(q[0]) + g_, int(q[1]) + g_), (150, 255, 215), -1)
        if F is not None and auf > 0:
            m, x0, y0 = F
            h, w = m.shape
            faerben(a, F, (4, 22, 26), .62 * auf * al)
            dy = int(t * 90) % 340 // 2 * 2
            muster = datenmuster()[dy + y0:dy + y0 + h, x0:x0 + w].astype(np.float32) / 255
            faerben(a, F, (80, 255, 180), muster * auf * al)
            for i in range(5):   # Bildstörung: verschobene Streifen
                k = zufall(int(t * 9), i)
                if k > .45 and h > 60:
                    yy, hh, v = int(zufall(int(t * 9), i + 9) * (h - 30)) + y0, 8 + int(24 * k), int((k - .7) * 120)
                    st = np.roll(a[yy:yy + hh, x0:x0 + w].copy(), v, 1)
                    st[:, :, 0] = np.minimum(255, st[:, :, 0].astype(np.int32) + 70)
                    mm = m[yy - y0:yy - y0 + hh, :, None] > 0
                    a[yy:yy + hh, x0:x0 + w] = np.where(mm[:st.shape[0]], st, a[yy:yy + hh, x0:x0 + w])
        if da:
            wackel = (6 * (zufall(int(t * 14)) - .5) * (zufall(int(t * 4), 3) > .5), 0)
            steht(a, "server", c + wackel, gross(K) * 1.35, u - .5, al)
            steht(a, "schloss", c + (gross(K) * .62, 30), gross(K) * .8, u - 1.1, al)
            text(a, x, c, u, al, 150)
        return a
    return danach


def stromausfall(a, L, K, x, u, al, t):
    land = x["land"]
    F = landflaeche(K, land)
    c, da = eins(K, v3(*an.ort(x.get("ort") or land), 1.0005))
    aus = max(1.6, .6 * (x.get("_dauer") or 4))
    R = an.umriss(land)
    alle = [lonlat(q) for q in R[0][::6]]
    lo, hi, la, lb = min(q[0] for q in alle), max(q[0] for q in alle), min(q[1] for q in alle), max(q[1] for q in alle)
    for i in range(110):   # Städte: gehen nacheinander aus
        q, s = eins(K, v3(lo + (hi - lo) * zufall(i), la + (lb - la) * zufall(i, 1), 1.0005))
        if not s or F is None or not (0 <= int(q[1]) - F[2] < F[0].shape[0] and 0 <= int(q[0]) - F[1] < F[0].shape[1]) or F[0][int(q[1]) - F[2], int(q[0]) - F[1]] < 128:
            continue
        v = .7 + aus * zufall(i, 2) - u
        if v > 0:
            flacker = 1 if v > .35 else float(zufall(int(t * 24), i) > .5)
            L.punkt((255, 205, 110), q, 3 + 5 * zufall(i, 3), 255 * al * flacker)
    rand(L, K, land, (120, 150, 210), 120 * al, 2)

    def danach(a):
        if da:
            steht(a, "strommast", c, gross(K) * 1.35, u - .2, al)
            if .7 < u < .7 + aus and zufall(int(t * 12)) > .55:
                blitz = np.array([c + (20 * (zufall(int(t * 12), j) - .5) * 3 + 50, -150 + 42 * j) for j in range(6)])
                cv2.polylines(a, [np.int32(blitz * 8)], False, (190, 225, 255), 6, cv2.LINE_AA, 3)
            text(a, x, c, u, al, 150)
        return a

    def dunkel(a):
        faerben(a, F, (3, 5, 12), .82 * ease((u - .5) / aus) * al)
        return a
    danach.vorher = dunkel
    return danach


# ----------------------------------------------------------------- Politik
def protest(a, L, K, x, u, al, t):
    p, da = eins(K, v3(*mitte(x), 1.0005))
    if not da:
        return None
    wellen(L, K, mitte(x), 2.2, u, al, WARM, 3, 1.4)
    px = gross(K) * .95
    platz = [(0, -.55), (-.72, -.3), (.72, -.3), (-.38, .12), (.38, .12), (-1.0, .2), (1.0, .2)]

    def danach(a):
        for i, (dx, dy) in enumerate(platz):
            v = u - .1 - .11 * i
            if v > 0:
                hupf = abs(math.sin(t * 5.2 + i * 1.9)) * 11
                f3.setze(a, "protest", p + (dx * px * .95, dy * px * .95 - hupf), px * (.3 + .7 * feder(v / .5)), 0, al * klemm(v / .12))
        m = p + (-px * .2, -px * 1.35)
        steht(a, "megafon", m, px * .95, u - .8, al)
        if u > 1.1:
            for i in range(3):
                f = (u * 1.6 + i / 3) % 1
                lay = a.copy()
                cv2.ellipse(lay, (int(m[0] + px * .25), int(m[1] - px * .05)), (int(px * (.25 + .6 * f)),) * 2, 12, -38, 38, (255, 236, 200), 7, cv2.LINE_AA)
                cv2.addWeighted(lay, .8 * (1 - f) * al, a, 1 - .8 * (1 - f) * al, 0, a)
        text(a, x, p, u, al, px * .95)
        return a
    return danach


def putsch(a, L, K, x, u, al, t):
    land = x["land"]
    p, da = eins(K, v3(*mitte(x), 1.0005))
    rand(L, K, land, ROT, (150 + 100 * math.sin(t * 7)) * al, 5)
    F = landflaeche(K, land)
    px = gross(K)

    def danach(a):
        faerben(a, F, (200, 20, 24), (.20 + .16 * math.sin(t * 7)) * al * ease(u / .5))
        if not da:
            return a
        steht(a, "parlament", p, px * 1.6, u - .1, al)
        for i, w in enumerate((205, 335, 160, 20, 90)):
            v = ease((u - .5 - .15 * i) / 1.5)
            r = np.array([math.cos(math.radians(w)), math.sin(math.radians(w)) * .8])
            if v > 0:
                q = p + r * (px * 1.12 + 420 * (1 - v)) + (0, -px * .15)
                f3.setze(a, "soldaten" if i == 4 else "panzer", q, px * .82, richtung(q, p), al * klemm(v * 5))
        text(a, x, p, u, al, px * 1.45)
        return a
    return danach


def wahl(a, L, K, x, u, al, t):
    p, da = eins(K, v3(*mitte(x), 1.0005))
    if x.get("land"):
        rand(L, K, x["land"], WARM, (120 + 40 * math.sin(t * 3)) * al, 3)
    if not da:
        return None
    wellen(L, K, mitte(x), 3, u, al * .7, WARM, 2, 2)
    px = gross(K) * 1.5
    schlitz = p + (-px * .03, -px * .42)

    def danach(a):
        steht(a, "wahlurne", p, px, u - .1, al)
        for i in range(int((u + 1) / .2)):   # Stimmzettel fliegen in die Urne
            v = (u - .55 - i * .2) / .95
            if 0 < v < 1:
                w = zufall(i) * math.pi * 2
                A = p + np.array([math.cos(w) * 470, math.sin(w) * 330 + 40])
                s = v * v * (3 - 2 * v)
                q = A + (schlitz - A) * s + (0, -210 * math.sin(math.pi * v))
                z = zettel(int((1 - s) * 200 * (zufall(i, 1) - .5)) // 8 * 8)
                einfuegen(a, z, q[0] - 52, q[1] - 52, al * klemm(v / .1) * klemm((1 - v) / .08))
        text(a, x, p, u, al, px * .55)
        return a
    return danach


def _knoten(K, laender):
    """Flaggenplätze, die sich nicht überdecken."""
    Q, s = an.sehen(K, np.array([v3(*lage(c)[:2], 1.0005) for c in laender]))
    P = Q.copy()
    for _ in range(40):
        for i in range(len(P)):
            for j in range(i):
                d = P[i] - P[j]
                n = float(np.linalg.norm(d)) or 1
                if n < 112:
                    P[i] += d / n * (112 - n) / 2
                    P[j] -= d / n * (112 - n) / 2
    return Q, P, s


def _flaggen(a, laender, P, s, u, al):
    for i, c in enumerate(laender):
        v = u - .15 - .12 * i
        if v > 0 and s[i]:
            px = max(8, int(104 * (.3 + .7 * feder(v / .5))) // 4 * 4)
            einfuegen(a, an.flaggenknopf(c, px), P[i][0] - px / 2, P[i][1] - px / 2, al * klemm(v / .12))


def einigung(a, L, K, x, u, al, t):
    """Waffenruhe (Rot wird Grün, Taube) und Abkommen (Vertrag)."""
    ruhe = x["art"] == "waffenruhe"
    um = ease((u - .9) / .9) if ruhe else 1
    alt, neu = ROT, GRUEN if ruhe else WARM
    px, lin = gross(K), x.get("linie")
    knoten = None
    if lin:
        Q, s = an.sehen(K, weg([an.ort(p) for p in lin], 80))
        m = Q[len(Q) // 2]
        L.linie(neu if um > .5 else alt, Q, s, 170 * abs(2 * um - 1) * al, 9)
    else:
        knoten = _knoten(K, x["laender"])
        m3 = sum(v3(*lage(c)[:2]) for c in x["laender"])
        o = an.ort(x["ort"]) if x.get("ort") else lonlat(m3 / np.linalg.norm(m3))
        m, _ = eins(K, v3(*o, 1.0005))
        for i, c in enumerate(x["laender"]):
            Q, s = bogen(K, lage(c)[:2], o, 40, .25)
            k = max(2, int(41 * ease((u - .2) / .9)))
            L.linie(alt, Q[:k], s[:k], 200 * (1 - um) * al, 4)
            L.linie(neu, Q[:k], s[:k], 190 * um * al, 5)
            j = int((u * .6 + i * .3) % 1 * 40)
            if s[j] and um > .5:
                L.punkt(neu, Q[j], 9, 255 * al)
        wellen(L, K, o, 3, u - .9, al * .8, neu, 2, 2)

    def danach(a):
        if knoten:
            _flaggen(a, x["laender"], knoten[1], knoten[2], u, al)
        if lin:
            band(a, Q, s, tuple(int(c * (1 - um) + e * um) for c, e in zip(alt, (40, 214, 104))), 17, al, tuple(int(c * (1 - um) + e * um) for c, e in zip((255, 200, 180), (170, 255, 200))))
        if ruhe:
            v = u - .9
            if v > 0:
                nah = ease(v / 1.5)
                q = m + np.array([-380 * (1 - nah) + 14 * math.sin(t), -60 - 170 * (1 - nah) + 15 * math.sin(t * 2.4)])
                gr = px * 1.25
                f3.setze(a, "taube", q, gr, 0, al * klemm(v / .2), q + (30, 130))
        else:
            steht(a, "dokument", m + (0, 20), px * 1.5, u - .7, al)
        text(a, x, m, u, al, 165 if not ruhe else 130, 1.0)
        return a
    return danach


def buendnis(a, L, K, x, u, al, t):
    l_ = x["laender"]
    Q, P, s = _knoten(K, l_)
    paare = [(i, j) for i in range(len(l_)) for j in range(i)]
    for n, (i, j) in enumerate(paare):
        B, sb = bogen(K, lage(l_[i])[:2], lage(l_[j])[:2], 40, .25)
        k = max(2, int(41 * ease((u - .3 - .05 * n) / .8)))
        L.linie(KUEHL, B[:k], sb[:k], 150 * al, 3)
        m = int((u * .55 + n * .37) % 1 * 40)
        if m < k and sb[m]:
            L.punkt(KUEHL, B[m], 7, 255 * al)

    def danach(a):
        _flaggen(a, l_, P, s, u, al)
        text(a, x, (W / 2, P[:, 1].max()), u, al, 130, .8, 54)
        return a
    return danach


# ----------------------------------------------------------------- Energie, Atom, Preise
def pipeline(a, L, K, x, u, al, t):
    X = weg(orte(x), 90)
    Q, s = an.sehen(K, X)
    n = len(X)
    k = max(2, int(n * ease(u / 1.0)))
    halt = n // 2 if x.get("stopp") or x.get("leck") else n
    farbe = (70, 190, 255) if x.get("inhalt", "gas") == "gas" else (255, 176, 60)
    L.linie(farbe, Q[:min(k, halt)], s[:min(k, halt)], 110 * al, 16)
    px = gross(K)
    zu = ease((u - 1.1) / .4) if halt < n else 0

    def rohr(a, von, bis, f, d, dy=0.0):
        P = Q[von:bis][s[von:bis]] + (0, dy)
        if len(P) > 1:
            cv2.polylines(a, [np.int32(P * 8)], False, f, d, cv2.LINE_AA, 3)

    def danach(a):
        b = a if al >= 1 else a.copy()
        for f, d, dy in (((8, 12, 20), 34, 9), ((52, 62, 78), 28, 0), ((150, 162, 180), 21, -1), ((214, 224, 238), 7, -5)):
            rohr(b, 0, k, f, d, dy)
        for i in range(0, k - 1, 9):   # Ringe an den Nähten
            if s[i] and s[i + 1]:
                v = Q[i + 1] - Q[i]
                v = np.array([-v[1], v[0]]) / (np.linalg.norm(v) + 1e-9) * 17
                cv2.line(b, tuple(np.int32((Q[i] - v) * 8).tolist()), tuple(np.int32((Q[i] + v) * 8).tolist()), (74, 86, 104), 9, cv2.LINE_AA, 3)
        for i in range(9):   # fließt in Pulsen
            j = int(((u * .45 + i / 9) % 1) * n)
            if j + 5 < k and (j + 5 < halt or zu < .5):
                rohr(b, j, j + 5, farbe, 13)
        if zu > 0:
            rohr(b, halt, k, (64, 22, 26), 21)
        if b is not a:
            cv2.addWeighted(b, al, a, 1 - al, 0, a)
        if s[0]:
            steht(a, "raffinerie", Q[0], px * 1.05, u - .1, al)
        if halt < n and s[halt]:
            if x.get("leck"):
                if u > 1.1:
                    f3.effekt(a, "explosion", Q[halt], px * 1.5, (u - 1.1) / 1.6, al)
                    f3.feuer(a, Q[halt], px * .6, u, al * klemm((u - 1.5) / .5))
                    f3.rauch(a, Q[halt] - (0, 30), px * 1.3, u, al * .9 * klemm((u - 1.6) / .6))
            elif u > 1.1:
                an.schild_fallen(a, Q[halt], u - 1.1, al, 150)
        text(a, x, Q[min(halt, n // 2)], u, al, 130, .9)
        return a
    return danach


def atom(a, L, K, x, u, al, t):
    o, modus = mitte(x), x.get("modus", "anlage")
    p, da = eins(K, v3(*o, 1.0005))
    if not da:
        return None
    p, px = versetzt(p, x), gross(K) * (.8 if x.get("_schub") else 1)
    if modus == "test":
        v = u - .5
        for i in range(3):
            f = (v - .12 * i) / 1.6
            if 0 < f < 1:
                R, s = an.sehen(K, an.kreis(o, math.radians(3.4) * ease(f)) * 1.0005)
                L.linie((255, 230, 180), R, s, 255 * (1 - f) * al, 8 - 2 * i)
    else:
        wellen(L, K, o, 2.6, u, al, GELB, 3, 2.1, 5)

    def danach(a):
        hinweis(a, x, al)
        if modus == "test":
            v = u - .5
            steht(a, "bunker", p, px * 1.3, u, al)
            if v > 0:
                b = math.exp(-v * 5) * .8 * al
                if b > .02:
                    cv2.addWeighted(a, 1 - b, np.full_like(a, 255), b, 0, a)
                f3.effekt(a, "explosion", p, px * 2.6, v / 2.6, al)
                f3.rauch(a, p, px * 1.9, u, al * klemm((v - 1.5) / .7))
        else:
            steht(a, "akw" if modus == "anlage" else "bunker", p, px * 1.6, u - .1, al)
            if modus == "anlage":   # Dampf über den Kühltürmen
                for i, (dx, dy) in enumerate(((-.38, -.70), (.18, -.66))):
                    f3.effekt(a, "rauch", p + (dx * px, dy * px), px * .7, (u / 2.4 + i * .4) % 1, al * .55 * klemm((u - .7) / .5) * math.sin(math.pi * ((u / 2.4 + i * .4) % 1)))
        text(a, x, p, u, al, 155)
        return a
    return danach


def kurs(a, L, K, x, u, al, t):
    p, da = eins(K, v3(*mitte(x), 1.0005))
    if not da:
        return None
    px, hoch = gross(K), x.get("richtung", "hoch") == "hoch"
    farbe = (72, 226, 128) if hoch else (255, 74, 66)
    wellen(L, K, mitte(x), 3, u, al * .6, farbe, 2, 2)
    n = 9
    Z = np.array([[i / (n - 1), i / (n - 1) + (0 if i in (0, n - 1) else .24 * (zufall(i, 7) - .5))] for i in range(n)])
    if not hoch:
        Z[:, 1] = 1 - Z[:, 1]
    Z = p + (-370, -130) + Z * (700, -430)
    s = ease((u - .4) / max(1.2, .4 * (x.get("_dauer") or 4))) * (n - 1)
    i = min(n - 2, int(s))
    Z = np.vstack([Z[:i + 1], Z[i] + (Z[i + 1] - Z[i]) * (s - i)])

    def danach(a):
        steht(a, x.get("figur", "fass"), p, px * 1.35, u - .1, al)
        if len(Z) > 1 and u > .42:
            b = a if al >= 1 else a.copy()
            unten = flaeche([np.vstack([Z, [Z[-1][0], p[1] - 90], [Z[0][0], p[1] - 90]])])
            if unten is not None:
                faerben(b, unten, farbe, np.linspace(.34, .03, unten[0].shape[0])[:, None])
            v = Z[-1] - Z[-2]
            v = v / (np.linalg.norm(v) + 1e-9)
            w = np.array([-v[1], v[0]])
            spitze = np.array([Z[-1] + v * 62, Z[-1] + w * 40 - v * 8, Z[-1] - w * 40 - v * 8])
            for f, d, dy in (((6, 10, 18), 30, 8), (farbe, 20, 0), (tuple(min(255, c + 90) for c in farbe), 6, -3)):
                cv2.polylines(b, [np.int32((Z + (0, dy)) * 8)], False, f, d, cv2.LINE_AA, 3)
                if d > 6:
                    cv2.fillConvexPoly(b, np.int32((spitze + (0, dy)) * 8), f, cv2.LINE_AA, 3)
            if b is not a:
                cv2.addWeighted(b, al, a, 1 - al, 0, a)
        text(a, x, p, u, al, 185, .7, 84)
        return a
    return danach


# ----------------------------------------------------------------- Katastrophen, Hilfe, Ausbreitung
def katastrophe(a, L, K, x, u, al, t):
    o, typ = mitte(x), x.get("typ", "erdbeben")
    p, da = eins(K, v3(*o, 1.0005))
    if not da:
        return None
    px, r = gross(K), float(x.get("radius") or RADIUS["katastrophe"])
    if typ == "erdbeben":
        for i in range(5):
            f = (u - .2 - .3 * i) / 2.0
            if f > 0:
                f %= 1
                R, s = an.sehen(K, np.array([rund(o, r * (.1 + 1.0 * f) * (1 + .035 * math.sin(14 * w + i) * math.sin(t * 30)), w) for w in np.linspace(0, 2 * math.pi, 73)]) * 1.0005)
                L.linie((255, 150, 60), R, s, 245 * (1 - f) * al, 6)
        for i in range(7):   # Risse im Boden
            w, k = i * .9 + .3, ease((u - .3) / .6)
            X = np.array([rund(o, r * .62 * k * j / 8, w + .22 * math.sin(j * 2.1 + i)) for j in range(9)]) * 1.0005
            Q, s = an.sehen(K, X)
            L.linie((255, 90, 40), Q, s, 210 * al, 4)
    elif typ == "flut":
        for i in range(6):
            f = (u * .35 + i / 6) % 1
            R, s = an.sehen(K, np.array([rund(o, r * f * (1 + .05 * math.sin(9 * w + t * 3 + i)), w) for w in np.linspace(0, 2 * math.pi, 73)]) * 1.0005)
            L.linie((110, 200, 255), R, s, 190 * math.sin(math.pi * f) * al, 5)
    herde = []
    if typ == "brand":
        for i in range(26):
            w, rr = zufall(i) * 6.28, r * .6 * math.sqrt(zufall(i, 1))
            X = rund(o, rr, w)
            q, s = eins(K, X * 1.0005)
            if s and land_bei(*(round(c, 2) for c in lonlat(X))):
                herde.append((i, q))
                L.punkt((255, 110, 30), q, 34 * ease((u - .09 * i) / .5) * (1 + .15 * math.sin(t * 9 + i)), 120 * al)
    if typ in ("brand", "vulkan"):
        wellen(L, K, o, r * .8, u, al * .8, (255, 120, 50), 2, 1.8)

    def danach(a):
        if typ == "erdbeben":
            st = (9 * math.sin(t * 47) * klemm(2.6 - u), 5 * math.sin(t * 61) * klemm(2.6 - u)) if u > .3 else (0, 0)
            steht(a, "gebaeude", p + st, px * 1.5, u - .05, al)
            if u > .5:
                for i in (-1, 1):
                    f3.rauch(a, p + (i * px * .5, 20), px * .8, u, al * .7 * klemm((u - .5) / .5), i + 2)
        elif typ == "flut":
            R, s = an.sehen(K, np.array([rund(o, r * .95 * ease(u / 2.2) * (1 + .09 * math.sin(5 * w + 1) + .05 * math.sin(11 * w + t * 2)), w) for w in np.linspace(0, 2 * math.pi, 90)]))
            faerben(a, flaeche([R[s]]), (32, 120, 214), .62 * al)
            steht(a, "gebaeude", p + (0, 3 * math.sin(t * 2)), px * 1.4, u - .05, al)
            F = flaeche([np.array([p + (dx, 42 + 9 * math.sin(dx * .05 + t * 4)) for dx in range(-int(px * .75), int(px * .75), 8)] + [p + (px * .5, 130), p + (-px * .5, 130)])])
            faerben(a, F, (46, 140, 230), .85 * al * ease((u - .6) / .8))
        elif typ == "sturm":
            wirbel(a, K, o, r, u, al)
        elif typ == "brand":
            for i, q in sorted(herde, key=lambda h: h[1][1]):
                v = u - .09 * i - .1
                if v > 0:
                    if i % 3 == 0:
                        f3.rauch(a, q - (0, 24), px * 1.25, u, al * .85 * klemm((v - .3) / .6), i)
                    f3.feuer(a, q, px * (.34 + .34 * zufall(i, 2)) * ease(v / .5), u, al, i)
        else:
            steht(a, "vulkan", p, px * 1.5, u, al)
            kr = p - (0, px * .66)
            if u > .7:
                f3.rauch(a, kr + (0, 10), px * 2.0, u, al * klemm((u - .8) / .6))
                f3.feuer(a, kr + (0, 16), px * .62 * (1 + .12 * math.sin(t * 7)), u, al)
                for i in range(14):   # Glutbrocken
                    v = (u * .8 + zufall(i)) % 1
                    w = (zufall(i, 1) - .5) * 2.2
                    cv2.circle(a, (int(kr[0] + w * 190 * v), int(kr[1] - (300 + 120 * zufall(i, 2)) * v + 520 * v * v)), int(3 + 5 * zufall(i, 3)), (255, int(120 + 90 * (1 - v)), 40), -1, cv2.LINE_AA)
                f3.effekt(a, "explosion", kr + (0, 30), px * 1.3, (u - .7) / 1.5, al)
        text(a, x, p, u, al, 165 if typ != "sturm" else 60)
        return a
    return danach


@functools.lru_cache(None)
def _wirbelbild(n=720):
    """Wolkenspirale von oben, Auge in der Mitte."""
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    x, y = (xx - n / 2) / (n / 2), (yy - n / 2) / (n / 2)
    r, w = np.sqrt(x * x + y * y) + 1e-6, np.arctan2(y, x)
    rng = np.random.default_rng(8)
    rau = sum(cv2.resize(rng.random((k, k * 2)).astype(np.float32), (n, n), interpolation=cv2.INTER_CUBIC) * s for k, s in ((6, .5), (14, .3), (34, .2)))
    dreh = w + 3.1 * np.log(r + .09)
    qx, qy = (np.cos(dreh) * r + 1) / 2, (np.sin(dreh) * r + 1) / 2   # Wolken folgen der Drehung
    fein = cv2.remap(rau, (qx * (n - 1)).astype(np.float32), (qy * (n - 1)).astype(np.float32), cv2.INTER_LINEAR)
    fein = (fein - fein.min()) / (fein.max() - fein.min())
    arm = .5 + .5 * np.cos(2 * dreh + 2.2 * (fein - .5))
    d = np.clip(1.25 * arm + 2.2 * (fein - .5) + 1.3 * np.exp(-(r / .34) ** 2) - .25 - .35 * r, 0, 1) * np.clip((1 - r) * 3.0, 0, 1) * np.clip((r - .05) * 24, 0, 1)
    licht = cv2.GaussianBlur(d, (0, 0), 3)
    hell = np.clip(.74 + 9 * (licht - np.roll(np.roll(licht, 4, 0), 4, 1)) * .22 + .25 * (fein - .4), .42, 1.06)
    return np.dstack([np.clip(hell * c, 0, 255) for c in (236, 243, 252)] + [d * 250]).astype(np.uint8)


def wirbel(a, K, o, r, u, al):
    """Sturm: die Spirale liegt auf der Karte und dreht sich (auf der Südhalbkugel andersherum)."""
    n = 720
    k = ease(u / 1.0)
    e, s = an.sehen(K, np.array([rund(o, r * 1.15 * (.4 + .6 * k) * 1.414, w) for w in (2.356, .785, -.785, -2.356)]) * 1.004)
    if not s.all():
        return
    b = _wirbelbild()
    if o[1] < 0:
        b = b[:, ::-1]
    D = np.vstack([cv2.getRotationMatrix2D((n / 2, n / 2), u * 62 * (1 if o[1] >= 0 else -1), 1), [0, 0, 1]])
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [n, 0], [n, n], [0, n]]), np.float32(e)) @ D
    for schatten in (True, False):
        V = np.float64([[1, 0, 16], [0, 1, 26], [0, 0, 1]]) @ M if schatten else M
        q = cv2.warpPerspective(b, V, (W, H), flags=cv2.INTER_LINEAR)
        if schatten:
            q = np.dstack([np.zeros_like(q[:, :, :3]), cv2.GaussianBlur(q[:, :, 3], (0, 0), 7)])
        einfuegen(a, q, 0, 0, (.45 if schatten else .95) * k * al)


def ausbreitung(a, L, K, x, u, al, t):
    o, farbe = an.ort(x["von"]), (255, 84, 70)
    p, da = eins(K, v3(*o, 1.0005))
    wellen(L, K, o, 3, u, al, farbe, 3, 1.5)
    dauer = max(1.6, .5 * (x.get("_dauer") or 4))
    klein = []
    for c in x["nach"]:
        Q, s = bogen(K, o, lage(c)[:2], 50, .12)
        L.linie(farbe, Q, s, 70 * al, 2)
        for i in range(9):
            j = (u - .3) / dauer - i * .09
            if j > 0:
                j = int((j % 1.4) * 50)
                if j <= 50 and s[j]:
                    klein.append((Q[j] + (9 * math.sin(i * 2 + t * 3), 9 * math.cos(i * 3 + t * 2)), i))
        v = u - .3 - dauer
        if v > 0:
            rand(L, K, c, farbe, (110 + 145 * math.exp(-v * 2.5)) * al, 4)

    def danach(a):
        fig = x.get("figur", "virus")
        for q, i in klein:
            f3.setze(a, fig, q, 62 - 3 * (i % 4), 0, al)
        if da:
            steht(a, fig, p, gross(K) * (1.1 + .04 * math.sin(t * 5)), u, al)
            text(a, x, p, u, al, 130)
        return a
    return danach


def abwurf(a, L, K, x, u, al, t):
    o = mitte(x)
    wellen(L, K, o, 2, u, al, WARM, 2, 2)
    px = gross(K)
    teile = []
    for i in range(5):
        q, s = eins(K, rund(o, 1.15 * (i > 0), i * 1.57 + .5) * 1.0005)
        if s:
            teile.append((q, i))

    def danach(a):
        for q, i in sorted(teile, key=lambda z: z[0][1]):
            v = (u - .1 - .28 * i) / 2.1
            if v > 0:
                h = 560 * (1 - ease(v))
                f3.setze(a, "hilfe", q + (16 * math.sin(t * 2 + i) * klemm(h / 60), -h - px * .25), px * .95, 0, al * klemm(v * 6), q)
        if teile:
            text(a, x, teile[0][0], u, al, 150)
        return a
    return danach


def figur(a, L, K, x, u, al, t):
    o, n = mitte(x), int(x.get("anzahl") or 1)
    p, da = eins(K, v3(*o, 1.0005))
    if not da:
        return None
    wellen(L, K, o, 3, u, al * .8, WARM, 2, 2)
    p = versetzt(p, x)
    px = gross(K) * (1.25 if x.get("_schub") else 1.65 if n == 1 else 1.05)

    def danach(a):
        hinweis(a, x, al)
        for i in range(n):
            q = p + ((i - (n - 1) / 2) * px * .9, 0)
            if x["figur"] == "hammer" and u > .6:   # schlägt auf
                q = q - (0, 46 * max(0, math.sin((u - .6) * 5)) ** 2 * klemm(3 - u))
            steht(a, x["figur"], q, px, u - .1 - .15 * i, al)
        text(a, x, p, u, al, px * .5 + 50)
        return a
    return danach


FUNKTION = {"vormarsch": vormarsch, "front": front, "aufmarsch": aufmarsch, "luftabwehr": luftabwehr, "blockade": blockade, "start": start,
            "aufklaerung": aufklaerung, "gebiet": gebiet, "cyber": cyber, "stromausfall": stromausfall, "protest": protest, "putsch": putsch,
            "wahl": wahl, "waffenruhe": einigung, "abkommen": einigung, "buendnis": buendnis, "pipeline": pipeline, "atom": atom,
            "katastrophe": katastrophe, "ausbreitung": ausbreitung, "abwurf": abwurf, "kurs": kurs, "figur": figur}
