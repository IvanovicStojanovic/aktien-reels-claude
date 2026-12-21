#!/usr/bin/env python3
"""Technische Kontrolle eines fertigen Reels (laeuft nach jedem Rendern, kostet keine Tokens).

Prueft Format, Laenge, Ton (Lautheit, lange Pausen), schwarze Bilder und das Sprechtempo.
"fehler" blockieren das Posten, "hinweise" nicht.

  python3 engine/selfcheck.py out/<id>/reel.mp4 [--max-seconds 50] [--preview]
"""
import json
import os
import re
import subprocess
import sys

W, H = 1080, 1920
MAX_BYTES = 300 * 1024 * 1024  # Grenze der Instagram-Schnittstelle fuer Reels
MIN_SEC = 10


def _ffprobe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt:format=duration,size",
                          "-of", "json", path], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def _ffmpeg_log(path, af=None, vf=None):
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", path]
    if af:
        cmd += ["-map", "0:a:0", "-af", af]
    if vf:
        cmd += ["-map", "0:v:0", "-vf", vf]
    cmd += ["-f", "null", "-"]
    return subprocess.run(cmd, capture_output=True, text=True).stderr


def check_video(path, max_seconds=None, preview=False):
    fehler, hinweise, werte = [], [], {}
    if not os.path.exists(path):
        return {"ok": False, "fehler": [f"Video fehlt: {path}"], "hinweise": [], "werte": {}}

    info = _ffprobe(path)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    dur = float(info["format"]["duration"])
    size = int(info["format"]["size"])
    werte.update(dauer=round(dur, 1), groesse_mb=round(size / 1e6, 1))

    # Format
    if not v:
        fehler.append("Keine Videospur")
    else:
        num, den = (int(x) for x in v["r_frame_rate"].split("/"))
        fps = num / den if den else 0
        werte.update(aufloesung=f"{v['width']}x{v['height']}", fps=round(fps, 2))
        if not preview and (v["width"], v["height"]) != (W, H):
            fehler.append(f"Auflösung {v['width']}x{v['height']} statt {W}x{H}")
        if abs(v["width"] / v["height"] - 9 / 16) > 0.01:
            fehler.append("Kein Hochformat 9:16")
        if v["codec_name"] != "h264" or v.get("pix_fmt") != "yuv420p":
            fehler.append(f"Videoformat {v['codec_name']}/{v.get('pix_fmt')} statt h264/yuv420p")
        if not 23 <= fps <= 60:
            fehler.append(f"Bildrate {fps:.1f} außerhalb 23-60")
    if not a:
        fehler.append("Keine Tonspur")
    elif a["codec_name"] != "aac":
        fehler.append(f"Tonformat {a['codec_name']} statt aac")

    # Laenge und Groesse
    if dur < MIN_SEC:
        fehler.append(f"Zu kurz ({dur:.1f} s)")
    if max_seconds:
        if dur > max_seconds + 8:
            fehler.append(f"Zu lang: {dur:.0f} s bei Ziel {max_seconds} s")
        elif dur > max_seconds + 2:
            hinweise.append(f"Länger als Ziel: {dur:.0f} s bei {max_seconds} s")
    if size > MAX_BYTES:
        fehler.append(f"Datei zu groß ({size / 1e6:.0f} MB)")

    if a:
        # Lautheit (EBU R128)
        log = _ffmpeg_log(path, af="ebur128=peak=true")
        m_i = re.findall(r"I:\s+(-?[\d.]+) LUFS", log)
        m_tp = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", log)
        if m_i:
            lufs = float(m_i[-1])
            werte["lautheit_lufs"] = lufs
            if lufs < -20 or lufs > -11:
                fehler.append(f"Lautheit {lufs:.1f} LUFS (Ziel etwa -15)")
            elif not -17.5 <= lufs <= -12.5:
                hinweise.append(f"Lautheit {lufs:.1f} LUFS leicht neben Ziel -15")
        if m_tp:
            tp = float(m_tp[-1])
            werte["spitze_dbfs"] = tp
            if tp > -0.3:
                fehler.append(f"Ton übersteuert (Spitze {tp:.1f} dBFS)")

        # Lange Pausen im Ton (nicht in den letzten 3 Sekunden)
        log = _ffmpeg_log(path, af="silencedetect=noise=-42dB:d=1.4")
        starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", log)]
        ends = re.findall(r"silence_end: (-?[\d.]+) \| silence_duration: ([\d.]+)", log)
        pausen = []
        for i, st in enumerate(starts):
            d = float(ends[i][1]) if i < len(ends) else dur - st
            if st < dur - 3:
                pausen.append((round(st, 1), round(d, 1)))
        werte["lange_pausen"] = pausen
        if any(d >= 2.5 for _, d in pausen):
            fehler.append("Lange Stille im Ton bei " + ", ".join(f"{s} s ({d} s)" for s, d in pausen if d >= 2.5))
        elif pausen:
            hinweise.append("Pause im Ton bei " + ", ".join(f"{s} s ({d} s)" for s, d in pausen))

    if v:
        # Schwarze Bilder (unser Hintergrund ist dunkel, aber nie ganz schwarz)
        log = _ffmpeg_log(path, vf="blackdetect=d=0.3:pix_th=0.02:pic_th=0.99")
        schwarz = [(round(float(s), 1), round(float(d), 1))
                   for s, d in re.findall(r"black_start:([\d.]+) black_end:[\d.]+ black_duration:([\d.]+)", log)]
        werte["schwarze_stellen"] = schwarz
        if schwarz:
            fehler.append("Schwarzes Bild bei " + ", ".join(f"{s} s" for s, _ in schwarz))

    # Sprechtempo aus dem Zeitplan
    plan = os.path.splitext(path)[0] + "_zeitplan.json"
    if os.path.exists(plan):
        tl = json.load(open(plan, encoding="utf-8"))
        schnell = []
        for b in tl:
            n = len(re.findall(r"\w+", b.get("text", "")))
            if b.get("dauer", 0) > 0 and n / b["dauer"] > 3.7:
                schnell.append(f"'{b['text'][:40]}…' ({n / b['dauer']:.1f} Wörter/s)")
        total_words = sum(len(re.findall(r"\w+", b.get("text", ""))) for b in tl)
        total_t = sum(b.get("dauer", 0) for b in tl)
        if total_t:
            werte["woerter_pro_sekunde"] = round(total_words / total_t, 2)
        if schnell:
            hinweise.append("Sehr schnell gesprochen: " + "; ".join(schnell[:3]))

    return {"ok": not fehler, "fehler": fehler, "hinweise": hinweise, "werte": werte}


if __name__ == "__main__":
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    ms = None
    if "--max-seconds" in sys.argv:
        ms = float(sys.argv[sys.argv.index("--max-seconds") + 1])
        args = [x for x in args if x != sys.argv[sys.argv.index("--max-seconds") + 1]]
    rep = check_video(args[0], ms, preview="--preview" in sys.argv)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    sys.exit(0 if rep["ok"] else 1)
