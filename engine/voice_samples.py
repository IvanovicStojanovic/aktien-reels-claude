#!/usr/bin/env python3
"""Hoerproben: derselbe Text mit mehreren Stimmen und Einstellungen (proben/stimmen/*.mp3).

Piper laeuft lokal und frei. Die Microsoft-Neural-Stimmen kommen hier ueber edge-tts (nur zum
Anhoeren); fuer den Dauerbetrieb gibt es dieselben Stimmen offiziell ueber Azure Speech.
"""
import asyncio
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import tts  # noqa: E402

TEXT = ("Bei VW drohen Warnstreiks. Und zwar schon ab Januar! "
        "Die IG Metall hat heute einstimmig entschieden. Es geht um gut 120.000 Beschäftigte. "
        "Und was fordert VW? Nullrunden. Für 2027 und 2028.")

PIPER = [  # (Dateiname, Stimme, Tempo, noise_scale, noise_w)
    ("01_piper_thorsten_wie_bisher", "de_DE-thorsten-high", 1.18, 0.45, 0.55),
    ("02_piper_thorsten_lebendiger", "de_DE-thorsten-high", 1.25, 0.75, 0.9),
]
EDGE = [  # (Dateiname, Stimme, Tempo, Tonhoehe)
    ("03_neural_conrad", "de-DE-ConradNeural", "+15%", "+0Hz"),
    ("04_neural_killian", "de-DE-KillianNeural", "+15%", "+0Hz"),
    ("05_neural_florian", "de-DE-FlorianMultilingualNeural", "+12%", "+0Hz"),
    ("06_neural_seraphina", "de-DE-SeraphinaMultilingualNeural", "+12%", "+0Hz"),
    ("07_neural_katja", "de-DE-KatjaNeural", "+15%", "+0Hz"),
]

out = os.path.join(ROOT, "proben", "stimmen")
os.makedirs(out, exist_ok=True)
FILTER = "highpass=f=70,acompressor=threshold=-20dB:ratio=3,loudnorm=I=-15:TP=-1.5"


def mp3(src, name):
    subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af", FILTER,
                           "-ar", "48000", "-b:a", "128k", os.path.join(out, name + ".mp3")])
    os.remove(src)


for name, voice, speed, ns, nw in PIPER:
    try:
        eng = tts.Piper(voice, os.path.join(ROOT, "voices"), speed=speed)
        eng.cfg.noise_scale, eng.cfg.noise_w_scale = ns, nw
        wav = os.path.join(out, name + ".wav")
        eng.say(TEXT, wav)
        mp3(wav, name)
        print("ok", name)
    except Exception as e:  # noqa: BLE001
        print("fehlt", name, e)

try:
    import edge_tts

    async def edge(name, voice, rate, pitch):
        raw = os.path.join(out, name + "_roh.mp3")
        await edge_tts.Communicate(tts.sprechtext(TEXT), voice, rate=rate, pitch=pitch).save(raw)
        mp3(raw, name)

    for args in EDGE:
        try:
            asyncio.run(edge(*args))
            print("ok", args[0])
        except Exception as e:  # noqa: BLE001
            print("fehlt", args[0], e)
except ImportError as e:
    print("edge-tts fehlt", e)
