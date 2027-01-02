"""Stil "geo" für Geopolitik: eine durchgehende Kamerafahrt über die Karte.

Die Karte verschwindet nie. Freigestellte Gebäude und Gegenstände wachsen aus den Ländern, Fotos springen aus ihrem Ort
heraus und wieder zurück, Lichtringe und Pfeile zeigen Zusammenhänge. Personen bleiben immer ein ganzes Foto.

Zusätzliche Felder je Satz (beats), alle freiwillig (sonst gelten cards, media, bg und value der Szene):
  "nur_karte": true                                                kein Foto, nur die Karte
  "ort":     {"land": "CN", "pfeil": "EU", "lon": .., "lat": ..}   sonst gilt der Ort der Szene oder des Satzes davor
  "foto":    {..., "person": true}                                 Fotokarte, Personen im Hochformat
  "objekt":  {"commons": "...", "lon": .., "lat": .., "groesse": 900,
             "himmel": true, "ausschnitt": [x0, y0, x1, y1]}      freigestellt auf der Karte; himmel für Gebäude vor freiem Himmel
  "schild":  {"text": "PEKING", "sub": "Regierung", "land": "CN"}
  "zahl":    "98 %"
  "einschlaege": [{"text": "Teheran", "lon": 51.4, "lat": 35.7, "von": [34.8, 31.5], "art": "rakete", "seite": "rechts"}]
             Grafik: Rakete oder Drohne fliegt zum Ort und schlägt ein, wenn der Name gesprochen wird. "art": "rakete",
             "ballistisch", "drohne", "explosion" (ohne Flugkörper: Anschlag, Unglück) oder "abfang" (Blitz in der Luft, kein Einschlag; bei Drohnen "abfang": true). Ohne "von" kommt sie aus dem All (Startort
             unbekannt). Nur Orte nehmen, die ein Fakt als getroffen oder angegriffen belegt, mit "fakt": <Nummer>.
  "animation": [{"art": "route", ...}]   Schiffe, Lieferungen, Zollmauern, Gipfel und mehr: engine/animation.py
"""
import functools
import json
import math
import os
import re

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import animation
import figuren
import globus as g
import satellit
from globus import H, W, WEISS, ease, einfuegen, feder, klemm, lage, lonlat, schatten, schrift, v3, weich, zwischen
from regie import Bild, kleintext, nachweis, setze, wort

FARBE = (255, 98, 84)     # Akzent der Reihe Geopolitik
LICHT = (255, 214, 130)   # warmes Licht für Ringe und Strahlen
FLUG = 1.0
TEXT_Y = 330


class Weltlage:
    def __init__(self, spec, beats, total, audio=None):
        self.total, self.sfx, self.welt = total, [(0.0, "tief")], None
        self.echt = globus_art() != "dunkel"
        if self.echt:
            self.welt = satellit.Welt()
        else:
            self.welt = g.Welt()
            self.welt.stufen = [abendlicht(t) for t in self.welt.stufen]
        zeiten = g.wortzeiten(beats, audio)
        quellen = [(sc, q) for sc in spec["scenes"] for q in ableiten(sc)]
        self.titel = spec["scenes"][0].get("titel") or "Weltlage"
        self.probe = str(spec.get("probe") or "")   # dauerhaft sichtbarer Hinweis bei Testvideos
        self.b, ort = [], None
        for i, (b, w, (sc, q)) in enumerate(zip(beats, zeiten, quellen)):
            o = g.Buehne._ort(q.get("ort") or sc.get("ort")) or ort or {"land": "EU", "pfeil": None, "punkt": None}
            ort = o
            e = {"von": b["start"], "bis": beats[i + 1]["start"] if i + 1 < len(beats) else total + 9, "w": w, "ort": o,
                 "sub": zeilen(w, 3 if sc["type"] == "question" else 2), "schild": q.get("schild"), "zahl": q.get("zahl"), "quelle": sc.get("source"),
                 "foto": None, "objekt": None, "wichtig": q["wichtig"], "frage": sc["type"] == "question"}
            if (q.get("objekt") or {}).get("file"):
                try:
                    e["objekt"] = Ding(q["objekt"], o)
                except ValueError as f:
                    print(f"Gegenstand {q['objekt']['file']}: {f}, wird als Fotokarte gezeigt")
                    e["foto"] = Karte(q["objekt"])
            elif (q.get("foto") or {}).get("file"):
                e["foto"] = Karte(q["foto"])
            e["nachweis"] = next((x.nachweis for x in (e["foto"], e["objekt"]) if x), "")
            e["lines"] = sc.get("lines") if e["frage"] else None
            e["treffer"] = self._treffer(q.get("einschlaege"), b, w, e["bis"])
            self.sfx += [(x["t"], "tief") for x in e["treffer"]]
            e["tempo"] = min(1.8, max(1, 3.0 / max(.5, b["dur"])))   # kurze Sätze: Animation läuft schneller, damit sie ganz zu sehen ist
            e["anim"] = [dict(x, _dauer=b["dur"] * e["tempo"]) for x in q.get("animation") or [] if not animation.pruefen(x)]
            if e["anim"] and any(x["art"] in ("mauer", "sperre") or x.get("stopp") for x in e["anim"]):
                self.sfx.append((b["start"] + (1.2 if i == 0 else .9), "tief"))
            self.sfx += [(b["start"] + (1.0 if i == 0 else .3) + v / e["tempo"], "tief") for x in e["anim"] for v in animation.szenen.stoesse(x)]
            # Kein Satz ohne Bewegung: Ohne eigene Animation läuft Licht um die Grenze des Landes.
            e["ruhig"] = [] if e["anim"] or e["treffer"] or o["pfeil"] or o["punkt"] else [{"art": "grenze", "land": o["land"]}]
            self.b.append(e)
            if i:
                self.sfx.append((e["von"] + .25, "plopp"))
        self.sz = [{"_ort": e["ort"]} for e in self.b]  # für globus.bilder: Flaggen vorab laden
        self.sz += [{"_ort": {"land": c, "pfeil": None}} for e in self.b for x in e["anim"] for c in animation.laender(x)]
        self._kamera()
        self.grenzen = [np.asarray(r, np.float64)[::1] for land in g.laender() for r in g.ringe(land)]
        self.grenzen = [(v3_viele(r), v3(*r.mean(0))) for r in self.grenzen if len(r) > 8]

    @staticmethod
    def _treffer(liste, b, w, bis):
        """Zeitpunkt je Einschlag: wenn der Ortsname gesprochen wird, sonst gleichmäßig über den Satz verteilt."""
        aus, n = [], len(liste or [])
        for i, x in enumerate(liste or []):
            name = str(x.get("text") or "").lower().split()
            t = next((z for z, wo in w if name and wo.lower().strip(".,;:!?") == name[0]), None)
            if t is None:
                t = b["start"] + 1.2 + (min(bis, b["start"] + b["dur"]) - b["start"] - 1.6) * i / max(1, n)
            t = max(t + .15, b["start"] + .9)
            aus.append(dict(x, t=t, flug=0 if x.get("art") == "explosion" else max(.8, min(FLUGZEIT.get(x.get("art", "rakete"), 1.5), t - b["start"] + .1))))
        return aus

    # ---- Kamera
    def _kamera(self):
        self.k = []
        for i, e in enumerate(self.b):
            o = e["ort"]
            lon, lat, gr = lage(o["land"])
            if e["anim"]:   # alles, was sich bewegt, ist im Bild; ein Foto steht dann klein darunter
                z = animation.einstellung(e["anim"], 640, 1020 if e["foto"] or e["objekt"] else 1340)
            elif o["pfeil"]:
                c = lage(o["pfeil"])
                A, B = v3(lon, lat), v3(c[0], c[1])
                weite = math.degrees(math.acos(max(-1.0, min(1.0, float(A @ B)))))
                lon, lat = lonlat(zwischen(A, B, .5))
                d = min(1.7, max(.25, 26.2 * (weite + (gr + c[2]) / 3) / 840))
                z = (lon, lat, d, 14, 900)
            else:
                d = min(.95, max(.10, gr * 26.2 / 760))
                if e["objekt"]:  # nah an den Gegenstand heran, er ist das Motiv
                    lon, lat, d = *e["objekt"].ort, min(.5, d * .7)
                elif o["punkt"]:
                    lon, lat, d = (lon + 2 * o["punkt"][0]) / 3, (lat + 2 * o["punkt"][1]) / 3, d * .8
                z = (lon, lat, d, 42 - 18 * min(1, d), 1190 if e["objekt"] else 640 if e["foto"] else 960)
            s = 1 if i % 2 else -1
            weg = s * (2 if e["objekt"] or e["anim"] else 5) * z[2]
            self.k.append((e["von"] - (FLUG * (.28 if self.b[i - 1]["anim"] or self.b[i - 1]["treffer"] else .45) if i else 0), (z[0] - weg / 2, *z[1:]),
                           (z[0] + weg / 2, z[1] + (.3 if e["anim"] else 1.5) * z[2], z[2] * (.95 if e["anim"] else .86), z[3] + 5, z[4])))

    def kamera(self, t):
        i = max(j for j, k in enumerate(self.k) if j == 0 or k[0] <= t)

        def ruhe(j, t):
            t0, a, b = self.k[j]
            t1 = self.k[j + 1][0] + FLUG if j + 1 < len(self.k) else self.total
            p = klemm((t - t0) / max(.1, t1 - t0))
            return [u + (v - u) * p for u, v in zip(a, b)]
        z = ruhe(i, t)
        if i == 0:  # Anflug aus dem All
            s = weich(t / 1.9)
            start = (z[0] - 38, z[1] - 14, 1.9, 4, 1420)
            z = [start[0] + (z[0] - start[0]) * s, start[1] + (z[1] - start[1]) * s,
                 math.exp(math.log(start[2]) * (1 - s) + math.log(z[2]) * s), start[3] + (z[3] - start[3]) * s,
                 start[4] + (z[4] - start[4]) * s]
        elif t - self.k[i][0] < FLUG:
            v, s = ruhe(i - 1, t), weich((t - self.k[i][0]) / FLUG)
            A, B = v3(*v[:2]), v3(*z[:2])
            w = math.acos(max(-1.0, min(1.0, float(A @ B))))
            lon, lat = lonlat(zwischen(A, B, s))
            hoch = math.sin(math.pi * s)
            z = [lon, lat, math.exp(math.log(v[2]) * (1 - s) + math.log(z[2]) * s) * (1 + min(1.6, w) * .6 * hoch),
                 (v[3] * (1 - s) + z[3] * s) * (1 - .4 * min(1, w) * hoch), v[4] * (1 - s) + z[4] * s]
        K = (satellit.Kamera if self.echt else g.Kamera)(z[0], z[1], min(z[2], 3.2), z[3], z[4])
        K.zug = t * .35
        return K

    # ---- Bild
    def bild(self, t):
        K, fl = self.kamera(t), {}
        i = max(j for j, e in enumerate(self.b) if j == 0 or e["von"] <= t)
        for j, e in enumerate(self.b):
            ab, ende = (.5 if j == 0 else e["von"] - .15), e["bis"] - .05
            al = klemm((t - ab) / .35) * (1 - klemm((t - ende) / .3))
            for land in (e["ort"]["land"], e["ort"]["pfeil"], *(c for x in e["anim"] for c in animation.laender(x))):
                if land and al > 0:
                    self.welt.flagge(land)
                    fl[land] = max(fl.get(land, 0), al)
        a = K.bild(self.welt, sorted(fl.items(), key=lambda x: x[0] != "EU"))
        a = animation.satelliten(self._linien(a, K), K, t)
        if t < 1.5:
            a = self._titel(a, K, t)
        for j in (i - 1, i):
            if j < 0:
                continue
            e = self.b[j]
            u, rest = t - e["von"], e["bis"] - t
            if rest < -.3:
                continue
            o = e["ort"]
            if o["pfeil"] and rest > 0 and not e["treffer"] and not e["anim"]:
                a = strahl(a, K, lage(o["land"])[:2], lage(o["pfeil"])[:2], u - .35, FARBE)
            ziel = o["punkt"] or lage(o["land"])[:2]
            if e["treffer"] and rest > -.25:
                a = einschlagen(a, K, e["treffer"], t, klemm((rest + .25) / .3))
            elif rest > 0 and not o["pfeil"] and not e["anim"] and (j or u > .6):
                a = ring(a, K, ziel, u - .2, lage(o["land"])[2])
            if e["anim"] or e["ruhig"]:
                a = animation.zeichnen(a, K, e["anim"] or e["ruhig"], (u - (.3 if j else 1.0)) * e["tempo"], klemm((rest + .25) / .3), t)
            if e["objekt"]:
                e["objekt"].zeichne(a, K, u - (.15 if j else 1.35), rest, self.k[j][1][2])
        for j in (i - 1, i):
            if j >= 0:
                self._davor(a, K, self.b[j], t)
        return self._text(a, self.b[i], t)

    def _davor(self, a, K, e, t):
        u, rest = t - e["von"] - (.1 if e["von"] else 1.5), e["bis"] - t
        k = ease(u / .35) * (1 - weich(1 - klemm((rest + .12) / .3)))
        if k <= .01:
            return
        ziel = e["ort"]["punkt"] or lage(e["ort"]["land"])[:2]
        x, y, _ = K.punkt(*ziel)
        x, y = min(max(x, -200), W + 200), min(max(y, 300), 1500)
        if e["foto"]:
            e["foto"].zeichne(a, (x, y), k, max(0, t - e["von"]), klein=bool(e["anim"]))
        if e["schild"]:
            unten = 1500 if e["foto"] else 1420
            beschriften(a, e["schild"], 70, unten, u - .2, klemm((rest - (.35 if e["objekt"] else 0)) / .2))
        if e["zahl"]:
            z = 300
            while schrift(z, 900, 92).getlength(e["zahl"]) > 900:
                z -= 6
            von = next((w[0] for w in e["w"] if any(c.isdigit() for c in w[1])), e["von"])
            p = (t - von) / .2
            if p > 0:
                f = schrift(z, 850, 95)
                setze(a, wort(e["zahl"], z, WEISS, None, 8), (W - f.getlength(e["zahl"])) / 2, 1130, z, 1.5 - .5 * ease(p), klemm(p * 3) * klemm(rest / .2))

    def _linien(self, a, K):
        """Feine Ländergrenzen auf der sichtbaren Halbkugel."""
        if K.d > 2.4:
            return a
        lay = np.zeros((H // 2, W // 2), np.uint8)
        blick, weit = K.P / np.linalg.norm(K.P), math.cos(min(1.3, .35 + K.d))
        P = K.P
        for q, mitte in self.grenzen:
            if mitte @ blick < weit - .25:
                continue
            r = q - P
            z = r @ K.z
            ok = (q @ P > 1.02) & (z > 0)
            if ok.sum() < 3:
                continue
            x = np.stack([W / 2 + K.f * (r @ K.x) / z, K.cy - K.f * (r @ K.y) / z], 1)
            x = np.where(ok[:, None], np.clip(x, -4000, 6000), np.nan)
            for teil in np.split(x, np.flatnonzero(~ok)):
                teil = teil[~np.isnan(teil[:, 0])]
                if len(teil) > 1:
                    cv2.polylines(lay, [(teil * 4).astype(np.int32)], False, 255, 1, cv2.LINE_AA, 3)
        s = (.42 * klemm((2.4 - K.d) / .6))
        m = cv2.cvtColor(cv2.resize(lay, (W, H), interpolation=cv2.INTER_LINEAR), cv2.COLOR_GRAY2RGB)
        return cv2.add(a, cv2.multiply(m, (.75 * s, .88 * s, s, 0), dtype=cv2.CV_8U))

    def _titel(self, a, K, t):
        """Riesiger Titel, vor dem die Erde aufgeht."""
        z = 270
        while schrift(z, 900, 92).getlength(self.titel) > 980:
            z -= 6
        im = Image.new("L", (W, H))
        d = ImageDraw.Draw(im)
        d.text((W / 2, 790 - 60 * weich(t / 1.5)), self.titel, font=schrift(z, 900, 92), fill=255, anchor="ms")
        yy, xx = np.mgrid[0:H // 2, 0:W // 2].astype(np.float32)
        dx, dy = (xx * 2 - W / 2) / K.f, -(yy * 2 - K.cy) / K.f
        D = [K.z[i] + dx * K.x[i] + dy * K.y[i] for i in range(3)]
        n = np.sqrt(sum(q * q for q in D))
        b = sum(D[i] * K.P[i] for i in range(3)) / n
        himmel = np.clip((np.sqrt(np.maximum(float(K.P @ K.P) - b * b, 0)) - 1) * 260, 0, 1)
        m = np.asarray(im).astype(np.float32) / 255 * cv2.resize(himmel, (W, H)) * (1 - klemm((t - 1.1) / .4))
        return (a * (1 - m[:, :, None]) + 255 * m[:, :, None]).astype(np.uint8)

    def _text(self, a, e, t):
        # oben etwas abdunkeln, damit die Untertitel immer lesbar sind
        a = cv2.multiply(a, rand_dunkel(), dtype=cv2.CV_8U)
        gr = [q for q in e["sub"] if q[0][0][0] - .06 <= t] or (e["sub"][:1] if t < .9 else [])
        if gr:
            z = 92
            f = schrift(z, 850, 95)
            sp = f.getlength(" ") + 4
            for n, zeile in enumerate(gr[-1]):
                x = (W - sum(f.getlength(w) for _, w in zeile) - sp * (len(zeile) - 1)) / 2
                for tw, w in zeile:
                    p = (t - tw + .06) / .16 if t > .9 or gr[-1] is not self.b[0]["sub"][0] or n else 1
                    hell = w.strip(".,;:!?").lower() in e["wichtig"]
                    if p > 0:
                        setze(a, wort(w, z, FARBE if hell else WEISS, None, 4), x, TEXT_Y + n * z * 1.12 + (1 - ease(p)) * 16, z, 1, ease(p))
                    x += f.getlength(w) + sp
        if self.probe:
            f = schrift(40, 850, 100)
            setze(a, wort(self.probe, 40, (255, 214, 10), None, 4, 850, 100), (W - f.getlength(self.probe)) / 2, 190, 40, 1, 1)
        q = list(e["lines"] or ([e["quelle"]] if e["quelle"] else [])) + ([e["nachweis"]] if e["nachweis"] else [])
        if q:
            im = kleintext(tuple(q), (226, 231, 242))
            einfuegen(a, im, (W - im.shape[1]) / 2, 1660 - im.shape[0])
        return a


# ----------------------------------------------------------------- Bausteine
def ableiten(sc):
    """Sätze einer Szene; was dort nicht eigens angegeben ist, kommt aus den üblichen Feldern der Szene."""
    da = lambda m: isinstance(m, dict) and m.get("resolved") and m.get("kind", "photo") == "photo"  # noqa: E731
    karten = [c for c in sc.get("cards") or [] if da(c.get("photo"))]
    bild = next((m for m in (sc.get("media"), sc.get("bg")) if da(m)), None)
    texte = " ".join(str(sc.get(k) or "") for k in ("text", "title", "label"))
    hell = {x.strip(".,;:!?").lower() for m in re.findall(r"\*([^*]+)\*", texte) for x in m.split()}
    aus, wert = [], sc.get("value") if sc["type"] == "bignumber" else None
    for i, b in enumerate(sc["beats"]):
        q = dict(b)
        for feld in ("foto", "objekt", "film"):
            if not (q.get(feld) or {}).get("file"):
                q.pop(feld, None)
        if q.get("foto") and q["foto"].get("wiki") and "person" not in q["foto"]:
            q["foto"] = dict(q["foto"], person=q["foto"]["wiki"] in " ".join(c.get("big", "") for c in sc.get("cards") or []))
        if not q.get("foto") and not q.get("objekt") and not q.get("zahl") and not q.get("einschlaege") and not q.get("animation") and not q.get("nur_karte"):
            if wert and i == 0:
                q["zahl"] = str(wert)
            elif karten:
                c = karten[min(i, len(karten) - 1)]
                q["foto"] = dict(c["photo"], person=True)
                fremd = q.get("film") and not q["film"].get("person") and q["film"].get("nur") != "grund"
                if not fremd:  # im Rahmen läuft etwas anderes, dann passt der Name nicht
                    q.setdefault("schild", {"text": c["big"], "sub": c.get("small", ""), "land": (sc.get("ort") or {}).get("land")})
            elif bild:
                q["foto"] = bild
        q["wichtig"] = hell | set(str(b.get("wichtig") or "").lower().split()) | \
            {w.strip(".,;:!?").lower() for w in b["say"].split() if any(z.isdigit() for z in w)}
        aus.append(q)
    return aus


def globus_art():
    with open(os.path.join(g.HERE, "..", "config.json"), encoding="utf-8") as f:
        return json.load(f).get("globus", "realistisch")


def abendlicht(t):
    """Karte dunkler, kühler und etwas entsättigt, damit Flaggen und Gegenstände leuchten."""
    grau = cv2.cvtColor(cv2.cvtColor(t, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
    m = cv2.addWeighted(t, .62, grau, .38, 0)
    x = np.arange(256)
    tab = np.stack([np.clip(x * f + c, 0, 255) for f, c in ((.60, 0), (.72, 4), (.80, 12))], 1).astype(np.uint8)
    return cv2.LUT(m, tab.reshape(1, 256, 3))


def v3_viele(r):
    a, b = np.radians(r[:, 0]), np.radians(r[:, 1])
    return np.stack([np.cos(b) * np.cos(a), np.cos(b) * np.sin(a), np.sin(b)], 1)


@functools.lru_cache(None)
def rand_dunkel():
    z = np.interp(np.arange(H), [0, 180, 420, 620, 1450, 1700, H], [.35, .5, .72, 1, 1, .6, .4]).astype(np.float32)
    return np.repeat(np.repeat(z[:, None], W, 1)[:, :, None], 3, 2)


def zeilen(woerter, hoechstens=2):
    """Untertitel in Blöcke mit wenigen Zeilen teilen."""
    f, bl, z = schrift(92, 850, 95), [], [[]]
    for i, w in enumerate(woerter):
        if z[-1] and f.getlength(" ".join(q[1] for q in z[-1] + [w])) > 860:
            z.append([])
            if len(z) > hoechstens:
                bl.append(z[:-1])
                z = [[]]
        z[-1].append(w)
        if w[1][-1] in ".,:?!" and sum(map(len, z)) >= 3 and i < len(woerter) - 1:
            bl.append(z)
            z = [[]]
    return bl + ([z] if z[0] else [])


def ring(a, K, ort, u, groesse):
    """Lichtringe, die sich vom Ort aus über die Erdoberfläche ausbreiten."""
    if u <= 0 or u > 3.2:
        return a
    M = v3(*ort)
    q = np.cross(M, [0, 0, 1.0])
    q /= np.linalg.norm(q)
    r = np.cross(M, q)
    w = np.linspace(0, 2 * math.pi, 73)
    lay = np.zeros((H // 2, W // 2), np.uint8)
    for n in range(2):
        p = (u - n * .35) / 1.5
        if not 0 < p < 1:
            continue
        rad = math.radians(groesse * .9) * ease(p)
        X = math.cos(rad) * M + math.sin(rad) * (np.cos(w)[:, None] * q + np.sin(w)[:, None] * r)
        d = X - K.P
        z = d @ K.z
        if z.min() <= .01 or (X @ K.P < 1.0).any():
            continue
        x = np.stack([W / 2 + K.f * (d @ K.x) / z, K.cy - K.f * (d @ K.y) / z], 1)
        cv2.polylines(lay, [np.clip(x * 4, -20000, 20000).astype(np.int32)], True, int(255 * (1 - p)), 4 if n == 0 else 2, cv2.LINE_AA, 3)
    return leuchten(a, lay, LICHT)


def leuchten(a, lay, farbe):
    """Maske in halber Auflösung als Licht mit Schein auftragen."""
    klein = cv2.GaussianBlur(cv2.resize(lay, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA), (0, 0), 3)
    m = cv2.addWeighted(cv2.resize(lay, (W, H)), 1, cv2.resize(klein, (W, H)), 1.6, 0)
    return cv2.add(a, cv2.multiply(cv2.cvtColor(m, cv2.COLOR_GRAY2RGB), tuple(c / 255 for c in farbe) + (0,), dtype=cv2.CV_8U))


def strahl(a, K, p, q, u, farbe):
    """Leuchtende Bahn mit laufenden Lichtpunkten von Land zu Land."""
    A, B = v3(*p), v3(*q)
    weite = math.acos(max(-1.0, min(1.0, float(A @ B))))
    s = ease(u / .8)
    if s <= .02:
        return a
    P = []
    for i in range(int(80 * s) + 1):
        x = K.punkt(*lonlat(zwischen(A, B, i / 80)), min(.16, weite * .16) * math.sin(math.pi * i / 80))
        if x[2] and abs(x[0]) < 5000 and abs(x[1]) < 5000:
            P.append(x[:2])
    if len(P) < 4:
        return a
    P = np.array(P)
    lay = np.zeros((H // 2, W // 2), np.uint8)
    cv2.polylines(lay, [np.int32(P * 4)], False, 190, 5, cv2.LINE_AA, 3)
    a = leuchten(a, lay, farbe)
    punkte = np.zeros((H // 2, W // 2), np.uint8)
    for n in range(4):
        k = int(((u * .55 + n / 4) % 1) * (len(P) - 1))
        cv2.circle(punkte, tuple(np.int32(P[k] * 4).tolist()), 7 * 8, 255, -1, cv2.LINE_AA, 3)
    return leuchten(a, punkte, (255, 240, 220))


FLUGZEIT = {"rakete": 1.5, "ballistisch": 1.5, "abfang": 1.5, "drohne": 2.6, "explosion": 0.0}   # Sekunden in der Luft, kürzer, wenn der Ort früh im Satz kommt


def einschlagen(a, K, treffer, t, al):
    """Raketen und Drohnen mit Leuchtspur; am Ziel Blitz, Druckwelle und Explosion, danach Feuer und Rauch am Ort."""
    spur, blitz = np.zeros((H // 2, W // 2), np.uint8), np.zeros((H // 2, W // 2), np.uint8)
    koepfe, namen, feuer = [], [], []
    gr = max(170, min(250, 275 - 50 * K.d)) * (1 if len(treffer) < 4 else .82)
    for n, x in enumerate(treffer):
        ziel, art = (float(x["lon"]), float(x["lat"])), x.get("art", "rakete")
        ab = art == "abfang" or bool(x.get("abfang"))
        dauer, luft = x["flug"], .07 * min(1, K.d) if ab else 0
        u = t - x["t"]
        if u < -dauer:
            continue
        if dauer > 0:
            B = v3(*ziel)
            if x.get("von"):
                A = v3(*x["von"])
                bogen = min(.2 if art == "ballistisch" else .14, math.acos(max(-1.0, min(1.0, float(A @ B)))) * {"drohne": .10, "ballistisch": .5}.get(art, .30))
            else:  # Startort unbekannt: schräg von oben
                A, bogen = v3(ziel[0] - 5 + 2 * (n % 3), ziel[1] + 5), 0

            def ort(p):
                hoch = bogen * math.sin(math.pi * p) if x.get("von") else .22 * (1 - p)
                return K.punkt(*lonlat(zwischen(A, B, p)), hoch + luft * p)
            p = klemm(1 + u / dauer)
            ende = klemm(1 - u / .9) if u > 0 else 1   # Spur verglüht nach dem Einschlag
            if ende > 0:
                L = [ort(max(0, p - .55) + min(p, .55) * k / 24) for k in range(25)]
                for k in range(24):
                    if L[k][2] and L[k + 1][2]:
                        cv2.line(spur, *[tuple(np.int32(np.clip(np.array(q[:2]) * 4, -20000, 20000)).tolist()) for q in L[k:k + 2]],
                                 int(230 * (k + 1) / 24 * ende * al), 2 + k // 6, cv2.LINE_AA, 3)
            if u < 0:
                h, v = ort(p), ort(max(0, p - .04))
                if h[2]:
                    b = K.punkt(*lonlat(zwischen(A, B, p)))
                    koepfe.append((h[:2], math.degrees(math.atan2(h[1] - v[1], h[0] - v[0])), "rakete" if art == "abfang" else art, b[:2], klemm((u + dauer) / .15)))
                    cv2.circle(blitz, tuple(np.int32(np.array(v[:2]) * 4).tolist()), int((7 + 2 * math.sin(t * 50)) * 8), int(235 * al), -1, cv2.LINE_AA, 3)
                    if ab and p > .5:   # Abfangrakete steigt vom Boden entgegen
                        z, e, q = np.array(K.punkt(*ziel)[:2]), np.array(K.punkt(*ziel, luft)[:2]), (p - .5) * 2
                        s0 = z + (110, 60)
                        koepfe.append((s0 + (e - s0) * q, math.degrees(math.atan2(*(e - s0)[::-1])), "abfangrakete", s0 + (z - s0) * q, 1))
                continue
        q = K.punkt(*ziel, luft)
        if not q[2]:
            continue
        m = tuple(np.int32(np.array(q[:2]) * 4).tolist())
        hell = math.exp(-u * 7)
        cv2.circle(blitz, m, int((24 + 90 * ease(u / .15)) * 8 * hell), int(255 * hell * al), -1, cv2.LINE_AA, 3)
        if not ab:
            a = ring(a, K, ziel, u * 1.3, 4.5)
        boden = K.punkt(*ziel)   # Name und Punkt stehen am Ort auf der Karte, nicht beim Blitz in der Luft
        if ab and x.get("text"):
            cv2.circle(blitz, tuple(np.int32(np.array(boden[:2]) * 4).tolist()), int((7 + 1.5 * math.sin(t * 6 + n)) * 8), int(235 * al), -1, cv2.LINE_AA, 3)
        feuer.append((q[:2], u, ab, n))
        namen.append((x, boden, u))
    a = leuchten(leuchten(a, spur, (255, 150, 70)), blitz, (255, 190, 120))
    for q, u, ab, n in sorted(feuer, key=lambda f: f[0][1]):
        if ab:
            figuren.effekt(a, "luftexplosion", q, gr * 1.25, u / 1.3, al, n % 2 == 1)
            continue
        rest = klemm((u - .9) / .7) * al
        figuren.rauch(a, (q[0], q[1] - 6), gr * 1.5, u, rest * .92, n)
        figuren.feuer(a, q, gr * .42, u, rest, n)
        figuren.effekt(a, "explosion", q, gr * 1.75, u / 1.7, al, n % 2 == 1)
    for q, w, art, b, k in koepfe:
        figuren.setze(a, art, q, gr * .72 * figuren.GROESSE.get(art, 1) / .8, w, al * k, (b[0], b[1]))
    for x, q, u in namen:
        if x.get("text"):
            f = schrift(48, 850, 100)
            dx = -44 - f.getlength(x["text"]) if x.get("seite") == "links" else 44
            px = min(max(q[0] + dx, 30), W - 30 - f.getlength(x["text"]))
            setze(a, wort(x["text"], 48, WEISS, None, 4, 850, 100), px, q[1] + (-34 if x.get("seite") == "oben" else 22), 48, 1, ease(u / .25) * al)
    return a


def beschriften(a, s, x, y, u, al):
    """Flagge, Name in Versalien, kleine Zeile darunter. Ohne Kasten."""
    if u <= 0 or al <= 0:
        return
    dx, q = (1 - ease(u / .35)) * -60, klemm(u / .15) * al
    fl = g.flaggenbild(s["land"]) if s.get("land") else None
    if fl is not None:
        b = cv2.resize(fl, (84, 56), interpolation=cv2.INTER_AREA)
        cv2.rectangle(b, (0, 0), (83, 55), (255, 255, 255), 3)
        einfuegen(a, np.dstack([b, np.full((56, 84), 255, np.uint8)]), x + dx, y - 50, q)
        dx += 106
    z = 58
    while schrift(z, 850, 105).getlength(s["text"].upper()) > 860 and z > 34:
        z -= 2
    setze(a, wort(s["text"].upper(), z, WEISS, None, 4, 850, 105), x + dx, y, z, 1, q)
    if s.get("sub"):
        setze(a, wort(s["sub"], 40, (222, 228, 240), None, 3, 600, 100), x + dx, y + 52, 40, 1, q * klemm((u - .12) / .2))


class Karte:
    """Breites Foto, das aus seinem Ort auf der Karte herausspringt und wieder zurück."""
    B, H = 960, 600

    def __init__(self, m):
        person = bool(m.get("person"))
        if person:  # Hochformat, damit das Gesicht ganz und nicht zu nah ist
            self.B, self.H = 700, 780
        self.b = Bild(m, person)
        self.nachweis = self.b.nachweis
        im = Image.fromarray(self.b.im)
        # Bei Hochformaten bleibt der Kopf ganz im Bild.
        s = max(self.B * 1.12 / im.width, self.H * 1.12 / im.height)
        im = im.resize((int(im.width * s + 1), int(im.height * s + 1)), Image.LANCZOS)
        y = min(max(self.b.fok[1] * im.height - self.H * (.46 if person else .5), 0), im.height - self.H * 1.12)
        x = min(max(self.b.fok[0] * im.width - self.B * .56, 0), im.width - self.B * 1.12)
        self.im = np.asarray(im)[int(y):int(y + self.H * 1.12), int(x):int(x + self.B * 1.12)]
        m = Image.new("L", (self.B * 2, self.H * 2))
        ImageDraw.Draw(m).rounded_rectangle((0, 0, self.B * 2 - 1, self.H * 2 - 1), 68, fill=255)
        self.maske = np.asarray(m.resize((self.B, self.H), Image.LANCZOS))
        sch = Image.new("RGBA", (self.B + 120, self.H + 120))
        ImageDraw.Draw(sch).rounded_rectangle((60, 78, self.B + 60, self.H + 78), 40, fill=(0, 0, 0, 170))
        self.schatten = np.asarray(sch.filter(ImageFilter.GaussianBlur(24)))

    def zeichne(self, a, ort, k, u, klein=False):
        p = min(1, u / 5)
        s = 1 / 1.12 + .10 * p
        h, w = self.im.shape[:2]
        M = np.float32([[s, 0, self.B / 2 - w * s / 2 - 14 * p], [0, s, self.H / 2 - h * s / 2]])
        f = np.dstack([cv2.warpAffine(self.im, M, (self.B, self.H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), self.maske])
        voll, zx, zy = 1, W / 2, 1420 - self.H / 2
        if klein:   # rechts unten, damit die Animation darüber frei bleibt
            voll = .54 if self.H > self.B else .6
            zx, zy = W - 50 - self.B * voll / 2, 1450 - self.H * voll / 2
        x, y, gr = ort[0] + (zx - ort[0]) * k, ort[1] + (zy - ort[1]) * k, (.06 + .94 * k) * voll
        for im, dy in ((self.schatten, 0), (f, 0)):
            if gr < .995:
                im = cv2.resize(im, None, fx=gr, fy=gr, interpolation=cv2.INTER_AREA)
            einfuegen(a, im, x - im.shape[1] / 2, y - im.shape[0] / 2 + dy, klemm(k * 4))


def ohne_himmel(im):
    """Maske für Gebäude vor freiem Himmel: Alles, was vom oberen Rand her wie Himmel aussieht, fällt weg."""
    k = im.copy()
    k.thumbnail((1000, 1000), Image.LANCZOS)
    a = np.asarray(k)
    h, w = a.shape[:2]
    m = np.full((h, w), cv2.GC_PR_FGD, np.uint8)
    hsv = cv2.cvtColor(a, cv2.COLOR_RGB2HSV)
    blau = (hsv[:, :, 0] > 88) & (hsv[:, :, 0] < 128) & (hsv[:, :, 1] > 60) & (hsv[:, :, 2] > 90)
    m[blau] = cv2.GC_PR_BGD
    m[: int(h * .04)] = cv2.GC_BGD
    m[int(h * .93):] = cv2.GC_FGD
    cv2.grabCut(cv2.cvtColor(a, cv2.COLOR_RGB2BGR), m, None, np.zeros((1, 65)), np.zeros((1, 65)), 6, cv2.GC_INIT_WITH_MASK)
    vorn = np.isin(m, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8)
    # Blaues mitten im Gebäude (Fahnen, Fenster) gehört nicht zum Himmel.
    _, hinten = cv2.connectedComponents(1 - vorn)
    vorn = (~np.isin(hinten, np.unique(hinten[0][hinten[0] > 0]))).astype(np.uint8)
    n, teile, werte, _ = cv2.connectedComponentsWithStats(vorn)
    gross = 1 + int(np.argmax(werte[1:, cv2.CC_STAT_AREA])) if n > 1 else 0
    return cv2.GaussianBlur((teile == gross).astype(np.float32), (0, 0), .8)


class Ding:
    """Freigestelltes Gebäude oder freigestellter Gegenstand, der auf der Karte steht."""

    def __init__(self, m, ort):
        import titelbild
        im = Image.open(m["file"]).convert("RGB")
        if m.get("ausschnitt"):
            x0, y0, x1, y1 = m["ausschnitt"]
            im = im.crop((int(x0 * im.width), int(y0 * im.height), int(x1 * im.width), int(y1 * im.height)))
        im.thumbnail((2400, 2400), Image.LANCZOS)
        m_ = ohne_himmel(im) if m.get("himmel") else titelbild.maske(im)
        halb, voll = float(((m_ > .1) & (m_ < .9)).mean()), float((m_ >= .9).mean())
        if not .05 < voll < .92 or halb > .1:
            raise ValueError(f"nicht sauber freigestellt (Motiv {voll:.0%}, unsicher {halb:.0%})")
        m_ = np.clip((m_ - .35) / .4, 0, 1)
        frei = titelbild._mit_maske(im, Image.fromarray((m_ * 255).astype(np.uint8)).resize(im.size, Image.LANCZOS))
        self.b = int(m.get("groesse") or 900)
        s = min(self.b / frei.width, 700 / frei.height)
        frei = frei.resize((int(frei.width * s * 1.15), int(frei.height * s * 1.15)), Image.LANCZOS)
        self.im = np.asarray(schatten(frei, 14, .55, 8))
        self.ort = (float(m["lon"]), float(m["lat"])) if m.get("lon") is not None else ort["punkt"] or lage(ort["land"])[:2]
        self.nachweis = nachweis(m)

    def zeichne(self, a, K, u, rest, d0):
        x, y, sicht = K.punkt(*self.ort)
        k = feder(u / .45) * (1 - weich(1 - klemm((rest + .1) / .25)))
        if not sicht or k <= .03 or u <= 0:
            return
        gr = k * min(1.15, d0 / max(.02, K.d)) / 1.15   # bleibt an der Karte, wenn die Kamera wegfliegt
        im = cv2.resize(self.im, None, fx=gr, fy=gr, interpolation=cv2.INTER_AREA)
        h, w = im.shape[:2]
        # weicher Schatten auf dem Boden
        sch = np.zeros((90, 240, 4), np.uint8)
        cv2.ellipse(sch, (120, 45), (92, 20), 0, 0, 360, (0, 0, 0, 255), -1)
        sch = cv2.GaussianBlur(sch, (0, 0), 9)
        sch = cv2.resize(sch, (int(w * 1.25), max(4, int(h * .28))))
        einfuegen(a, sch, x - sch.shape[1] / 2, y - sch.shape[0] * .5, .8)
        einfuegen(a, im, x - w / 2, y - h * .955)
