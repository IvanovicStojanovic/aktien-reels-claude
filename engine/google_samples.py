#!/usr/bin/env python3
"""Hoerproben mit Google Chirp 3 HD (proben/chirp/*.mp3). Braucht GOOGLE_TTS_KEY."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import tts  # noqa: E402

DE = ("Bei VW drohen Warnstreiks. Und zwar schon ab Januar! "
      "Die IG Metall hat heute einstimmig entschieden. Es geht um gut 120.000 Beschäftigte. "
      "Und was fordert VW? Nullrunden. Für 2027 und 2028.")
EN = ("Strikes are coming to Volkswagen. Starting in January! "
      "The IG Metall union voted unanimously today. More than 120,000 workers are covered. "
      "So what does VW want? No pay rises. For 2027 and 2028.")
VOICES = [("01_charon", "de-DE-Chirp3-HD-Charon", DE), ("02_fenrir", "de-DE-Chirp3-HD-Fenrir", DE),
          ("03_puck", "de-DE-Chirp3-HD-Puck", DE), ("04_orus", "de-DE-Chirp3-HD-Orus", DE),
          ("05_kore", "de-DE-Chirp3-HD-Kore", DE), ("06_aoede", "de-DE-Chirp3-HD-Aoede", DE),
          ("07_englisch_puck", "en-US-Chirp3-HD-Puck", EN), ("08_englisch_kore", "en-US-Chirp3-HD-Kore", EN)]
RATE = os.environ.get("GOOGLE_RATE", "1.1")

out = os.path.join(ROOT, "proben", "chirp")
os.makedirs(out, exist_ok=True)
for name, voice, text in VOICES:
    try:
        wav = os.path.join(out, name + ".wav")
        g = tts.Google(voice, RATE)
        if voice.startswith("de"):
            g.say(text, wav)
        else:
            orig = tts.sprechtext
            tts.sprechtext = lambda t, d=None: t
            try:
                g.say(text, wav)
            finally:
                tts.sprechtext = orig
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-af",
                               "highpass=f=70,acompressor=threshold=-20dB:ratio=3,loudnorm=I=-15:TP=-1.5",
                               "-ar", "48000", "-b:a", "128k", os.path.join(out, name + ".mp3")])
        os.remove(wav)
        print("ok", name)
    except Exception as e:  # noqa: BLE001
        print("fehlt", name, e)
