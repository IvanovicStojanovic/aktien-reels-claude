#!/usr/bin/env python3
"""Nur Tonspur-Tests (Google-Stimme, ohne Ersatz): proben/ton-*.json -> proben/ton/<id>_<modus>.mp3
modus satz = jeder Beat einzeln (bisher), szene = jede Szene am Stueck."""
import glob, json, os, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
import tts  # noqa: E402
os.makedirs("proben/ton", exist_ok=True)
for f in sorted(glob.glob("proben/ton-*.json")):
    item = json.load(open(f, encoding="utf-8"))
    for modus in ("satz", "szene"):
        os.environ["GOOGLE_AM_STUECK"] = "" if modus == "satz" else modus
        eng = tts.make_engine("google")
        eng.fallback = None
        tmp = os.path.join("/tmp", item["id"] + modus)
        wav, dur = tts.synth(item["spec"], tmp, eng)
        name = f"proben/ton/{item['id']}_{modus}"
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k", name + ".mp3"])
        shutil.copy(dur, name + "_durations.json")
        print("ok", name, round(sum(json.load(open(dur))), 1))
