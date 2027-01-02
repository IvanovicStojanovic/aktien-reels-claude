"""Filmszene: Kampfflugzeug über dem Gebirge, Schacht öffnet sich, zwei Bomben fallen, Einschlag im Tal.
Aufruf: python jet_abwurf.py TEIL ZIEL [von bis [schritt]] [--breite 720] [--proben 24]
TEIL = vorbei | abwurf | fall | einschlag. Einmal rechnen, als Film in assets/filme3d ablegen."""
import argparse
import math
import os
import random
import sys

import bpy
from mathutils import Euler, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import modelle  # noqa: E402
import natur  # noqa: E402
import szene_teile as st  # noqa: E402

LAENGE = {"vorbei": 78, "abwurf": 81, "fall": 42, "einschlag": 78}   # Bilder bei 30 je Sekunde
TEMPO = 215.0


def weich(x, a, b):
    u = min(max((x - a) / (b - a), 0), 1)
    return u * u * (3 - 2 * u)


def bahn(punkte, t):
    """Glatte Bahn durch (Zeit, Vektor)."""
    i = max(0, min(len(punkte) - 2, sum(p[0] <= t for p in punkte) - 1))
    q = [Vector(punkte[max(0, min(len(punkte) - 1, k))][1]) for k in (i - 1, i, i + 1, i + 2)]
    u = (t - punkte[i][0]) / (punkte[i + 1][0] - punkte[i][0])
    a, b, c, d = q
    return .5 * (2 * b + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u * u + (3 * b - a - 3 * c + d) * u ** 3)


def wackeln(t, s=0):
    return Vector([sum(math.sin(t * f * (1 + .13 * k) + k * 2.1 + s) / (j + 1) for j, f in enumerate((5.3, 11.7, 23.1))) for k in range(3)])


def main():
    a = argparse.ArgumentParser()
    a.add_argument("teil"); a.add_argument("ziel"); a.add_argument("bild", nargs="*", type=int)
    a.add_argument("--breite", type=int, default=720); a.add_argument("--proben", type=int, default=24)
    a.add_argument("--wolken", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "film3d")); a.add_argument("--explosion", default="/tmp/explosion")
    a = a.parse_args()
    os.makedirs(a.ziel, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    c = s.cycles
    c.samples, c.use_denoising, c.max_bounces, c.transparent_max_bounces, c.volume_bounces = a.proben, True, 5, 24, 2
    c.sample_clamp_indirect = 4
    s.render.use_persistent_data = True
    s.render.resolution_x, s.render.resolution_y = a.breite, a.breite * 16 // 9
    s.render.fps, s.render.use_motion_blur, s.render.motion_blur_shutter = 30, True, .5
    s.render.image_settings.file_format = "JPEG"
    s.render.image_settings.quality = 97
    s.view_settings.look = "AgX - Medium High Contrast"
    ka = bpy.data.cameras.new("kamera")
    k = bpy.data.objects.new("kamera", ka)
    s.collection.objects.link(k)
    s.camera = k
    ka.clip_end, ka.clip_start = 80000, .3
    ka.dof.use_dof = True
    n = LAENGE[a.teil]
    TEILE[a.teil](s, k, ka, n, a)
    for ak in bpy.data.actions:   # gleichmäßig zwischen den Bildern, sonst schwingt die Bewegungsunschärfe
        for la in ak.layers:
            for stf in la.strips:
                for bag in stf.channelbags:
                    for fc in bag.fcurves:
                        for kp in fc.keyframe_points:
                            kp.interpolation = "LINEAR"
    von, bis, schritt = (a.bild + [1, n, 1][len(a.bild):])[:3]
    for b in range(von, min(bis, n) + 1, schritt):
        ziel = os.path.join(a.ziel, f"{b:04d}.jpg")
        if os.path.exists(ziel):
            continue
        if a.teil == "einschlag":
            bild_einschlag(s, b, a)
        s.frame_set(b)
        s.render.filepath = ziel
        bpy.ops.render.render(write_still=True)
        print("BILD", a.teil, b, flush=True)


def setze(o, b, ort=None, dreh=None):
    if ort is not None:
        o.location = ort
        o.keyframe_insert("location", frame=b)
    if dreh is not None:
        q = dreh.to_quaternion() if isinstance(dreh, Euler) else dreh.copy()
        if o.rotation_mode == "QUATERNION" and o.rotation_quaternion.dot(q) < 0:
            q.negate()
        o.rotation_mode = "QUATERNION"
        o.rotation_quaternion = q
        o.keyframe_insert("rotation_quaternion", frame=b)


def blick(von, nach, rolle=0.0):
    q = (Vector(nach) - Vector(von)).to_track_quat("-Z", "Y")
    return q @ Euler((0, 0, rolle)).to_quaternion()


def wolkenfeld(a, s, hoehe, saat, zahl=88):
    r = random.Random(saat)
    orte = []
    while len(orte) < zahl:
        x, y = r.uniform(-500, 9000), r.uniform(-4200, 4200)
        nah = abs(y) < 420
        z = hoehe + (r.uniform(-620, -260) if nah else r.uniform(-560, -60))
        b = r.uniform(420, 1100)
        orte.append((x, y, z, b))
        for _ in range(3):   # Nachbarn, damit Bänke entstehen und keine einzelnen Bällchen
            orte.append((x + r.uniform(-.5, .5) * b, y + r.uniform(-.7, .7) * b, z + r.uniform(-.1, .1) * b, b * r.uniform(.4, .8)))
    # dünne Fetzen, durch die das Flugzeug stößt
    orte += [(r.uniform(150, 1100), r.choice((-1, 1)) * r.uniform(25, 120), hoehe + r.uniform(-45, 25), r.uniform(70, 150)) for _ in range(9)]
    return st.wolken(a.wolken, orte, 1.25)


def luftszene(a, s, saat, streifen=True):
    natur.himmel(11, 70)
    natur.gelaende(saat=3)
    w, tore, _ = modelle.flugzeug()
    if streifen:
        st.wirbelschleppe(w, [(-2.3, 5.35, .06), (-2.3, -5.35, .06)])
    return w, tore, wolkenfeld(a, s, 3250, saat)


def flug(t, x0=0.0):
    """Ort und Lage des Flugzeugs: leichtes Rollen, etwas Auf und Ab."""
    p = Vector((x0 + TEMPO * t, 5 * math.sin(t * .9), 3250 + 1.2 * math.sin(t * 1.7)))
    return p, Euler((math.radians(13 * math.cos(t * 1.25) + .5 * math.sin(t * 9)), math.radians(-1.5 + .8 * math.sin(t * 1.9)), 0))


def vorbei(s, k, ka, n, a):
    w, _, wo = luftszene(a, s, 5)
    ka.lens = 30
    ka.dof.aperture_fstop = 1.2
    for b in range(0, n + 2):
        t = (b - 1) / 30
        p, r = flug(t)
        setze(w, b, p, r)
        u = bahn([(0, (27, 9, 1.0)), (.75, (17, 15, 2.8)), (1.45, (-1, 17.5, 4.6)), (2.1, (-17, 11.5, 4.9)), (2.7, (-21, 4, 4.4))], t)
        z = bahn([(0, (2, 0, .2)), (.75, (1, 0, 0)), (1.45, (0, 0, -.6)), (2.1, (3, 0, -.4)), (2.7, (9, 0, .2))], t)
        o = p + u + wackeln(t) * .05
        setze(k, b, o, blick(o, p + z, math.radians(-7 + 11 * weich(t, .2, 2.3))))
        ka.dof.focus_distance = (u - z).length
        ka.dof.keyframe_insert("focus_distance", frame=b)
        for q in wo:
            setze(q, b, None, blick(o, q.location))


def abwurf(s, k, ka, n, a):
    w, tore, wo = luftszene(a, s, 9, False)
    ka.lens = 27
    ka.dof.aperture_fstop = 1.4
    bo = [modelle.bombe(), modelle.bombe()]
    los, seite = (.95, 1.3), (.78, -.78)
    x0 = 900
    for b in range(0, n + 2):
        t = (b - 1) / 30
        p, r = flug(t + 1.9, x0)
        r.x *= .35
        setze(w, b, p, r)
        for o, se in tore:
            setze(o, b, None, Euler((se * math.radians(-97 * weich(t, .12, .75) + 2 * math.sin(t * 60) * weich(t, .5, .8)), 0, 0)))
        for o, l, y in zip(bo, los, seite):
            d = max(t - l, 0)
            # Ausstoß nach unten, dann freier Fall (gestaucht, damit sie im Bild bleiben) und Luftwiderstand nach hinten
            v = Vector((-.55 - 2.6 * d * d, y * (1 + .25 * d), -.62 - 3.2 * d - 3.3 * d * d))
            setze(o, b, p + (r.to_matrix() @ v if d == 0 else v), Euler((.5 * d, math.radians(14 * d * d + 3 * math.sin(d * 5)), 0)))
        u = bahn([(0, (-18, 9, -4.6)), (1.0, (-14.5, 7, -5.2)), (1.9, (-13, 5, -5.6)), (2.8, (-12.5, 3.5, -5.5))], t)
        m = max(0, min(1, (t - 1.15) / 1.5))
        ziel = Vector((-2.6, 0, -.9)).lerp(Vector((-4, .1, -16)), m * m * (3 - 2 * m))
        o = p + u + wackeln(t, 3) * .04
        setze(k, b, o, blick(o, p + ziel, math.radians(9 - 7 * weich(t, 0, 2.4))))
        ka.dof.focus_distance = (o - bo[0].location).length
        ka.dof.keyframe_insert("focus_distance", frame=b)
        for q in wo:
            setze(q, b, None, blick(o, q.location))


def fall(s, k, ka, n, a):
    natur.himmel(11, 70)
    natur.gelaende(saat=3)
    ka.lens = 24
    ka.dof.aperture_fstop = .9
    o = modelle.bombe()
    o2 = modelle.bombe()
    ri = Vector((math.cos(math.radians(-58)), 0, math.sin(math.radians(-58))))
    for b in range(0, n + 2):
        t = (b - 1) / 30
        p = Vector((-2500, 1200, 2950)) + ri * (420 * t + 260 * t * t)
        q = ri.to_track_quat("X", "Z") @ Euler((t * 1.5, .012 * math.sin(t * 13), .012 * math.cos(t * 11))).to_quaternion()
        setze(o, b, p, q)
        setze(o2, b, p + Vector((7.5 - t, -3.2, 5.5)), q)
        kp = p - ri * (4.3 - .9 * t) + Vector((.7, .6 - .5 * t, 1.25)) + wackeln(t, 7) * (.03 + .05 * t)
        setze(k, b, kp, blick(kp, p + ri * 9, math.radians(-16 + 26 * t)))
        ka.dof.focus_distance = (kp - p).length
        ka.dof.keyframe_insert("focus_distance", frame=b)


ZUENDUNG = (9, 21)   # Bild, in dem die beiden Bomben aufschlagen


SONNE = 70


def einschlag(s, k, ka, n, a):
    global EX, LI
    natur.himmel(20, SONNE)
    _, h = natur.gelaende(n=1900, km=9.0, hoch=1300, saat=3, lage=7 * 9 / 36, sicht=9000)
    N = h.shape[0]

    def boden(x, y):
        i, j = ((v / 9000 + .5) * (N - 1) for v in (x, y))
        return float(h[int(i), int(j)]) * 1300
    import numpy as np
    from scipy import ndimage
    # Talboden suchen: ruhig und tief; Kamera auf einer Höhe gegenüber mit freier Sicht
    sonne = Vector((math.sin(math.radians(SONNE)), math.cos(math.radians(SONNE)), math.tan(math.radians(20))))
    gl = ndimage.uniform_filter(np.hypot(*np.gradient(h)), 41)
    frei = lambda p, q, n_=40: min((p + (q - p) * (u / n_)).z - boden(*(p + (q - p) * (u / n_)).xy) for u in range(1, n_))
    r = random.Random(2)
    best = None
    for _ in range(4000):
        x, y = r.uniform(-2700, 2700), r.uniform(-2700, 2700)
        zi = Vector((x, y, boden(x, y)))
        steil = gl[int((x / 9000 + .5) * (N - 1)), int((y / 9000 + .5) * (N - 1))]
        if steil > .0026 or frei(zi + Vector((0, 0, 12)), zi + Vector((0, 0, 12)) + sonne * 1400) < 0:
            continue   # Ziel muss flach sein und in der Sonne liegen
        for g in range(0, 360, 20):
            kx, ky = x + 700 * math.cos(math.radians(g)), y + 700 * math.sin(math.radians(g))
            kz = boden(kx, ky) + 12
            hh = kz - zi.z
            if not 15 < hh < 130:
                continue
            o_ = Vector((kx, ky, kz))
            f_ = frei(o_, zi + Vector((0, 0, 8)))
            if f_ < 1:
                continue
            seite = (zi - o_).normalized().dot(Vector((sonne.x, sonne.y, 0)))   # 1 = Gegenlicht, -1 = Sonne im Rücken
            hinten = max(boden(*(zi + (zi - o_) * u).xy) - zi.z for u in (1, 1.6, 2.2))   # Berge dahinter, aber noch Himmel
            w = -abs(seite + .25) * 40 - abs(hinten - 190) * .15 - steil * 6000 - abs(hh - 55) * .2
            if best is None or w > best[0]:
                best = (w, o_, g, f_, zi)
    zi = best[4]
    print("ZIEL", zi, "KAMERA", best)
    kp = best[1]
    ka.lens = 40
    ka.dof.use_dof = False
    quer = (zi - kp).cross(Vector((0, 0, 1))).normalized()
    EX = []
    for (dx, gr), dr in zip(((-5, 330), (-105, 280)), (0, 2.1)):
        o = st.explosion(a.explosion, gr)
        p = zi + quer * dx
        o.location = (p.x, p.y, boden(p.x, p.y) - 4)
        o.rotation_euler.z = dr
        EX.append(o)
    LI = []
    for o in EX:
        li = bpy.data.lights.new("blitz", "POINT"); li.color, li.shadow_soft_size = (1, .55, .22), 25
        lo = bpy.data.objects.new("blitz", li); s.collection.objects.link(lo); lo.location = o.location + Vector((0, 0, 45)); LI.append(li)
    bo = [modelle.bombe(), modelle.bombe()]
    for b in range(0, n + 2):
        t = (b - 1) / 30
        ruck = sum(math.exp(-(b - z_ - 5) / 9) for z_ in ZUENDUNG if b >= z_ + 5)   # Druckwelle kommt etwas später an
        o = kp + (zi - kp) * .05 * t + quer * (11 + 2 * t) + wackeln(t * 2.4, 1) * (.25 + 2.2 * ruck)
        setze(k, b, o, blick(o, zi - quer * 38 + Vector((0, 0, 78 + 9 * t)) + wackeln(t * 3, 5) * (.2 + 3.2 * ruck), math.radians(1.3 * ruck * math.sin(b * 1.9))))
        for bb, e, z_ in zip(bo, EX, ZUENDUNG):
            d = (z_ - b) / 30
            r = Vector((.35, .25, -.9)).normalized()
            setze(bb, b, e.location - r * 420 * max(d, -.1), r.to_track_quat("X", "Z"))


def bild_einschlag(s, b, a):
    for o, li, z in zip(EX, LI, ZUENDUNG):
        o.hide_render = b < z
        st.explosion_bild(o, a.explosion, max(b - z + 1, 1))
        d = b - z
        li.energy = 0 if d < 0 else 9e7 * math.exp(-d / 5) + 5e6 * math.exp(-d / 14)


TEILE = {"vorbei": vorbei, "abwurf": abwurf, "fall": fall, "einschlag": einschlag}
if __name__ == "__main__":
    main()
