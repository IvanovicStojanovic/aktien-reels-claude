#!/usr/bin/env python3
"""Hoerproben mit Google: Chirp 3 HD und Gemini-TTS mit Sprechanweisung (proben/chirp/*.mp3).
Braucht GOOGLE_TTS_KEY. Schreibt proben/chirp/ergebnis.txt (welche Probe ging, welche nicht)."""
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
PROMPT_DE = ("Du bist ein junger, energiegeladener Wirtschafts-Creator auf Instagram. Sprich schnell, "
             "lebendig und mitreißend wie in einem viralen News-Reel: betone die Schlüsselwörter deutlich, "
             "mach bei Fragen echte Spannung, kurze Pausen vor der Auflösung, nie monoton, nie wie ein Nachrichtensprecher.")
PROMPT_EN = ("You are a young, high-energy business creator on Instagram. Speak fast and punchy like a viral "
             "news reel: stress the key words, build real tension on questions, short pause before the answer, never monotone.")
G = "gemini-2.5-flash-tts"
GP = "gemini-2.5-pro-tts"
# (Name, Stimme, Modell, Prompt, Text, Tempo)
VOICES = [
    ("01_gemini_charon", "Charon", G, PROMPT_DE, DE, 1.0),
    ("02_gemini_puck", "Puck", G, PROMPT_DE, DE, 1.0),
    ("03_gemini_fenrir", "Fenrir", G, PROMPT_DE, DE, 1.0),
    ("04_gemini_kore", "Kore", G, PROMPT_DE, DE, 1.0),
    ("05_gemini_pro_charon", "Charon", GP, PROMPT_DE, DE, 1.0),
    ("06_chirp_charon", "de-DE-Chirp3-HD-Charon", "", "", DE, 1.15),
    ("07_chirp_fenrir", "de-DE-Chirp3-HD-Fenrir", "", "", DE, 1.15),
    ("08_chirp_puck", "de-DE-Chirp3-HD-Puck", "", "", DE, 1.15),
    ("09_englisch_gemini_puck", "Puck", G, PROMPT_EN, EN, 1.0),
    ("10_chirp_orus", "de-DE-Chirp3-HD-Orus", "", "", DE, 1.15),
    ("11_chirp_aoede", "de-DE-Chirp3-HD-Aoede", "", "", DE, 1.15),
    ("12_englisch_chirp_puck", "en-US-Chirp3-HD-Puck", "", "", EN, 1.15),
]

# Gemini-TTS hat kein Gratiskontingent: nur mit GEMINI_PROBEN=true (Ivans Zustimmung zu den Kosten).
if os.environ.get("GEMINI_PROBEN", "false") != "true":
    VOICES = [v for v in VOICES if not v[2]]

out = os.path.join(ROOT, "proben", "chirp")
os.makedirs(out, exist_ok=True)
log = []
for name, voice, model, prompt, text, rate in VOICES:
    try:
        wav = os.path.join(out, name + ".wav")
        os.environ["GOOGLE_LANG"] = "en-US" if text is EN else "de-DE"
        g = tts.Google(voice, rate, model, prompt)
        orig = tts.sprechtext
        if text is EN:
            tts.sprechtext = lambda t, d=None: t
        try:
            g.say(text, wav)
        finally:
            tts.sprechtext = orig
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-af",
                               "highpass=f=70,acompressor=threshold=-20dB:ratio=3,loudnorm=I=-15:TP=-1.5",
                               "-ar", "48000", "-b:a", "128k", os.path.join(out, name + ".mp3")])
        os.remove(wav)
        log.append(f"ok {name}")
    except Exception as e:  # noqa: BLE001
        log.append(f"fehlt {name}: {e}")
    print(log[-1])
with open(os.path.join(out, "ergebnis.txt"), "w") as f:
    f.write("\n".join(log) + "\n")
