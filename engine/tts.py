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
import re
import subprocess
import sys
import wave

SR = 24000
GAP = 0.18  # Pause nach jedem Satz in Sekunden


_ONES = None


def _de_number(token):
    """'1.776,2' -> 'eintausendsiebenhundertsechsundsiebzig Komma zwei'."""
    from num2words import num2words
    head, _, tail = token.partition(",")
    digits = head.replace(".", "")
    if not digits:
        return token
    n = int(digits)
    if not tail and not "." in head and len(digits) == 4 and 1900 <= n <= 2099:
        words = num2words(n, lang="de", to="year")
    else:
        words = num2words(n, lang="de")
    if tail:
        words += " Komma " + " ".join(num2words(int(c), lang="de") for c in tail)
    return words


def sprechtext(text, dict_path=None):
    """Macht aus Anzeigetext Sprechtext: Fachwörter, Einheiten, Zahlen ausgeschrieben."""
    d = {}
    path = dict_path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                     "assets", "aussprache.json")
    if os.path.exists(path):
        d = {k: v for k, v in json.load(open(path, encoding="utf-8")).items() if not k.startswith("_")}
    for k in sorted(d, key=len, reverse=True):
        text = re.sub(r"(?<![\w])" + re.escape(k) + r"(?![\w])", d[k], text)
    text = text.replace("Mio.", "Millionen").replace("Mrd.", "Milliarden")
    text = text.replace("%", " Prozent").replace("€", " Euro").replace("$", " Dollar")
    text = re.sub(r"(?<![\w])[−–-](?=\d)", "minus ", text)
    text = re.sub(r"\+(?=\d)", "plus ", text)
    text = re.sub(r"\d[\d.]*(?:,\d+)?", lambda m: _de_number(m.group(0).rstrip(".")) + ("." if m.group(0).endswith(".") else ""), text)
    return re.sub(r"\s+", " ", text).strip()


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
        # gleichmaessiger: weniger Zufall in Betonung und Sprechtempo
        self.cfg = SynthesisConfig(length_scale=1.0 / speed, noise_scale=0.45, noise_w_scale=0.55,
                                   sentence_silence=0.12)

    def say(self, text, path):
        with wave.open(path, "wb") as wf:
            self.voice.synthesize_wav(sprechtext(text), wf, syn_config=self.cfg)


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
        return Piper(voice, voices_dir, speed=float(os.environ.get("PIPER_SPEED", "1.18")))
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
