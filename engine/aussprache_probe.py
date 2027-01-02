#!/usr/bin/env python3
"""Ausspracheprobe: spricht proben/aussprache/auftrag.json mit der Google-Stimme und lässt ein Lautmodell
(wav2vec2, unabhängig von der Stimme) mitschreiben, was zu hören ist. Ergebnis: proben/aussprache/ergebnis.json + mp3.

Auftrag: Liste aus {"name": Dateiname, "text": Satz, "ipa": {Wort: IPA}}.
  "ipa" fehlt      -> genau wie in der Produktion (engine/tts.py mit allen Wörterbüchern)
  "ipa": {}        -> ohne jede Aussprachehilfe (Vorher)
"""
import json
import os
import subprocess
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import tts  # noqa: E402

ORDNER = os.path.join(ROOT, "proben", "aussprache")
MODELL = "facebook/wav2vec2-lv-60-espeak-cv-ft"


def eingabe(ipa):
    def f(text):
        inp = {"text": text}
        if ipa:
            inp["custom_pronunciations"] = {"pronunciations": [
                {"phrase": k, "phonetic_encoding": "PHONETIC_ENCODING_IPA", "pronunciation": v} for k, v in ipa.items()]}
        return inp
    return f


def main():
    import numpy as np
    import torch
    from transformers import AutoModelForCTC, AutoProcessor
    proc, modell = AutoProcessor.from_pretrained(MODELL), AutoModelForCTC.from_pretrained(MODELL)
    stimme = tts.Google(os.environ.get("GOOGLE_VOICE", "de-DE-Chirp3-HD-Charon"), 1.0)
    produktion, ergebnis = tts.chirp_input, []
    for p in json.load(open(os.path.join(ORDNER, "auftrag.json"), encoding="utf-8")):
        wav, mono = os.path.join("/tmp", p["name"] + ".wav"), os.path.join("/tmp", p["name"] + "_16k.wav")
        tts.chirp_input = eingabe(p["ipa"]) if "ipa" in p else produktion
        zeile = dict(p)
        try:
            stimme.say(p["text"], wav)
            subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-ar", "16000", "-ac", "1", mono])
            with wave.open(mono) as w:
                x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype("float32") / 32768
            with torch.no_grad():
                ids = modell(proc(x, sampling_rate=16000, return_tensors="pt").input_values).logits.argmax(-1)
            zeile["gehoert"] = proc.batch_decode(ids)[0]
            subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k",
                                   os.path.join(ORDNER, p["name"] + ".mp3")])
        except Exception as e:  # noqa: BLE001
            zeile["fehler"] = str(e)[:400]
        print(p["name"], zeile.get("gehoert") or zeile.get("fehler"), flush=True)
        ergebnis.append(zeile)
    json.dump(ergebnis, open(os.path.join(ORDNER, "ergebnis.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
