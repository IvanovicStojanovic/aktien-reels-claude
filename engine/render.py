#!/usr/bin/env python3
"""Reel-Renderer: JSON-Spec -> 1080x1920 MP4 (Grafiken, Untertitel, weiche Uebergaenge).

Aufruf:
  python3 render.py spec.json out.mp4 [--audio stimme.mp3] [--workdir tmp] [--keep]

Mit --audio werden die Szenen-Dauern so skaliert, dass das Video zur Stimme passt.
Ohne Audio entsteht ein stummes Video mit geschaetzten Sprechzeiten.
Benoetigt: Python 3, Pillow, ffmpeg.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
FPS = 30
TRANSITION_FRAMES = 6
WORDS_PER_SECOND = 2.9
MIN_BEAT = 1.6
PAD = 0.25

COL = {
    "white": (245, 247, 250),
    "muted": (148, 163, 184),
    "teal": (45, 212, 191),
    "red": (248, 113, 113),
    "green": (74, 222, 128),
    "amber": (251, 191, 36),
}
BG_TOP = (9, 14, 27)
BG_BOT = (24, 38, 70)
CARD = (30, 42, 74)

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts")
FONT_FILES = {
    "xbold": [os.path.join(ASSETS, "Inter-ExtraBold.otf"), "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "bold": [os.path.join(ASSETS, "Inter-Bold.otf"), "/usr/share/fonts/opentype/inter/Inter-Bold.otf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "semi": [os.path.join(ASSETS, "Inter-SemiBold.otf"), "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
    "regular": [os.path.join(ASSETS, "Inter-Regular.otf"), "/usr/share/fonts/opentype/inter/Inter-Regular.otf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
}
_font_cache = {}


def font(size, weight="bold"):
    key = (size, weight)
    if key not in _font_cache:
        for path in FONT_FILES[weight]:
            if os.path.exists(path):
                _font_cache[key] = ImageFont.truetype(path, size)
                break
        else:
            _font_cache[key] = ImageFont.load_default()
    return _font_cache[key]


def color(name_or_rgb):
    if isinstance(name_or_rgb, str):
        return COL.get(name_or_rgb, COL["white"])
    return tuple(name_or_rgb)


_bg = None


def background():
    global _bg
    if _bg is None:
        mask = Image.linear_gradient("L").resize((W, H))
        top = Image.new("RGB", (W, H), BG_TOP)
        bot = Image.new("RGB", (W, H), BG_BOT)
        _bg = Image.composite(bot, top, mask).convert("RGBA")
    return _bg.copy()


def wrap(text, fnt, max_w):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if fnt.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def text_block(d, text, cx, y, fnt, fill, max_w, line_gap=1.18, anchor_top=True):
    """Zentrierter, umbrochener Text. Gibt die Hoehe zurueck."""
    lines = wrap(text, fnt, max_w)
    lh = int(fnt.size * line_gap)
    for i, ln in enumerate(lines):
        d.text((cx, y + i * lh), ln, font=fnt, fill=fill, anchor="mt")
    return lh * len(lines)


def fit_font(text, weight, start, max_w, min_size=60):
    size = start
    while size > min_size and font(size, weight).getlength(text) > max_w:
        size -= 6
    return font(size, weight)


def rrect(img, box, radius, fill):
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).rounded_rectangle(box, radius=radius, fill=fill)
    return Image.alpha_composite(img, ov)


def chrome(img, tag, source, subtitle):
    """Rahmen: Tag oben, Quelle, Untertitel unten."""
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((70, 178, 94, 188), radius=5, fill=COL["teal"])
    d.text((110, 183), tag.upper(), font=font(34, "bold"), fill=COL["muted"], anchor="lm")
    if source:
        d.text((W // 2, 1215), source, font=font(30, "regular"), fill=COL["muted"], anchor="mm")
    if subtitle:
        f = font(54, "bold")
        lines = wrap(subtitle, f, 880)
        lh = 70
        if len(lines) > 3:
            f = font(46, "bold")
            lines = wrap(subtitle, f, 900)[:5]
            lh = 60
        h = lh * len(lines) + 56
        bottom = 1575
        top = bottom - h
        img = rrect(img, (60, top, W - 60, bottom), 36, (5, 8, 18, 215))
        d = ImageDraw.Draw(img)
        for i, ln in enumerate(lines):
            d.text((W // 2, top + 28 + i * lh), ln, font=f, fill=COL["white"], anchor="mt")
    return img


def draw_bignumber(img, sc, stage):
    d = ImageDraw.Draw(img)
    y = 470
    y += text_block(d, sc["label"], W // 2, y, font(52, "semi"), COL["muted"], 900) + 40
    val = sc["value"]
    f = fit_font(val, "xbold", 330, 960)
    d.text((W // 2, y + f.size // 2 + 10), val, font=f, fill=color(sc.get("value_color", "white")), anchor="mm")
    y += f.size + 60
    if sc.get("sub"):
        y += text_block(d, sc["sub"], W // 2, y, font(52, "bold"), COL["white"], 900) + 30
    for p in sc.get("pills", []):
        if stage < p.get("stage", 1):
            continue
        pf = font(54, "bold")
        tw = int(pf.getlength(p["text"])) + 90
        box = (W // 2 - tw // 2, y, W // 2 + tw // 2, y + 96)
        img = rrect(img, box, 48, (*color(p.get("color", "white")), 38))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle(box, radius=48, outline=color(p.get("color", "white")), width=4)
        d.text((W // 2, y + 48), p["text"], font=pf, fill=color(p.get("color", "white")), anchor="mm")
        y += 118
    return img


def draw_bars(img, sc, stage):
    d = ImageDraw.Draw(img)
    y = 330
    y += text_block(d, sc["title"], W // 2, y, font(52, "bold"), COL["white"], 900) + 40
    rows = sc["rows"]
    vmax = max(abs(r["value"]) for r in rows)
    for i, r in enumerate(rows):
        if stage < r.get("stage", 0):
            continue
        c = color(r.get("color", "white"))
        d.text((90, y), r["label"], font=font(46, "semi"), fill=COL["white"], anchor="lt")
        by = y + 64
        blen = int(700 * abs(r["value"]) / vmax)
        d.rounded_rectangle((90, by, 90 + 700, by + 56), radius=28, fill=(255, 255, 255, 18))
        d.rounded_rectangle((90, by, 90 + max(blen, 30), by + 56), radius=28, fill=c)
        d.text((990, by + 28), r["text"], font=font(48, "xbold"), fill=c, anchor="rm")
        y += 160
    return img


def draw_cards(img, sc, stage):
    d = ImageDraw.Draw(img)
    compact = len(sc["cards"]) > 2
    y = 300 if compact else 430
    if sc.get("title"):
        y += text_block(d, sc["title"], W // 2, y, font(52, "bold"), COL["white"], 900) + 30
    cards = [c for c in sc["cards"] if stage >= c.get("stage", 0)]
    for i, c in enumerate(cards):
        sf = font(36 if compact else 40, "semi")
        lg = 46 if compact else 52
        bf = fit_font(c["big"], "xbold", 88 if compact else 104, 860, 60)
        small_lines = wrap(c["small"], sf, 820)
        h = 28 + bf.size + 16 + lg * len(small_lines) + 30
        box = (70, y, W - 70, y + h)
        img = rrect(img, box, 36, (*CARD, 255))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((70, y, 86, y + h), radius=8, fill=color(c.get("color", "white")))
        d.text((120, y + 28), c["big"], font=bf, fill=color(c.get("color", "white")), anchor="lt")
        for j, ln in enumerate(small_lines):
            d.text((120, y + 28 + bf.size + 16 + j * lg), ln, font=sf, fill=COL["white"], anchor="lt")
        y += h
        gap = 30
        if sc.get("arrows") and i == 0 and len(cards) > 1:
            d.polygon([(W // 2 - 26, y + 6), (W // 2 + 26, y + 6), (W // 2, y + 46)], fill=COL["muted"])
            gap = 56
        y += gap
    return img


def draw_question(img, sc, stage):
    d = ImageDraw.Draw(img)
    y = 420
    y += text_block(d, sc["text"], W // 2, y, font(92, "xbold"), COL["white"], 900, 1.12) + 40
    if sc.get("sub"):
        y += text_block(d, sc["sub"], W // 2, y, font(54, "semi"), COL["teal"], 900) + 40
    y = 905
    for ln in sc.get("lines", []):
        y += text_block(d, ln, W // 2, y, font(32, "regular"), COL["muted"], 940, 1.25) + 12
    return img


DRAW = {"bignumber": draw_bignumber, "bars": draw_bars, "cards": draw_cards, "question": draw_question}


def render_beat(spec, sc, beat):
    img = background()
    img = DRAW[sc["type"]](img, sc, beat.get("stage", 0))
    img = chrome(img, spec.get("tag", ""), sc.get("source", ""), beat["say"])
    return img.convert("RGB")


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def probe_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path])
    return float(out.decode().strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("out")
    ap.add_argument("--audio")
    ap.add_argument("--durations", help="JSON-Liste mit Sekunden je Beat (aus tts.py)")
    ap.add_argument("--workdir", default="_work")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()

    spec = json.load(open(a.spec, encoding="utf-8"))
    os.makedirs(a.workdir, exist_ok=True)

    beats = []
    for sc in spec["scenes"]:
        for b in sc["beats"]:
            words = len(b["say"].split())
            dur = max(MIN_BEAT, words / WORDS_PER_SECOND + PAD)
            beats.append((sc, b, dur))

    total = sum(b[2] for b in beats)
    if a.durations:
        durs = json.load(open(a.durations))
        if len(durs) != len(beats):
            raise SystemExit(f"durations: {len(durs)} Werte, aber {len(beats)} Beats")
        beats = [(s, b, d) for (s, b, _), d in zip(beats, durs)]
        total = sum(durs)
    elif a.audio:
        target = probe_duration(a.audio) + 0.4
        k = target / total
        beats = [(s, b, d * k) for s, b, d in beats]
        total = target

    # Standbilder rendern
    imgs = []
    for i, (sc, b, d) in enumerate(beats):
        im = render_beat(spec, sc, b)
        p = os.path.join(a.workdir, f"beat_{i:03d}.png")
        im.save(p)
        imgs.append((p, im, d))

    # Liste mit Haltezeiten und Ueberblendungen
    lines = []
    tdur = 1.0 / FPS
    for i, (p, im, d) in enumerate(imgs):
        hold = d - (TRANSITION_FRAMES * tdur if i < len(imgs) - 1 else 0)
        lines.append(f"file '{os.path.abspath(p)}'\nduration {hold:.4f}")
        if i < len(imgs) - 1:
            nxt = imgs[i + 1][1]
            for t in range(1, TRANSITION_FRAMES + 1):
                fr = Image.blend(im, nxt, t / (TRANSITION_FRAMES + 1))
                fp = os.path.join(a.workdir, f"tr_{i:03d}_{t}.png")
                fr.save(fp, compress_level=1)
                lines.append(f"file '{os.path.abspath(fp)}'\nduration {tdur:.4f}")
    lines.append(f"file '{os.path.abspath(imgs[-1][0])}'")
    lst = os.path.join(a.workdir, "list.txt")
    open(lst, "w").write("\n".join(lines) + "\n")

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst]
    if a.audio:
        cmd += ["-i", a.audio]
    cmd += ["-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-movflags", "+faststart"]
    if a.audio:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
    else:
        cmd += ["-an"]
    cmd += [a.out]
    subprocess.check_call(cmd)

    # Untertitel-Datei und Zeitplan
    t = 0.0
    srt, tl = [], []
    for i, (sc, b, d) in enumerate(beats, 1):
        srt.append(f"{i}\n{srt_time(t)} --> {srt_time(t + d)}\n{b['say']}\n")
        tl.append({"start": round(t, 2), "dauer": round(d, 2), "text": b["say"]})
        t += d
    base = os.path.splitext(a.out)[0]
    open(base + ".srt", "w", encoding="utf-8").write("\n".join(srt))
    json.dump(tl, open(base + "_zeitplan.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not a.keep:
        shutil.rmtree(a.workdir, ignore_errors=True)
    print(f"fertig: {a.out}  ({total:.1f} s, {len(beats)} Beats)")


if __name__ == "__main__":
    sys.exit(main())
