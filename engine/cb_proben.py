#!/usr/bin/env python3
"""Hoerproben Chatterbox Multilingual (MIT, laeuft lokal, gratis) mit Thorsten-Stimme (CC0) als Vorlage.
Jede Szene am Stueck. -> proben/ton/cb_*.mp3, proben/ton/cb_ergebnis.txt"""
import io, json, os, subprocess, sys, time
import numpy as np, soundfile as sf
from huggingface_hub import hf_hub_download, list_repo_files

os.makedirs("proben/ton", exist_ok=True)
log = []
def note(s):
    log.append(s); print(s, flush=True)
    open("proben/ton/cb_ergebnis.txt", "w").write("\n".join(log) + "\n")

# Lauf 2: pyarrow passend zu numpy
# 1) Vorlage: echte Aufnahmen aus dem Thorsten-Voice-Datensatz (CC0), ca. 10 s
REPO = "Thorsten-Voice/TV-44kHz-Full"
def vorlage(ordner, name):
    files = [f for f in list_repo_files(REPO, repo_type="dataset") if f.startswith(ordner)]
    note(f"{ordner}: {len(files)} Dateien, z. B. {files[:3]}")
    clips = []
    wavs = [f for f in files if f.endswith(".wav")][:40]
    if wavs:
        for f in wavs:
            x, sr = sf.read(hf_hub_download(REPO, f, repo_type="dataset"))
            if 2.5 < len(x) / sr < 7: clips.append((x, sr))
            if sum(len(c[0]) / c[1] for c in clips) > 10: break
    else:
        import pyarrow.parquet as pq
        pqf = [f for f in files if f.endswith(".parquet")][0]
        t = pq.read_table(hf_hub_download(REPO, pqf, repo_type="dataset"))
        note(f"Spalten: {t.column_names}")
        col = [c for c in t.column_names if "audio" in c.lower()][0]
        for row in t.column(col).to_pylist()[:60]:
            b = row["bytes"] if isinstance(row, dict) else row
            x, sr = sf.read(io.BytesIO(b))
            if 2.5 < len(x) / sr < 7: clips.append((x, sr))
            if sum(len(c[0]) / c[1] for c in clips) > 10: break
    sr = clips[0][1]
    pause = np.zeros(int(sr * 0.3))
    y = np.concatenate(sum([[c[0] if c[0].ndim == 1 else c[0].mean(1), pause] for c in clips], []))
    path = f"/tmp/{name}.wav"; sf.write(path, y, sr)
    note(f"Vorlage {name}: {len(y)/sr:.1f} s aus {len(clips)} Aufnahmen")
    return path

refs = {}
for ordner, name in [("TV-2022.10-Neutral", "neutral"), ("TV-2021.06-Emotional", "emotional")]:
    try:
        refs[name] = vorlage(ordner, name)
    except Exception as e:  # noqa: BLE001
        note(f"Vorlage {name} fehlt: {e}")

# 2) Modell
import torch, torchaudio  # noqa: E402
from chatterbox.mtl_tts import ChatterboxMultilingualTTS  # noqa: E402
t0 = time.time()
try:
    model = ChatterboxMultilingualTTS.from_pretrained(device="cpu", t3_model="v3")
except TypeError:
    model = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
note(f"Modell geladen in {time.time()-t0:.0f} s")

sys.path.insert(0, os.path.dirname(__file__))
import tts  # noqa: E402  (Zahlen/Aussprache wie im Kanal)
szenen = [tts.sprechtext(s) for s in json.load(open("proben/cb-text.json"))["szenen"]]
VARIANTEN = [("cb_thorsten_natuerlich", "neutral", 0.5, 0.5),
             ("cb_thorsten_lebendig", "neutral", 0.8, 0.3),
             ("cb_thorsten_emotional", "emotional", 0.7, 0.4)]
for name, ref, ex, cfg in VARIANTEN:
    if ref not in refs: continue
    try:
        t0 = time.time(); teile = []
        for s in szenen:
            w = model.generate(s, language_id="de", audio_prompt_path=refs[ref], exaggeration=ex, cfg_weight=cfg)
            teile.append(w.squeeze(0).numpy()); teile.append(np.zeros(int(model.sr * 0.25)))
        y = np.concatenate(teile); wav = f"/tmp/{name}.wav"; sf.write(wav, y, model.sr)
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-af",
                               "loudnorm=I=-15:TP=-1.5", "-b:a", "128k", f"proben/ton/{name}.mp3"])
        note(f"ok {name}: {len(y)/model.sr:.1f} s Ton, {time.time()-t0:.0f} s Rechenzeit")
    except Exception as e:  # noqa: BLE001
        note(f"fehlt {name}: {str(e)[:300]}")
