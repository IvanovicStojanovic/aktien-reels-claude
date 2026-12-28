#!/usr/bin/env python3
"""Hoerprobe ElevenLabs mit dem Skript eines fertigen Reels: python engine/eleven_probe.py done/<id>.json
-> proben/eleven/<id>.mp3 + durations.json. Postet nichts."""
import json, os, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
import tts  # noqa: E402
item = json.load(open(sys.argv[1], encoding="utf-8"))
eng = tts.make_engine("elevenlabs")
eng.fallback = None
wav, dur = tts.synth(item["spec"], "/tmp/eleven", eng)
os.makedirs("proben/eleven", exist_ok=True)
subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k", f"proben/eleven/{item['id']}.mp3"])
shutil.copy(dur, f"proben/eleven/{item['id']}_durations.json")
print("ok", item["id"], round(sum(json.load(open(dur))), 1), "s", json.load(open(dur)))
