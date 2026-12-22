#!/usr/bin/env python3
"""Nur Tonspur-Tests (Google-Stimme, ohne Ersatz). proben/ton-*.json:
- proben/ton/<id>/ : Satz fuer Satz (wie bisher)
- proben/ton/<id>/am_stueck_<tempo>.mp3 : ganzer Text in einem Aufruf (natuerlicher Rhythmus?)"""
import glob, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
import tts  # noqa: E402
for f in glob.glob("proben/ton-*.json"):
    item = json.load(open(f, encoding="utf-8"))
    out = os.path.join("proben", "ton", item["id"])
    os.makedirs(out, exist_ok=True)
    text = " ".join(b["say"] for sc in item["spec"]["scenes"] for b in sc["beats"])
    for rate in ("1.0", "1.1", "1.2"):
        for pause in ("0", "1"):
            os.environ["GOOGLE_FRAGEPAUSE"] = pause
            eng = tts.Google("de-DE-Chirp3-HD-Charon", rate)
            wav = os.path.join(out, "tmp.wav")
            eng.say(text, wav)
            name = f"am_stueck_tempo{rate}" + ("_fragepause" if pause == "1" else "")
            subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k",
                                   os.path.join(out, name + ".mp3")])
            os.remove(wav)
            print("ok", name)
