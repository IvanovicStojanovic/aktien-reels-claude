#!/usr/bin/env python3
"""Hoerproben Chirp Charon mit Takt-Nachbearbeitung, gleicher Text wie proben/cb-text.json.
A: wie jetzt (Tempo 1,15, Szene am Stueck). B: Tempo 1,0 gesprochen, Pausen auf 0,25 s gekuerzt, danach 1,18x beschleunigt."""
import json, os, subprocess, sys, wave
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import tts  # noqa: E402
os.makedirs("proben/ton", exist_ok=True)
szenen = json.load(open("proben/cb-text.json"))["szenen"]
SR = tts.SR

def lesen(p):
    subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", p, "-ar", str(SR), "-ac", "1", "-sample_fmt", "s16", p + ".n.wav"])
    with wave.open(p + ".n.wav") as r:
        return np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16)

def pausen_kuerzen(x, max_s=0.25):
    hop = int(SR * 0.01); n = len(x) // hop
    rms = np.sqrt((x[:n * hop].astype(np.float32).reshape(n, hop) ** 2).mean(1))
    still = rms < max(rms.max() * 0.03, 1.0)
    keep = np.ones(n, bool); run = 0
    for i, s in enumerate(still):
        run = run + 1 if s else 0
        if run > max_s * 100: keep[i] = False
    return np.concatenate([x[i * hop:(i + 1) * hop] for i in range(n) if keep[i]])

for name, rate, nach in [("chirp_A_wie_jetzt", "1.15", False), ("chirp_B_takt", "1.0", True)]:
    eng = tts.Google("de-DE-Chirp3-HD-Charon", rate)
    teile = []
    for i, s in enumerate(szenen):
        p = f"/tmp/{name}{i}.wav"; eng.say(s, p); x = lesen(p)
        if nach: x = pausen_kuerzen(x)
        teile += [x, np.zeros(int(SR * (0.2 if nach else 0.18)), np.int16)]
    y = np.concatenate(teile); wav = f"/tmp/{name}.wav"
    with wave.open(wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(y.tobytes())
    af = "atempo=1.18," if nach else ""
    subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-af", af + "loudnorm=I=-15:TP=-1.5", "-b:a", "128k", f"proben/ton/{name}.mp3"])
    print("ok", name)
