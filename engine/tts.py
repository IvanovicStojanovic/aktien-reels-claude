#!/usr/bin/env python3
"""Stimme: spricht jeden Beat einzeln, misst die Laenge und fuegt alles zu voice.wav zusammen.
So passen Untertitel und Bilder exakt zur Stimme.

Engines (alle kostenlos):
  piper       Standard. Freie deutsche Stimme, schnell, laeuft auf jeder CPU.
  chatterbox  Experimentell. Klont deine Stimme aus VOICE_REF (10-20 s saubere Aufnahme).
  silence     Nur fuer Tests (Stille in Sprechlaenge).
"""
import json
import os
import subprocess
import sys
import wave

SR = 24000
GAP = 0.18  # Pause nach jedem Satz in Sekunden


class Piper:
    def __init__(self, voice, voices_dir, speed=1.05):
        from piper_tts import PiperVoice
        from piper_tts.config import SynthesisConfig
        model = os.path.join(voices_dir, voice + ".onnx")
        if not os.path.exists(model):
            os.makedirs(voices_dir, exist_ok=True)
            subprocess.check_call([sys.executable, "-m", "piper_tts.download_voices", voice,
                                   "--download-dir", voices_dir])
        self.voice = PiperVoice.load(model)
        self.cfg = SynthesisConfig(length_scale=1.0 / speed)

    def say(self, text, path):
        with wave.open(path, "wb") as wf:
            self.voice.synthesize_wav(text, wf, syn_config=self.cfg)


class Chatterbox:
    def __init__(self, ref):
        if not ref or not os.path.exists(ref):
            raise RuntimeError("chatterbox braucht VOICE_REF (Pfad zu deiner Sprachprobe)")
        import torchaudio
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        self.ta, self.ref = torchaudio, ref
        self.model = ChatterboxMultilingualTTS.from_pretrained(device="cpu")

    def say(self, text, path):
        wav = self.model.generate(text, language_id="de", audio_prompt_path=self.ref)
        self.ta.save(path, wav, self.model.sr)


class Silence:
    def say(self, text, path):
        n = int(SR * (len(text.split()) / 2.9 + 0.2))
        with wave.open(path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SR)
            wf.writeframes(b"\0\0" * n)


def make_engine(name, voice="de_DE-thorsten-high", voices_dir="voices", ref=None):
    if name == "piper":
        return Piper(voice, voices_dir)
    if name == "chatterbox":
        return Chatterbox(ref)
    if name == "silence":
        return Silence()
    raise ValueError(f"unbekannte Stimme: {name}")


def synth(spec, out_dir, engine):
    """Gibt (Pfad zu voice.wav, Pfad zu durations.json) zurueck."""
    os.makedirs(out_dir, exist_ok=True)
    texts = [b["say"] for sc in spec["scenes"] for b in sc["beats"]]
    voice_wav = os.path.join(out_dir, "voice.wav")
    gap = b"\0\0" * int(SR * GAP)
    durs = []
    with wave.open(voice_wav, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SR)
        for i, t in enumerate(texts):
            raw = os.path.join(out_dir, f"b{i:03d}_raw.wav")
            norm = os.path.join(out_dir, f"b{i:03d}.wav")
            engine.say(t, raw)
            subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", raw,
                                   "-ar", str(SR), "-ac", "1", "-sample_fmt", "s16", norm])
            with wave.open(norm) as r:
                n = r.getnframes()
                out.writeframes(r.readframes(n) + gap)
            durs.append(n / SR + GAP)
            os.remove(raw)
            os.remove(norm)
    dur_path = os.path.join(out_dir, "durations.json")
    json.dump([round(d, 4) for d in durs], open(dur_path, "w"))
    return voice_wav, dur_path
