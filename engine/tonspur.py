#!/usr/bin/env python3
"""Nur Tonspur (Google-Stimme, ohne Ersatz): proben/ton-*.json -> proben/ton/<id>/voice.wav, durations.json, spec.json"""
import glob, json, os, shutil, sys
sys.path.insert(0, os.path.dirname(__file__))
import tts  # noqa: E402
for f in glob.glob("proben/ton-*.json"):
    item = json.load(open(f, encoding="utf-8"))
    out = os.path.join("proben", "ton", item["id"])
    eng = tts.make_engine("google")
    eng.fallback = None
    wav, dur = tts.synth(item["spec"], out, eng)
    json.dump(item["spec"], open(os.path.join(out, "spec.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("ok", out, os.listdir(out))
