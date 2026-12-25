"""Einmalige Tonspur mit Wortzeiten fuer proben/ton-galeria.json (nur Testvideo, wird wieder entfernt)."""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(__file__))
import tts  # noqa: E402
item = json.load(open("proben/ton-galeria.json", encoding="utf-8"))
out = "proben/ton/galeria"
os.makedirs(out, exist_ok=True)
eng = tts.make_engine("google")
eng.fallback = None
wav, dur = tts.synth(item["spec"], "/tmp/galeria", eng)
shutil.copy(wav, out + "/voice.wav")
shutil.copy(dur, out + "/durations.json")
from faster_whisper import WhisperModel  # noqa: E402
m = WhisperModel("medium", device="cpu", compute_type="int8")
text = " ".join(b["say"] for s in item["spec"]["scenes"] for b in s["beats"])
import subprocess
import numpy as np
roh = subprocess.run(["ffmpeg", "-v", "error", "-i", wav, "-ar", "16000", "-ac", "1", "-f", "f32le", "-"], capture_output=True, check=True).stdout
seg, _ = m.transcribe(np.frombuffer(roh, np.float32), language="de", word_timestamps=True, initial_prompt=text)
w = [{"w": x.word.strip(), "s": round(float(x.start), 3), "e": round(float(x.end), 3)} for s in seg for x in s.words]
json.dump(w, open(out + "/words.json", "w"), ensure_ascii=False, indent=0)
