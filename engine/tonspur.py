#!/usr/bin/env python3
# Lauf 2 (nach Freischaltung)
"""Nur Hoerproben: Gemini-TTS mit Regieanweisung zum Spannungsaufbau (kostet wenige Cent).
Ganzes Skript am Stueck -> proben/ton/<id>_gemini_<name>.mp3, Fehler in proben/ton/gemini_ergebnis.txt"""
import glob, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
import tts  # noqa: E402
P_BOGEN = ("Lies diesen Text wie ein packender Erzähler eines viralen Nachrichten-Reels. Starte sofort mit Spannung. "
           "Baue die Spannung Satz für Satz auf: Stimme und Tempo steigen leicht an, bis zur Auflösung. "
           "Mach vor der Pointe nach den drei Punkten eine kurze Pause. Betone die Schlüsselwörter deutlich, "
           "Fragen klingen wirklich fragend. Zügiges Tempo, natürlicher Rhythmus, nie monoton, nie wie ein Nachrichtensprecher.")
P_DOKU = ("Sprich wie der Erzähler einer spannenden Doku über Politik: eindringlich, etwas geheimnisvoll, mit steigender "
          "Spannung bis zur letzten Frage. Kurze Pausen vor wichtigen Wendungen, Schlüsselwörter betonen, zügig und lebendig.")
VARIANTEN = [("charon_bogen", "Charon", "gemini-2.5-flash-tts", P_BOGEN),
             ("fenrir_bogen", "Fenrir", "gemini-2.5-flash-tts", P_BOGEN),
             ("puck_bogen", "Puck", "gemini-2.5-flash-tts", P_BOGEN),
             ("charon_doku", "Charon", "gemini-2.5-flash-tts", P_DOKU),
             ("charon_bogen_pro", "Charon", "gemini-2.5-pro-tts", P_BOGEN)]
os.makedirs("proben/ton", exist_ok=True)
log = []
for f in sorted(glob.glob("proben/ton-*.json")):
    item = json.load(open(f, encoding="utf-8"))
    text = " ".join(b["say"] for sc in item["spec"]["scenes"] for b in sc["beats"])
    for name, stimme, model, prompt in VARIANTEN:
        try:
            eng = tts.Google(stimme, 1.0, model, prompt)
            wav = f"/tmp/{name}.wav"
            eng.say(text, wav)
            out = f"proben/ton/{item['id']}_gemini_{name}.mp3"
            subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k", out])
            d = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out]))
            log.append(f"ok {name} {d:.1f} s")
        except Exception as e:  # noqa: BLE001
            log.append(f"fehlt {name}: {str(e)[:300]}")
        print(log[-1], flush=True)
open("proben/ton/gemini_ergebnis.txt", "w").write("\n".join(log) + "\n")
