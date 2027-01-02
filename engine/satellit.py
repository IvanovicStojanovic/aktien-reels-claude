"""Realistischer Globus für den Stil "geo" (Ivan, 02.01.2027): Satellitenfarben, Sonne von links, Nachtseite mit Stadtlichtern,
ziehende Wolken und Glanz auf dem Meer. Abschalten: config.json "globus": "dunkel".

Bilder in assets/globus/satellit/: NASA Blue Marble und Black Marble (gemeinfrei) aus dem Paket three-globe (MIT), feines Relief aus erde.jpg.
"""
import math
import os

import cv2
import numpy as np

import globus as g
from globus import H, W, klemm, lonlat

ORDNER = os.path.join(g.ASSETS, "globus", "satellit")


def _lies(n, grau=False):
    b = cv2.imread(os.path.join(ORDNER, n), 0 if grau else 1)
    return b if grau else cv2.cvtColor(b, cv2.COLOR_BGR2RGB)


class Welt(g.Welt):
    def __init__(self):
        super().__init__()
        t = _lies("tag.jpg")
        t = cv2.LUT(t, (255 * (np.arange(256) / 255) ** .86).astype(np.uint8))   # dunkle Wälder heller, damit sich Panzer und Soldaten abheben
        self.stufen = [t]
        for _ in range(2):
            t = cv2.resize(t, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
            self.stufen.append(t)
        nacht = _lies("nacht.jpg").astype(np.float32)
        hell = np.clip(nacht.min(2) * 1.5 - 42, 0, 255)
        self.nacht = hell.astype(np.uint8)
        self.wolken, self.meer = _lies("wolken.jpg", True), _lies("meer.png", True)


def _kugel(bild, lon, lat, art=cv2.INTER_LINEAR):
    """Weltbild (Länge -180..180) an den Stellen lon, lat auslesen, ohne Naht."""
    h, w = bild.shape[:2]
    u = ((lon + 180) % 360) / 360 * w - .5
    b = np.concatenate([bild, bild[:, :2]], 1)
    return cv2.remap(b, np.maximum(u, 0).astype(np.float32), ((90 - lat) / 180 * h - .5).astype(np.float32), art, borderMode=cv2.BORDER_REPLICATE).astype(np.float32) / 255


class Kamera(g.Kamera):
    zug = 0.0   # wie weit die Wolken gezogen sind, in Grad

    def bild(self, welt, flaggen=()):
        yy, xx = np.mgrid[0:H // 2, 0:W // 2].astype(np.float32)
        dx, dy = (xx * 2 + .5 - W / 2) / self.f, -(yy * 2 + .5 - self.cy) / self.f
        D = [self.z[i] + dx * self.x[i] + dy * self.y[i] for i in range(3)]
        n = np.sqrt(D[0] ** 2 + D[1] ** 2 + D[2] ** 2)
        D, P = [q / n for q in D], self.P
        b = D[0] * P[0] + D[1] * P[1] + D[2] * P[2]
        cc = float(P @ P) - 1
        disc = b * b - cc
        hit = (disc > 0) & (b < 0)
        t = -b - np.sqrt(np.maximum(disc, 0))
        X = [P[i] + t * D[i] for i in range(3)]
        lat = np.degrees(np.arcsin(np.clip(X[2], -1, 1)))
        lon0, _ = lonlat(P / np.linalg.norm(P))
        A = math.radians(lon0)
        rel = np.degrees(np.arctan2(-X[0] * math.sin(A) + X[1] * math.cos(A), X[0] * math.cos(A) + X[1] * math.sin(A)))

        def gross(m):
            return cv2.resize(m.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
        ppg = self.f * math.pi / 180 / max(.02, float(self.d))
        T = welt.stufen[0 if ppg > 24 else 1 if ppg > 12 else 2]
        th, tw = T.shape[:2]
        s = tw / 360
        lo, hi = (float(rel[hit].min()) - 1, float(rel[hit].max()) + 1) if hit.any() else (0, 1)
        la, lb = (float(lat[hit].min()) - 1, float(lat[hit].max()) + 1) if hit.any() else (0, 1)
        x0, x1 = int(math.floor((lo + lon0 + 180) * s)), int((hi + lon0 + 180) * s) + 2
        y0, y1 = max(0, int((90 - lb) * s)), min(th, int((90 - la) * s) + 2)
        x1 = min(x1, x0 + tw)
        q = x0 % tw
        S = T[y0:y1, q:q + x1 - x0] if q + x1 - x0 <= tw else np.concatenate([T[y0:y1, q:], T[y0:y1, :x1 - x0 - (tw - q)]], 1)
        rel_, lat_ = gross(np.where(hit, rel, 0)), gross(np.where(hit, lat, 0))
        img = cv2.remap(S, ((rel_ + lon0 + 180) * s - x0 - .5).astype(np.float32), ((90 - lat_) * s - y0 - .5).astype(np.float32),
                        cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
        lon = rel + lon0
        meer = np.clip((_kugel(welt.meer, lon, lat) - .3) * 2, 0, 1)
        M = gross(meer)[:, :, None]
        img = img * (1.18 - M * np.array([.62, .58, .48], np.float32))
        for land, al in flaggen:
            if al <= .01:
                continue
            olo, olb, k, o = welt.flagge_in(land, ppg)
            L = (rel_ + lon0 - olo + 540) % 360 - 180
            q = cv2.remap(o, (L * k - .5).astype(np.float32), ((olb - lat_) * k - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
            a = q[:, :, 3:].astype(np.float32) * (al * .84 / 255)
            img = img * (1 - a) + q[:, :, :3] * a
        # Sonne von links oben, rechts beginnt die Nacht
        Po = P / np.linalg.norm(P)
        sonne = Po * .60 - self.x * .70 + self.y * .34
        sonne /= np.linalg.norm(sonne)
        lam = sum(sonne[i] * X[i] for i in range(3))
        tag = np.clip((lam + .10) / .36, 0, 1)
        tag = tag * tag * (3 - 2 * tag)
        licht = .035 + tag * (.50 + .78 * np.clip(lam, 0, 1))
        cosi = -(D[0] * X[0] + D[1] * X[1] + D[2] * X[2])
        img *= gross(np.where(hit, licht, 0))[:, :, None]
        # Dämmerung rötlich
        daemm = np.exp(-((lam - .06) / .09) ** 2) * hit
        img *= 1 + gross(daemm)[:, :, None] * np.array([.35, .02, -.18], np.float32)
        staedte = _kugel(welt.nacht, lon, lat) * (1 - tag) * hit
        gl_ = cv2.GaussianBlur(staedte.astype(np.float32), (0, 0), 2.5)
        img += gross(staedte * 1.5 + gl_ * .9)[:, :, None] * np.array([255, 190, 110], np.float32)
        # Spiegelung der Sonne auf dem Meer
        R = [2 * lam * X[i] - sonne[i] for i in range(3)]
        sp = np.clip(-(R[0] * D[0] + R[1] * D[1] + R[2] * D[2]), 0, 1)
        glanz = (sp ** 60 * .55 + sp ** 12 * .16) * (.25 + .75 * klemm((self.d - .4) / .8)) * meer * tag * hit
        img += gross(glanz)[:, :, None] * np.array([255, 236, 205], np.float32)
        # Wolken mit Schatten, ziehen langsam; aus der Nähe lichten sie sich
        dicht = .92 * klemm((self.d - .22) / .7)
        if dicht > .02:
            zug = self.zug
            w = np.clip(_kugel(welt.wolken, lon + zug, lat) * 1.15 - .12, 0, 1)
            sch = np.clip(_kugel(welt.wolken, lon + zug - .55, lat + .35) * 1.15 - .12, 0, 1)
            img *= 1 - gross(sch * hit)[:, :, None] * .42 * dicht
            k = gross(w * hit)[:, :, None] * dicht * .82
            img = img * (1 - k) + np.array([250, 251, 255], np.float32) * gross(np.clip(licht * .98, 0, 1))[:, :, None] * k
        # Lufthülle: dünn, auf der Sonnenseite hell
        dunst = gross(np.where(hit, np.clip(1 - cosi * 1.5, 0, 1) ** 3 * (.12 + .88 * tag), 0))[:, :, None]
        blau = np.array([112, 170, 255], np.float32)
        img = img * (1 - .6 * dunst) + blau * .78 * dunst
        nb = np.sqrt(np.maximum(float(P @ P) - b * b, 0))
        m = gross(np.clip((1 - nb) * self.f / max(.2, float(np.linalg.norm(P))) / 2 + .5, 0, 1) * (b < 0))[:, :, None]
        N = [P[i] - b * D[i] for i in range(3)]
        rand = np.clip(sum(N[i] * sonne[i] for i in range(3)) / np.maximum(nb, 1e-3) + .35, .05, 1)
        gl = np.exp(-np.maximum(nb - 1, 0) / (.007 + .02 * min(1, self.d))) * np.clip(-b / max(.05, .5 * math.sqrt(max(cc, 1e-4))), 0, 1) * rand
        img = img * m + (welt.sterne.astype(np.float32) * 1.2 + blau * gross(gl)[:, :, None] * .85) * (1 - m)
        return np.clip(img, 0, 255).astype(np.uint8)
