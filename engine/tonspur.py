#!/usr/bin/env python3
"""Tonspur mit dem Produktionsweg (Takt-Modus) fuer proben/ton-schroeder.json -> proben/ton/schroeder/"""
import json, os, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
import tts  # noqa: E402
os.environ.update({"GOOGLE_AM_STUECK": "szene", "GOOGLE_TAKT": "1.18", "GOOGLE_RATE": "1.0"})
item = json.load(open("proben/ton-schroeder.json", encoding="utf-8"))
out = "proben/ton/schroeder"
os.makedirs(out, exist_ok=True)
eng = tts.make_engine("google")
eng.fallback = None
wav, dur = tts.synth(item["spec"], "/tmp/schroeder", eng)
shutil.copy(wav, out + "/voice.wav"); shutil.copy(dur, out + "/durations.json")
subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k", out + "/anhoeren.mp3"])
print("ok", round(sum(json.load(open(dur))), 1), json.load(open(dur)))
