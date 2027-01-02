"""Schneidet die gerechneten Teile einer Filmszene: Anflug auf den Globus, Farbe, Leuchten, Korn, Ton.
Aufruf: python engine/film3d/schnitt.py ORDNER_MIT_TEILEN ZIEL.mp4 LON LAT LAND [Schild]"""
import math
import os
import subprocess
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
W, H, FPS, SR = 1080, 1920, 30, 44100
GLOBUS = 66
RNG = np.random.default_rng(1)
KORN = [RNG.normal(0, 1, (H // 2, W // 2)).astype(np.float32) for _ in range(6)]
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
RAND = (1 - .34 * np.clip(np.hypot((xx - W / 2) / W, (yy - H / 2) / H * 1.1) * 1.5 - .25, 0, 1) ** 1.6)[:, :, None]


def weich(x):
    x = min(max(x, 0), 1)
    return x * x * (3 - 2 * x)


def farbe(a, i, hell=1.0):
    """Filmlook: mehr Kontrast, Lichter warm, Schatten kühl, Leuchten um helle Stellen, Randabdunklung, Korn."""
    a = a.astype(np.float32) / 255 * hell
    k = cv2.resize(a, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    k = cv2.GaussianBlur(np.clip(k - .72, 0, None) * 1.6, (0, 0), 14)
    a = a + cv2.resize(k, (W, H)) * np.array([.55, .8, 1.1], np.float32)
    a = np.clip(a, 0, 1.3)
    a = np.where(a < .46, .46 * (a / .46) ** 1.34, 1 - .54 * (np.clip(1 - a, 0, 1) / .54) ** 1.22)
    l = a @ np.array([.11, .59, .30], np.float32)
    l = l[:, :, None]
    a = l + (a - l) * 1.16
    a = a + (1 - l) ** 2 * np.array([.022, .006, -.012], np.float32) + l ** 2 * np.array([-.03, .0, .018], np.float32)
    a = a * RAND + cv2.resize(KORN[i % 6], (W, H))[:, :, None] * .012
    return np.clip(a, 0, 1)


def globus(lon, lat, land):
    import satellit
    welt = satellit.Welt()
    welt.flagge(land)
    aus = []
    for i in range(GLOBUS):
        t = i / (GLOBUS - 1)
        s = weich(t / 1.02) ** 1.15
        d = math.exp(math.log(1.9) * (1 - s) + math.log(.075) * s)
        K = satellit.Kamera(lon - 34 * (1 - s), lat - 12 * (1 - s), d, 4 + 40 * s, 1250 - 250 * s)
        K.zug = t * .8
        aus.append(np.clip(K.bild(welt, [(land, weich((t - .15) / .3) * (1 - weich((t - .72) / .22)))]), 0, 255).astype(np.uint8)[:, :, ::-1])
    return aus


def schild(a, text):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.fromarray(a)
    d = ImageDraw.Draw(im, "RGBA")
    f = ImageFont.truetype(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "fonts", "Inter-Bold.otf"), 30)
    b = d.textlength(text, font=f)
    d.rounded_rectangle((60, 250, 60 + b + 40, 306), 12, fill=(0, 0, 0, 120))
    d.text((80, 278), text, font=f, fill=(255, 255, 255, 235), anchor="lm")
    return np.asarray(im)


def rausch(n, tief, hoch, saat):
    """Gefiltertes Rauschen zwischen zwei Frequenzen."""
    r = np.fft.rfft(np.random.default_rng(saat).standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    r *= 1 / (1 + (f / hoch) ** 4) * (1 - 1 / (1 + (f / tief) ** 4)) / np.sqrt(np.maximum(f, 20) / 100)
    x = np.fft.irfft(r, n)
    return x / np.abs(x).std() / 4


def ton(teile, pfad):
    """Tiefes Grollen statt Zischen: Triebwerk im Vorbeiflug, Klacken beim Abwurf, Fallwind, zwei Einschläge."""
    import wave
    ab, s = {}, GLOBUS
    for n, l in teile:
        ab[n] = s / FPS
        s += l
    n = int((s / FPS + .4) * SR)
    t = np.arange(n) / SR
    aus = np.zeros(n)
    kurve = lambda p: np.interp(t, *zip(*p))
    v, w, f, e = ab["vorbei"], ab["abwurf"], ab["fall"], ab["einschlag"]
    aus += rausch(n, 30, 150, 1) * kurve([(0, 0), (v - .5, .25), (v, .1), (v + .1, .05), (e, .05), (s / FPS, 0)])
    # Anflug vom Globus: ansteigender Ton
    aus += .10 * np.sin(2 * np.pi * np.cumsum(kurve([(0, 38), (v, 95)])) / SR) * kurve([(0, 0), (v - .15, 1), (v + .15, 0)])
    vorbei = v + 1.35
    aus += rausch(n, 50, 420, 2) * kurve([(v - .1, 0), (v, .22), (vorbei - .35, .55), (vorbei, 1.25), (vorbei + .5, .9), (w, .5), (w + .05, .55), (w + 1.2, .5), (w + 2.2, .12), (f, .03), (f + .1, 0)])
    aus += .16 * np.sin(2 * np.pi * np.cumsum(kurve([(v, 128), (vorbei - .2, 124), (vorbei + .3, 84), (f, 80)])) / SR) * kurve([(v, 0), (vorbei - .2, .8), (vorbei + .1, 1), (w, .5), (f, 0)])

    def dazu(z, x):
        i = int(z * SR)
        j = min(n, i + len(x))
        aus[i:j] += x[:j - i]
    k = np.arange(int(.3 * SR)) / SR
    klack = lambda g: g * (np.sin(2 * np.pi * 150 * k) * np.exp(-k * 30) + .6 * np.sin(2 * np.pi * 410 * k) * np.exp(-k * 55))
    for z, g in ((.12, .25), (.75, .3), (.95, .55), (1.3, .55)):
        dazu(w + z, klack(g))
    aus += rausch(n, 110, 600, 3) * kurve([(w + 1.3, 0), (f - .05, .18), (f, .35), (e - .02, 1.0), (e + .02, .18), (e + .3, .1), (e + .32, 0)])
    aus += .10 * np.sin(2 * np.pi * np.cumsum(kurve([(f, 620), (e, 300)])) / SR) * kurve([(f - .1, 0), (f + .2, .5), (e - .02, 1), (e, 0)])
    for b, g, sa in ((9, 1.0, 4), (21, .8, 5)):
        m = int(2.4 * SR)
        q = np.arange(m) / SR
        x = 1.5 * np.sin(2 * np.pi * (34 * q + 5.5 * (1 - np.exp(-q * 9)))) * np.exp(-q * 2.6) + 1.7 * rausch(m, 25, 300, sa) * np.exp(-q * 2.2) * np.minimum(1, q / .004)
        dazu(e + b / FPS + .04, g * x)
    aus = np.tanh(aus * .9) * .92 * kurve([(0, 1), (s / FPS - .5, 1), (s / FPS, 0)])
    with wave.open(pfad, "wb") as q:
        q.setnchannels(1); q.setsampwidth(2); q.setframerate(SR)
        q.writeframes((aus * 32000).astype("<i2").tobytes())


def main():
    ordner, ziel, lon, lat, land = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), sys.argv[5]
    text = sys.argv[6] if len(sys.argv) > 6 else "ANIMATION"
    teile, filme = [], []
    for n in ("vorbei", "abwurf", "fall", "einschlag"):
        c = cv2.VideoCapture(os.path.join(ordner, f"jet_abwurf-{n}.mp4"))
        b = []
        while True:
            ok, a = c.read()
            if not ok:
                break
            b.append(a)
        teile.append((n, len(b)))
        filme.append(b)
    print(teile)
    wav = ziel + ".wav"
    ton(teile, wav)
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", wav,
                          "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", ziel], stdin=subprocess.PIPE)
    i, gesamt = 0, GLOBUS + sum(l for _, l in teile)
    wolke = cv2.resize(cv2.GaussianBlur(RNG.normal(0, 1, (60, 34)).astype(np.float32), (0, 0), 5), (W, H), interpolation=cv2.INTER_CUBIC)
    wolke = wolke / np.abs(wolke).max()
    for nr, b in enumerate([globus(lon, lat, land)] + filme):
        for j, a in enumerate(b):
            if a.shape[1] != W:
                a = cv2.resize(a, (W, H), interpolation=cv2.INTER_LANCZOS4)
            hell = 1.0
            if nr == 4:   # Blitz überstrahlt kurz
                hell += sum(.4 * math.exp(-(j + 1 - z) / 2.2) for z in (9, 21) if j + 1 >= z)
            a = farbe(a, i, hell) if nr else a.astype(np.float32) / 255
            d = (i - GLOBUS) / FPS   # durch die Wolkendecke in die Szene
            w = np.clip(1.25 - abs(d) / (.34 if d < 0 else .5) + .55 * wolke * min(1, abs(d) * 6), 0, 1)[:, :, None] if abs(d) < .9 else 0
            a = a * (1 - w) + w * np.array([.93, .91, .90], np.float32)
            if gesamt - i < 8:
                a = a * (gesamt - i) / 8
            p.stdin.write(schild((a * 255).astype(np.uint8), text).tobytes())
            i += 1
    p.stdin.close()
    p.wait()
    os.remove(wav)


if __name__ == "__main__":
    main()
