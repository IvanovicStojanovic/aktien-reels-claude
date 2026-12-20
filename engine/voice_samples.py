#!/usr/bin/env python3
"""Erzeugt dieselbe Hörprobe mit mehreren freien deutschen Stimmen (proben/*.mp3)."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import tts  # noqa: E402

VOICES = ["de_DE-thorsten-high", "de_DE-thorsten-medium", "de_DE-thorsten_emotional-medium",
          "de_DE-mls-medium", "de_DE-kerstin-low", "de_DE-ramona-low"]
TEXT = ("Puma hat im dritten Quartal währungsbereinigt 6,3 Prozent weniger Umsatz gemacht. "
        "Das operative Ergebnis fiel von plus 16,2 Millionen Euro auf minus 11,4 Millionen Euro. "
        "Und der freie Cashflow lag bei 92,0 Millionen Euro, nach minus 43,0 Millionen im Vorjahr. "
        "Laut Puma belastet die Nahost-Krise die Nachfrage in der Region EMEA.")

out = os.path.join(ROOT, "proben")
os.makedirs(out, exist_ok=True)
for v in VOICES:
    try:
        eng = tts.Piper(v, os.path.join(ROOT, "voices"))
        wav = os.path.join(out, v + ".wav")
        eng.say(TEXT, wav)
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-af",
                               "highpass=f=70,acompressor=threshold=-20dB:ratio=3,loudnorm=I=-16:TP=-1.5",
                               "-b:a", "128k", os.path.join(out, v + ".mp3")])
        os.remove(wav)
        print("ok", v)
    except Exception as e:  # eine fehlende Stimme soll die anderen nicht stoppen
        print("fehlt", v, e)
