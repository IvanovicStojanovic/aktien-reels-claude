"""Einmalig: Tonspur mit Wortzeiten und Fotos für proben/neu/auftrag.json (wird wieder entfernt)."""
import json, os, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
import media, tts
item = json.load(open("proben/neu/auftrag.json", encoding="utf-8")); out = "proben/neu"
if sys.argv[1] == "fotos":
    r = {}
    for i, w in enumerate(["Andrij Melnyk (Diplomat)", "Wladimir Putin", "Alice Weidel", "Tino Chrupalla"]):
        os.makedirs(f"/tmp/ph{i}", exist_ok=True)
        m = media.photo({"wiki": w, "query": w, "person": True}, f"/tmp/ph{i}", i)
        if m:
            subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", m["file"], "-vf", "scale='min(1400,iw)':-2", "-q:v", "2", f"{out}/p{i}.jpg"])
            r[w] = {k: v for k, v in m.items() if isinstance(v, (str, int, float))}
    json.dump(r, open(out + "/fotos.json", "w"), ensure_ascii=False, indent=1)
else:
    import numpy as np
    from faster_whisper import WhisperModel
    eng = tts.make_engine("google"); eng.fallback = None
    wav, dur = tts.synth(item["spec"], "/tmp/ton", eng)
    shutil.copy(wav, out + "/voice.wav"); shutil.copy(dur, out + "/durations.json")
    roh = subprocess.run(["ffmpeg", "-v", "error", "-i", wav, "-ar", "16000", "-ac", "1", "-f", "f32le", "-"], capture_output=True, check=True).stdout
    ton, wm = np.frombuffer(roh, np.float32), WhisperModel("medium", device="cpu", compute_type="int8")
    alle, t0 = [], 0.0
    for say, d in zip([b["say"] for s in item["spec"]["scenes"] for b in s["beats"]], json.load(open(dur))):
        teil = np.concatenate([np.zeros(4800, np.float32), ton[int(t0 * 16000):int((t0 + d) * 16000)], np.zeros(8000, np.float32)])
        seg, _ = wm.transcribe(teil, language="de", word_timestamps=True, condition_on_previous_text=False, hotwords="Melnyk AfD Putin RND dpa Moskau")
        alle.append({"say": say, "start": round(t0, 3), "dauer": d, "w": [{"w": x.word.strip(), "s": round(t0 + float(x.start) - .3, 3), "e": round(t0 + float(x.end) - .3, 3)} for g in seg for x in g.words]})
        t0 += d
    json.dump(alle, open(out + "/words.json", "w"), ensure_ascii=False, indent=0)
