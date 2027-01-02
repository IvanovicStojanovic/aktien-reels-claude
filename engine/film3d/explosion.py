"""Rauch- und Feuersimulation für Einschläge (eigener Löser, weil Mantaflow im bpy-Paket abstürzt).
Aufruf: python explosion.py ZIEL [Zellen] [Bilder]  -> ZIEL/0001.vdb … mit den Gittern density und flame."""
import os
import sys

import numpy as np
from scipy import fft, ndimage


def rechne(ziel, n=96, bilder=75, saat=4):
    import glob
    import bpy
    sys.path += glob.glob(os.path.join(bpy.utils.resource_path("LOCAL"), "python", "lib", "*", "site-packages"))
    import openvdb
    os.makedirs(ziel, exist_ok=True)
    nx, ny, nz = n, n, n
    rng = np.random.default_rng(saat)
    X, Y, Z = np.meshgrid(*(np.arange(k, dtype=np.float32) for k in (nx, ny, nz)), indexing="ij")
    mx, my = nx / 2, ny / 2
    V = np.zeros((3, nx, ny, nz), np.float32)
    rauch, hitze = np.zeros((nx, ny, nz), np.float32), np.zeros((nx, ny, nz), np.float32)
    kx, ky, kz = np.meshgrid(*(2 - 2 * np.cos(np.pi * np.arange(k) / k) for k in (nx, ny, nz)), indexing="ij")
    k2 = (kx + ky + kz).astype(np.float32)
    k2[0, 0, 0] = 1
    grob = lambda s: ndimage.gaussian_filter(rng.standard_normal((nx, ny, nz)).astype(np.float32), s)
    st = [grob(2.2) for _ in range(3)]
    st = [s / s.std() for s in st]
    strahlen = [(a + rng.uniform(-.3, .3), rng.uniform(.55, 1.35), rng.uniform(.6, 1.35)) for a in np.linspace(0, 4 * np.pi, 19)[:-1]] + [(1., 1.45, 1.5), (4., 1.25, 1.45)]
    A = [ndimage.gaussian_filter(rng.standard_normal((nx, ny, nz)).astype(np.float32), n * .035) for _ in range(3)]
    gA = [np.gradient(a / a.std()) for a in A]
    wirbel = np.stack([gA[2][1] - gA[1][2], gA[0][2] - gA[2][0], gA[1][0] - gA[0][1]])
    wirbel /= wirbel.std()
    sub = 2
    for b in range(bilder):
        for u in range(sub):
            t = (b + u / sub) / 30
            quelle = np.zeros((nx, ny, nz), np.float32)   # Ausdehnung der heißen Gase
            if t < .16:   # Zündung: Ballen schießen nach oben und außen, unten läuft ein Staubring
                for cx, cy, r, auf in ((0, 0, .115, 1), (.11, -.07, .08, .8), (-.12, .05, .08, .75), (.03, .12, .065, .9), (-.03, -.12, .06, 1)):
                    dx, dy, dz = X - mx - cx * n, Y - my - cy * n, Z - .05 * n
                    d = np.sqrt(dx * dx + dy * dy + dz * dz) / (r * n) + .28 * st[0]
                    q = np.clip(1.25 - d, 0, 1)
                    hitze = np.maximum(hitze, q * 1.5)
                    rauch = np.maximum(rauch, q * 1.1)
                    quelle += q * .55 * auf * (1 - t / .2)
                    k = q * n * .030 * auf
                    V[0] += k * (dx / (r * n)) * .34 * (1 + .5 * st[1]); V[1] += k * (dy / (r * n)) * .34 * (1 + .5 * st[2])
                    V[2] += k * .16 * (1 + .9 * st[0])
                for a, e, v in strahlen:   # Erdfontänen in alle Richtungen: aufgerissener Kranz statt Pilz
                    l = (.05 + 1.3 * t) * n
                    dx, dy, dz = X - mx - l * np.cos(a) * np.cos(e), Y - my - l * np.sin(a) * np.cos(e), Z - l * np.sin(e)
                    q = np.clip(1.3 - np.sqrt(dx * dx + dy * dy + dz * dz) / ((.03 + .012 * v) * n) - .45 * st[1], 0, 1)
                    rauch = np.maximum(rauch, q * 1.2)
                    hitze = np.maximum(hitze, q * (.9 if v > 1 else .25))
                    for i, c in enumerate((np.cos(a) * np.cos(e), np.sin(a) * np.cos(e), np.sin(e))):
                        V[i] += q * n * .045 * v * c
                rr = np.hypot(X - mx, Y - my)
                q = np.clip(1 - np.abs(rr - .2 * n) / (.07 * n), 0, 1) * (Z < .035 * n) * (1 + .5 * st[1])
                rauch = np.maximum(rauch, q * .7)
                V[0] += q * (X - mx) / (rr + 1) * n * .014; V[1] += q * (Y - my) / (rr + 1) * n * .014
            elif t < .8:   # Staub quillt am Boden nach
                rr = np.hypot(X - mx, Y - my)
                q = np.clip(1.2 - np.hypot(rr / (.2 * n), Z / (.06 * n)) + .4 * st[2], 0, 1) * (1 - t / .8)
                rauch = np.maximum(rauch, q * .8)
                V[2] += q * n * .004
            dt = 1.0 / sub
            V[2] += dt * (hitze * .10 - rauch * .016) * n / 96
            V += dt * wirbel * np.minimum(rauch * 2, 1) * n * .0045 * np.exp(-t * 1.6)
            # Wirbel zurückgeben, die das Gitter verschluckt
            g = [np.gradient(V[i]) for i in range(3)]
            w = np.stack([g[2][1] - g[1][2], g[0][2] - g[2][0], g[1][0] - g[0][1]])
            wb = np.sqrt((w ** 2).sum(0))
            gr = np.stack(np.gradient(wb))
            gr /= np.sqrt((gr ** 2).sum(0)) + 1e-4
            V += dt * .32 * np.cross(gr, w, axis=0) * np.minimum(rauch * 3, 1)
            V *= .955
            V[2, :, :, :1] = 0
            div = sum(np.gradient(V[i], axis=i) for i in range(3))
            div -= quelle
            V = .8 * V + .2 * np.stack([ndimage.uniform_filter(c, 3, mode='nearest') for c in V])   # gegen Schachbrettmuster
            p = fft.idctn(-fft.dctn(div, type=2, workers=4) / k2, type=2, workers=4)
            for i in range(3):
                V[i] -= np.gradient(p, axis=i)
            V = np.clip(V, -n * .09, n * .09)
            ort = [X - dt * V[0], Y - dt * V[1], Z - dt * V[2]]
            zieh = lambda f, o=1: ndimage.map_coordinates(f, ort, order=o, mode="constant" if f is not V[2] else "nearest")
            V = np.stack([ndimage.map_coordinates(V[i], ort, order=1, mode="nearest") for i in range(3)])
            rauch, alt = np.clip(zieh(rauch, 3), 0, 1.5), hitze
            hitze = np.clip(zieh(alt, 3), 0, 2)
            ab = .982 if t < .6 else .968
            rauch += hitze * (1 - ab) * 2.4
            hitze = np.maximum(hitze * ab - .003, 0)
            rauch *= .9975
        gd, gf = openvdb.FloatGrid(), openvdb.FloatGrid()
        gd.copyFromArray(np.where(rauch > .012, rauch, 0).astype(np.float32)); gd.name = "density"
        gf.copyFromArray(np.where(hitze > .02, hitze, 0).astype(np.float32)); gf.name = "flame"
        for q in (gd, gf):
            q.transform = openvdb.createLinearTransform([[1 / n, 0, 0, 0], [0, 1 / n, 0, 0], [0, 0, 1 / n, 0], [-.5, -.5, 0, 1]])
        openvdb.write(os.path.join(ziel, f"{b + 1:04d}.vdb"), grids=[gd, gf])


if __name__ == "__main__":
    rechne(sys.argv[1], *(int(a) for a in sys.argv[2:4]))
