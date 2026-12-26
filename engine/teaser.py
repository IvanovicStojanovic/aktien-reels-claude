#!/usr/bin/env python3
"""Teaser-Story zu einem Reel im Globus-Stil (7 Sekunden, Musik, ohne Stimme). Macht neugierig, verrät nichts.

  python3 engine/teaser.py auftrag.json story.mp4 --wann gleich [--foto bild.jpg --nachweis "Name · Lizenz"]

--wann: gleich, abend, nachmittag, jetzt (Reel ist schon online) oder ein eigener Text wie "Heute um 18 Uhr"
Text: Feld "story" im Auftrag, zum Beispiel {"text": "Hast du noch ein *Rezept* zu Hause?", "land": "DE"},
sonst die Frage aus "erster_kommentar" oder die Schlussfrage. "Eilmeldung" steht nur bei urgency EIL im Bild.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from multiprocessing import get_context

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import globus as g  # noqa: E402

FPS, DAUER, WECHSEL = 30, 7.0, 3.6
WANN = {"gleich": "Kommt gleich", "abend": "Heute Abend", "nachmittag": "Heute Nachmittag", "jetzt": "Jetzt online"}
S = {}


def texte(item, wann):
    st = item.get("story") or {}
    frage = next((sc.get("text") for sc in item["spec"]["scenes"] if sc["type"] == "question"), "")
    text = next((x for x in (st.get("text"), item.get("erster_kommentar"), frage) if x and len(x) <= 90), None)
    if not text:
        raise ValueError("Kein kurzer Teasertext: Feld story.text im Auftrag setzen (höchstens 90 Zeichen)")
    eil = item.get("urgency") == "EIL"
    kicker = "Eilmeldung" if eil else item["spec"]["scenes"][0].get("kicker") or "News"
    return text, kicker, WANN.get(wann, wann), str(st.get("land") or "DE").upper(), eil


def marke(text, eil):
    f = g.schrift(38, 750, 112)
    w = int(f.getlength(text.upper())) + 56
    im = Image.new("RGBA", (w, 68))
    im.paste((g.ROT if eil else g.TINTE) + (255,), (0, 0, w, 68), g.rund(w, 68, 14))
    ImageDraw.Draw(im).text((w / 2, 35), text.upper(), font=f, fill=g.WEISS, anchor="mm")
    return np.asarray(im)


def ansage(zeile, klein):
    s = 124
    while g.schrift(s, 850, 96).getlength(zeile) > 820:
        s -= 4
    f, k = g.schrift(s, 850, 96), g.schrift(46, 700, 105)
    w, h = 940, int(s * 1.3 + 130)
    im = Image.new("RGBA", (w, h))
    im.paste(g.GELB + (255,), (0, 0, w, h), g.rund(w, h, 40))
    d = ImageDraw.Draw(im)
    d.text((w / 2, 30 + s * .62), zeile, font=f, fill=g.TINTE, anchor="mm")
    d.text((w / 2, h - 66), klein, font=k, fill=g.TINTE, anchor="mm")
    return np.asarray(g.schatten(im))


def vorbereiten(item, wann, foto):
    text, kicker, zeile, land, eil = texte(item, wann)
    if land not in g.laender():
        land = "DE"
    S.update(welt=g.Welt(), titel=g.Buehne._titel(text, 390, 4), land=land, lage=g.lage(land), marke=marke(kicker, eil),
             ansage=ansage(zeile, "Das Reel auf diesem Kanal"), ki=g.schild("Mit KI erstellt", s=30))
    S["welt"].flagge(land)
    S["foto"] = g.Foto(foto, 800, 520) if foto else None


def bild(t):
    lon, lat, gr = S["lage"]
    s = g.weich(t / 2.2)
    s2 = g.weich((t - WECHSEL + .3) / 1.4)
    nah = min(1.2, max(.35, gr * 26.2 / 420))
    d = 2.4 * (1 - s) + 1.3 * s
    d = d * (1 - s2) + nah * s2
    K = g.Kamera(lon - 55 * (1 - s) + .5 * t, lat - 8 * (1 - s2), d, 22, 1400 * (1 - s2) + 1330 * s2)
    a = K.bild(S["welt"], [(S["land"], g.klemm((t - .8) / .5))])
    if S["foto"]:
        S["foto"].zeichne(a, g.W / 2, 1165, t, .35, WECHSEL, DAUER)
    g.auftritt(a, S["ansage"], g.W / 2, 1010, t, WECHSEL + .35, DAUER + 9)
    g.einfuegen(a, S["marke"], (g.W - S["marke"].shape[1]) / 2, 268)
    g.einfuegen(a, S["ki"], (g.W - S["ki"].shape[1]) / 2, 1560 - S["ki"].shape[0] / 2)
    im = Image.fromarray(a)
    dr = ImageDraw.Draw(im)
    f, zeilen, y, _ = S["titel"]
    y += f.size * .9
    for z in zeilen:  # Schlagzeile steht ab dem ersten Bild
        x = g.W / 2 - f.getlength(" ".join(q[0] for q in z)) / 2
        for w, hell in z:
            dr.text((x, y), w, font=f, fill=g.GELB if hell else g.WEISS, anchor="ls", stroke_width=5, stroke_fill=(6, 8, 16))
            x += f.getlength(w + " ")
        y += f.size * 1.06
    return im.tobytes()


def _nr(i):
    return bild(i / FPS)


def rendern(item, ziel, wann="gleich", foto=None):
    import render
    vorbereiten(item, wann, foto)
    with tempfile.TemporaryDirectory() as tmp:
        musik, fx = os.path.join(tmp, "m.wav"), os.path.join(tmp, "f.wav")
        render.make_music(DAUER, musik)
        render.make_sfx(DAUER, [(0, "tief"), (WECHSEL + .35, "plopp")], fx)
        p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                              "-s", f"{g.W}x{g.H}", "-r", str(FPS), "-i", "-", "-i", musik, "-i", fx, "-filter_complex",
                              f"[1:a][2:a]amix=2:normalize=0,loudnorm=I=-17:TP=-2,afade=t=out:st={DAUER - .8}:d=0.8[a]",
                              "-map", "0:v", "-map", "[a]", "-t", str(DAUER), "-c:v", "libx264", "-crf", "17",
                              "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709",
                              "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
                              "-movflags", "+faststart", ziel], stdin=subprocess.PIPE)
        with get_context("fork").Pool(os.cpu_count()) as pool:
            for b in pool.imap(_nr, range(int(DAUER * FPS)), chunksize=4):
                p.stdin.write(b)
        p.stdin.close()
        if p.wait():
            raise RuntimeError("ffmpeg fehlgeschlagen")
    return ziel


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("auftrag")
    ap.add_argument("ziel")
    ap.add_argument("--wann", default="gleich")
    ap.add_argument("--foto")
    ap.add_argument("--nachweis", default="")
    ap.add_argument("--foto-json", help="aufgelöstes Foto aus engine/media.py")
    a = ap.parse_args()
    bild_ = json.load(open(a.foto_json, encoding="utf-8")) if a.foto_json else \
        {"file": a.foto, "credit": a.nachweis} if a.foto else None
    rendern(json.load(open(a.auftrag, encoding="utf-8")), a.ziel, a.wann, bild_)
