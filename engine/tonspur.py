#!/usr/bin/env python3
"""Nur Tonspur-Tests: verschiedene Chirp-Stimmen und Tempi, jede Szene am Stueck -> proben/ton/<id>_<stimme>_<tempo>.mp3"""
import glob, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
import tts  # noqa: E402
os.makedirs("proben/ton", exist_ok=True)
VARIANTEN = [("Charon", "1.3"), ("Puck", "1.25"), ("Fenrir", "1.25"), ("Orus", "1.25"), ("Puck", "1.35")]
os.environ["GOOGLE_AM_STUECK"] = "szene"
for f in sorted(glob.glob("proben/ton-*.json")):
    item = json.load(open(f, encoding="utf-8"))
    for stimme, tempo in VARIANTEN:
        eng = tts.Google(f"de-DE-Chirp3-HD-{stimme}", tempo)
        tmp = os.path.join("/tmp", f"{item['id']}{stimme}{tempo}")
        wav, dur = tts.synth(item["spec"], tmp, eng)
        name = f"proben/ton/{item['id']}_{stimme.lower()}_{tempo}"
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k", name + ".mp3"])
        print("ok", name, round(sum(json.load(open(dur))), 1))
