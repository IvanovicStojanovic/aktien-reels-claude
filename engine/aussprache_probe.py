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


def sprechen(p):
    """Ein Auftrag -> (Zeile, wav oder None). Läuft parallel, darum eine eigene Stimme je Aufruf."""
    zeile, wav = dict(p), os.path.join("/tmp", p["name"] + ".wav")
    stimme = tts.Google(os.environ.get("GOOGLE_VOICE", "de-DE-Chirp3-HD-Charon"), 1.0)
    stimme.ipa = p.get("ipa")
    try:
        stimme.say(p["text"], wav)
    except Exception as e:  # noqa: BLE001
        zeile["fehler"] = str(e)[:400]
        return zeile, None
    return zeile, wav


def main():
    from concurrent.futures import ThreadPoolExecutor
    auftrag = json.load(open(os.path.join(ORDNER, "auftrag.json"), encoding="utf-8"))
    with ThreadPoolExecutor(6) as ex:
        fertig = list(ex.map(sprechen, auftrag))
    if any(w and not z.get("nur_pruefen") for z, w in fertig):
        import numpy as np
        import torch
        from transformers import AutoModelForCTC, AutoProcessor
        proc, modell = AutoProcessor.from_pretrained(MODELL), AutoModelForCTC.from_pretrained(MODELL)
    for z, wav in fertig:
        if wav and not z.get("nur_pruefen"):
            mono = wav[:-4] + "_16k.wav"
            subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-ar", "16000", "-ac", "1", mono])
            with wave.open(mono) as w:
                x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype("float32") / 32768
            with torch.no_grad():
                ids = modell(proc(x, sampling_rate=16000, return_tensors="pt").input_values).logits.argmax(-1)
            z["gehoert"] = proc.batch_decode(ids)[0]
            subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k",
                                   os.path.join(ORDNER, z["name"] + ".mp3")])
        print(z["name"], z.get("gehoert") or z.get("fehler") or "ok", flush=True)
    json.dump([z for z, _ in fertig], open(os.path.join(ORDNER, "ergebnis.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
