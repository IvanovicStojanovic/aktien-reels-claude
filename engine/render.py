#!/usr/bin/env python3
"""Reel-Renderer v2: JSON-Spec -> animiertes 1080x1920-Video mit Ton.

  python3 render.py spec.json out.mp4 [--audio voice.wav --durations durations.json]
  python3 render.py spec.json --lint        nur Layout pruefen (kein Video)

Neu gegenueber v1: echte Animation (einfahrende Karten, hochzaehlende Zahlen, wachsende
Balken, langsamer Zoom, Fortschrittsbalken), Untertitel mit Wort-fuer-Wort-Hervorhebung,
automatisches Einpassen aller Texte (nichts wird abgeschnitten), leise Musik und
Soundeffekte, Pruefung der Layouts vor dem Rendern, Vorschau-Video und Bildbogen.
Benoetigt: Python 3, Pillow, numpy, opencv-python-headless, ffmpeg.
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import wave

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
FPS = 30
WORDS_PER_SECOND = 2.9
MIN_BEAT = 1.6
PAD = 0.25
TAIL = 0.7            # Standbild am Ende
ENTER = 0.45          # Dauer des Einfahrens
EXIT = 0.20           # Ausblenden am Szenenende
ZOOM = 0.035          # Zoom ueber eine Szene

TOP, BOT = 365, 1185  # Inhaltsbereich (ausserhalb der Oberflaechen von Instagram)
SRC_Y = 1215
SUB_BOTTOM = 1560

COL = {
    "white": (245, 247, 250),
    "muted": (148, 163, 184),
    "teal": (255, 214, 10),
    "red": (248, 113, 113),
    "green": (74, 222, 128),
    "amber": (255, 138, 43),
}
BG_TOP = (9, 9, 12)
BG_BOT = (26, 26, 34)
CARD = (36, 36, 46)

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts")
FONT_FILES = {
    "xbold": ["Inter-ExtraBold.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "bold": ["Inter-Bold.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "semi": ["Inter-SemiBold.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
    "regular": ["Inter-Regular.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
}
_fc = {}


def font(size, weight="bold"):
    key = (int(size), weight)
    if key not in _fc:
        for p in FONT_FILES[weight]:
            p = p if os.path.isabs(p) else os.path.join(ASSETS, p)
            if os.path.exists(p):
                _fc[key] = ImageFont.truetype(p, int(size))
                break
        else:
            _fc[key] = ImageFont.load_default()
    return _fc[key]


def color(c):
    return COL.get(c, COL["white"]) if isinstance(c, str) else tuple(c)


# ----------------------------------------------------------------- Text-Hilfen
NB = "\u00a0"
_NB_RE = re.compile(r"(\d) ?(%|Prozent|Mio\.|Mrd\.)")


def nbsp(text):
    """Zahl und Einheit zusammenhalten (kein Umbruch zwischen '10,0' und '%' oder 'Mio.' und '€')."""
    text = _NB_RE.sub(lambda m: m.group(1) + NB + m.group(2), text)
    return re.sub(r"(Mio\.|Mrd\.|Prozent) (€|\$|Euro|Dollar)", lambda m: m.group(1) + NB + m.group(2), text)


def wrap(text, f, max_w):
    lines, cur = [], ""
    for w in [x for x in nbsp(text).split(" ") if x]:
        trial = (cur + " " + w).strip()
        if f.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit_lines(text, weight, sizes, max_w, max_lines):
    """Groesste Schrift aus sizes, bei der der Text in max_lines Zeilen passt."""
    for s in sizes:
        f = font(s, weight)
        lines = wrap(text, f, max_w)
        if len(lines) <= max_lines and all(f.getlength(l) <= max_w for l in lines):
            return f, lines, True
    f = font(sizes[-1], weight)
    return f, wrap(text, f, max_w)[:max_lines], False


def sizes(start, stop, step=4):
    return list(range(int(start), int(stop) - 1, -step))


class El:
    """Ein Bildelement mit Einfahr-Animation."""

    def __init__(self, x, y, img=None, stage=0, dyn=None, size=None, anim="up", delay=0.0, tick=False):
        self.x, self.y, self.stage, self.dyn, self.anim = x, y, stage, dyn, anim
        self.delay, self.tick = delay, tick
        self.img = img
        self.size = img.size if img is not None else size
        self.alpha = img.getchannel("A") if img is not None else None
        self.rgb = img.convert("RGB") if img is not None else None
        self.reveal = 0.0


def asc(f):
    return f.getmetrics()[0]


def text_img(lines, f, fill, width, gap=1.18, align="center", pad=6):
    lh = int(f.size * gap)
    img = Image.new("RGBA", (width, lh * len(lines) + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        y = pad + i * lh + asc(f)
        if align == "center":
            d.text((width // 2, y), ln, font=f, fill=fill, anchor="ms")
        else:
            d.text((0, y), ln, font=f, fill=fill, anchor="ls")
    return img


def round_box(w, h, radius, fill, outline=None, width=4):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=fill, outline=outline, width=width)
    return img


# ----------------------------------------------------------------- Zaehler
NUM_RE = re.compile(r"(\d[\d.]*(?:,\d+)?)")


def split_number(s):
    m = NUM_RE.search(s)
    if not m:
        return None
    raw = m.group(1)
    head, _, tail = raw.partition(",")
    val = float(head.replace(".", "") + ("." + tail if tail else ""))
    return s[:m.start()], val, len(tail), "." in head, s[m.end():]


def fmt_num(val, dec, thousands):
    s = f"{val:,.{dec}f}"
    s = s.replace(",", "X").replace(".", ",")
    return s.replace("X", ".") if thousands else s.replace(".", "").replace("X", "")


# ----------------------------------------------------------------- Layouts
# Jede build_*-Funktion liefert (Bloecke, Hinweise). Ein Block ist (Hoehe, Abstand, Fabrik(y)->[El]).
def blk(h, gap, make):
    return {"h": h, "gap": gap, "make": make}


def build_bignumber(sc, k):
    issues, blocks = [], []
    f, lines, ok = fit_lines(sc["label"], "semi", sizes(50 * k, 34), 900, 3)
    if not ok:
        issues.append("Beschriftung zu lang")
    timg = text_img(lines, f, COL["muted"], W)
    blocks.append(blk(timg.height, 30, lambda y, t=timg: [El(0, y, t)]))

    val = sc["value"]
    vs = sizes(340 * k, 110, 8)
    vf = font(vs[-1], "xbold")
    for s in vs:
        vf = font(s, "xbold")
        if vf.getlength(val) <= 960:
            break
    else:
        issues.append(f"Zahl '{val}' zu breit")
    vh = int(vf.size * 1.12)
    col = color(sc.get("value_color", "white"))
    parts = split_number(val)

    def make_val(y, vf=vf, vh=vh, col=col, parts=parts, val=val):
        fw = vf.getlength(val)
        x0 = int(W / 2 - fw / 2)

        def dyn(el_t):
            img = Image.new("RGBA", (W, vh), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            txt = val
            if parts:
                pre, v, dec, th, suf = parts
                p = min(1.0, max(0.0, el_t / 0.9))
                p = 1 - (1 - p) ** 3
                txt = pre + fmt_num(v * p, dec, th) + suf
            d.text((x0, int(vh * 0.85)), txt, font=vf, fill=col, anchor="ls")
            return img
        return [El(0, y, size=(W, vh), dyn=dyn, anim="pop")]
    blocks.append(blk(vh, 24, make_val))

    if sc.get("sub"):
        f2, l2, ok2 = fit_lines(sc["sub"], "bold", sizes(50 * k, 36), 900, 3)
        if not ok2:
            issues.append("Unterzeile zu lang")
        simg = text_img(l2, f2, COL["white"], W)
        blocks.append(blk(simg.height, 24, lambda y, t=simg: [El(0, y, t)]))

    for p in sc.get("pills", []):
        pf = font(54 * k, "bold")
        for s in sizes(54 * k, 34):
            pf = font(s, "bold")
            if pf.getlength(p["text"]) + 90 <= 980:
                break
        else:
            issues.append(f"Label '{p['text']}' zu breit")
        tw = int(pf.getlength(p["text"])) + 90
        c = color(p.get("color", "white"))
        ph = int(pf.size * 1.8)
        pill = round_box(tw, ph, ph // 2, (*c, 40), outline=c)
        ImageDraw.Draw(pill).text((tw // 2, ph // 2), p["text"], font=pf, fill=c, anchor="mm")
        blocks.append(blk(ph, 22, lambda y, im=pill, st=p.get("stage", 1): [
            El((W - im.width) // 2, y, im, stage=st, anim="pop", tick=True)]))
    return blocks, issues


def build_cards(sc, k):
    issues, blocks = [], []
    if sc.get("title"):
        f, lines, ok = fit_lines(sc["title"], "bold", sizes(56 * k, 40), 900, 2)
        if not ok:
            issues.append("Titel zu lang")
        timg = text_img(lines, f, COL["white"], W)
        blocks.append(blk(timg.height, 26, lambda y, t=timg: [El(0, y, t)]))
    cards = sc["cards"]
    cw, tx, tw = W - 140, 56, W - 140 - 56 - 36
    for i, c in enumerate(cards):
        bf, bl, ok = fit_lines(c["big"], "xbold", sizes(104 * k, 46), tw, 1)
        if not ok:
            bf, bl, ok = fit_lines(c["big"], "xbold", sizes(72 * k, 42), tw, 2)
        if not ok:
            issues.append(f"Karte {i + 1}: Haupttext '{c['big']}' zu lang")
        sf, sl, ok2 = fit_lines(c["small"], "semi", sizes(40 * k, 30, 2), tw, 4)
        if not ok2:
            issues.append(f"Karte {i + 1}: Zusatztext zu lang")
        bh, lh = int(bf.size * 1.08), int(sf.size * 1.3)
        ch = 30 + bh * len(bl) + 10 + lh * len(sl) + 30
        acc = color(c.get("color", "white"))
        card = round_box(cw, ch, 34, (*CARD, 255))
        d = ImageDraw.Draw(card)
        d.rounded_rectangle((0, 0, 16, ch - 1), radius=8, fill=acc)
        for j, ln in enumerate(bl):
            d.text((tx, 30 + j * bh + asc(bf)), ln, font=bf, fill=acc, anchor="ls")
        for j, ln in enumerate(sl):
            d.text((tx, 30 + bh * len(bl) + 10 + j * lh + asc(sf)), ln, font=sf, fill=COL["white"], anchor="ls")
        gap = 26
        arrow = sc.get("arrows") and i < len(cards) - 1
        if arrow:
            gap = 70
        blocks.append(blk(ch, gap, lambda y, im=card, st=c.get("stage", 0), i=i, ar=arrow: (
            [El(70, y, im, stage=st, anim="left" if i % 2 == 0 else "right", tick=True)] +
            ([El(W // 2 - 28, y + im.height + 14, _arrow_img(), stage=st + 0, anim="up", delay=0.15)] if ar else []))))
    return blocks, issues


def _arrow_img():
    img = Image.new("RGBA", (56, 44), (0, 0, 0, 0))
    ImageDraw.Draw(img).polygon([(0, 0), (56, 0), (28, 42)], fill=COL["muted"])
    return img


def build_bars(sc, k):
    issues, blocks = [], []
    f, lines, ok = fit_lines(sc["title"], "bold", sizes(56 * k, 40), 900, 2)
    if not ok:
        issues.append("Titel zu lang")
    timg = text_img(lines, f, COL["white"], W)
    blocks.append(blk(timg.height, 30, lambda y, t=timg: [El(0, y, t)]))
    rows = sc["rows"]
    vmax = max(abs(r["value"]) for r in rows) or 1
    for i, r in enumerate(rows):
        lf, ll, ok = fit_lines(r["label"], "semi", sizes(46 * k, 32), 900, 1)
        if not ok:
            issues.append(f"Balken {i + 1}: Beschriftung zu lang")
        vf = font(46 * k, "xbold")
        c = color(r.get("color", "white"))
        rh = int(lf.size * 1.2) + 14 + 58

        def make(y, r=r, lf=lf, ll=ll, vf=vf, c=c, rh=rh):
            def dyn(t):
                img = Image.new("RGBA", (W, rh), (0, 0, 0, 0))
                d = ImageDraw.Draw(img)
                d.text((90, asc(lf)), ll[0], font=lf, fill=COL["white"], anchor="ls")
                by = int(lf.size * 1.2) + 14
                d.rounded_rectangle((90, by, 90 + 640, by + 56), radius=28, fill=(255, 255, 255, 22))
                p = min(1.0, max(0.0, t / 0.8))
                p = 1 - (1 - p) ** 3
                bl = int(640 * abs(r["value"]) / vmax * p)
                if bl > 0:
                    d.rounded_rectangle((90, by, 90 + max(bl, 30), by + 56), radius=28, fill=c)
                d.text((990, by + 28), r["text"], font=vf, fill=c, anchor="rm")
                return img
            return [El(0, y, size=(W, rh), dyn=dyn, stage=r.get("stage", 0), anim="up")]
        blocks.append(blk(rh, 34, make))
    return blocks, issues


def build_question(sc, k):
    issues, blocks = [], []
    f, lines, ok = fit_lines(sc["text"], "xbold", sizes(100 * k, 56), 920, 4)
    if not ok:
        issues.append("Frage zu lang")
    timg = text_img(lines, f, COL["white"], W, gap=1.12)
    bub = Image.new("RGBA", (150, 124), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bub)
    bd.rounded_rectangle((0, 0, 149, 96), radius=34, fill=(*COL["teal"], 255))
    bd.polygon([(36, 90), (30, 123), (74, 92)], fill=COL["teal"])
    for cx in (45, 75, 105):
        bd.ellipse((cx - 8, 40, cx + 8, 56), fill=BG_TOP)
    blocks.append(blk(bub.height, 30, lambda y, im=bub: [El((W - im.width) // 2, y, im, anim="pop")]))
    blocks.append(blk(timg.height, 30, lambda y, t=timg: [El(0, y, t)]))
    if sc.get("sub"):
        f2, l2, ok2 = fit_lines(sc["sub"], "semi", sizes(56 * k, 38), 900, 2)
        simg = text_img(l2, f2, COL["teal"], W)
        blocks.append(blk(simg.height, 20, lambda y, t=simg: [El(0, y, t, stage=0, delay=0.25)]))
    return blocks, issues


def parse_marked(text):
    """'Puma *rutscht ins Minus*' -> [(wort, hervorgehoben)]."""
    out, hl = [], False
    for tok in text.split():
        start, end = tok.startswith("*"), tok.rstrip(",.;:!?").endswith("*") and len(tok.strip("*,.;:!?")) > 0
        if start:
            hl = True
        out.append((tok.replace("*", ""), hl))
        if end:
            hl = False
    return out


def build_hook(sc, k):
    """Einstieg: riesige Schlagzeile, Woerter schlagen nacheinander ein."""
    issues, blocks = [], []
    toks = parse_marked(sc["text"])
    plain = " ".join(w for w, _ in toks)
    f, lines, ok = fit_lines(plain, "xbold", sizes(150 * k, 64, 6), 940, 4)
    if not ok:
        issues.append("Schlagzeile zu lang")
    accent = color(sc.get("accent", "red"))
    if sc.get("kicker"):
        kf = font(46, "xbold")
        kw = int(kf.getlength(sc["kicker"].upper())) + 80
        kh = 78
        pill = round_box(kw, kh, 18, (*accent, 255))
        ImageDraw.Draw(pill).text((kw // 2, kh // 2), sc["kicker"].upper(), font=kf, fill=(255, 255, 255), anchor="mm")
        blocks.append(blk(kh, 34, lambda y, im=pill: [El((W - im.width) // 2, y, im, anim="slam")]))
    lh = int(f.size * 1.08)

    def make_words(y, f=f, lines=lines, lh=lh):
        els, idx = [], 0
        for li, ln in enumerate(lines):
            words = ln.split()
            space = f.getlength(" ")
            total = sum(f.getlength(w) for w in words) + space * (len(words) - 1)
            x = (W - total) / 2
            for w in words:
                hl = toks[idx][1] if idx < len(toks) else False
                ww = int(f.getlength(w)) + 24
                img = Image.new("RGBA", (ww, lh + 20), (0, 0, 0, 0))
                col = accent if hl else COL["white"]
                ImageDraw.Draw(img).text((12, asc(f) + 4), w, font=f, fill=col, anchor="ls")
                els.append(El(int(x) - 12, y + li * lh, img, anim="slam", delay=0.08 + min(0.11, 0.8 / max(1, len(toks))) * idx, tick=False))
                x += f.getlength(w) + space
                idx += 1
        return els
    blocks.append(blk(lh * len(lines), 28, make_words))
    if sc.get("sub"):
        f2, l2, ok2 = fit_lines(sc["sub"], "bold", sizes(54 * k, 38), 900, 3)
        if not ok2:
            issues.append("Unterzeile zu lang")
        simg = text_img(l2, f2, COL["teal"], W)
        blocks.append(blk(simg.height, 20, lambda y, t=simg: [El(0, y, t, delay=0.9, anim="up")]))
    hint = sc.get("hinweis", "")
    if hint:
        hf = font(34, "semi")
        hw = int(hf.getlength(hint)) + 70
        hp = round_box(hw, 62, 31, (255, 255, 255, 30))
        ImageDraw.Draw(hp).text((hw // 2, 31), hint, font=hf, fill=(214, 222, 236), anchor="mm")
        blocks.append(blk(62, 0, lambda y, im=hp: [El((W - im.width) // 2, y, im, delay=0.3, anim="up")]))
        blocks[-2]["gap"] = max(blocks[-2]["gap"], 56)
    return blocks, issues


BUILD = {"bignumber": build_bignumber, "cards": build_cards, "bars": build_bars,
         "question": build_question, "hook": build_hook}


def layout_scene(sc):
    """Waehlt die groesste Skalierung, bei der alles in den Inhaltsbereich passt."""
    region = BOT - TOP
    last = None
    for k in (1.25, 1.15, 1.07, 1.0, 0.92, 0.85, 0.78, 0.72):
        blocks, issues = BUILD[sc["type"]](sc, k)
        total = sum(b["h"] + b["gap"] for b in blocks) - (blocks[-1]["gap"] if blocks else 0)
        last = (blocks, issues, total, k)
        if total <= (region * 0.9 if k > 1.0 else region) and not issues:
            break
    blocks, issues, total, k = last
    if total > region:
        issues = issues + [f"Inhalt zu hoch ({total} > {region} Pixel)"]
    y = TOP + max(0, (region - total) // 2) - 20
    els = []
    for b in blocks:
        els += b["make"](y)
        y += b["h"] + b["gap"]
    return els, issues


# ----------------------------------------------------------------- Untertitel
def sub_layout(text):
    for s, maxl in ((54, 3), (48, 3), (44, 4), (40, 4)):
        f = font(s, "bold")
        lines = wrap(text, f, 900)
        if len(lines) <= maxl:
            return f, lines, True
    f = font(40, "bold")
    return f, wrap(text, f, 900), False


def sub_image(f, lines, active):
    """Untertitel-Kasten; active = Index des gesprochenen Worts (-1: keins)."""
    lh = int(f.size * 1.3)
    h = lh * len(lines) + 50
    box = round_box(W - 120, h, 34, (4, 7, 16, 222))
    d = ImageDraw.Draw(box)
    space = f.getlength(" ")
    n = 0
    for i, ln in enumerate(lines):
        words = ln.split()
        total = sum(f.getlength(w) for w in words) + space * (len(words) - 1)
        x = (box.width - total) / 2
        for w in words:
            if n < active:
                fill = COL["white"]
            elif n == active:
                fill = COL["teal"]
            else:
                fill = (136, 147, 166)
            d.text((x, 25 + i * lh + asc(f)), w, font=f, fill=fill, anchor="ls")
            x += f.getlength(w) + space
            n += 1
    return box


def lint_spec(spec):
    """Liste von Layout-Problemen (leer = alles passt). Rendert keine Bilder."""
    probs = []
    for i, sc in enumerate(spec["scenes"], 1):
        try:
            _, issues = layout_scene(sc)
        except Exception as e:
            issues = [f"Layout nicht berechenbar: {e}"]
        probs += [f"Szene {i}: {m}" for m in issues]
        if sc["type"] not in ("question", "hook"):
            for b in sc["beats"]:
                if not sub_layout(b["say"])[2]:
                    probs.append(f"Szene {i}: Sprechtext zu lang für Untertitel ({len(b['say'].split())} Wörter)")
        src = sc.get("source", "")
        if src and font(28, "regular").getlength(src) > 2 * 940:
            probs.append(f"Szene {i}: Quellenzeile zu lang")
    return probs


# ----------------------------------------------------------------- Ton
def make_fx(total, sfx_times, path, sr=44100):
    import numpy as np
    n = int((total + 0.5) * sr)
    out = np.zeros(n, dtype=np.float64)
    t = np.arange(n) / sr
    # Musikbett: ruhige Akkorde, sehr leise
    chords = [(110.0, 164.81, 220.0, 261.63), (87.31, 130.81, 174.61, 220.0),
              (130.81, 196.0, 261.63, 329.63), (98.0, 146.83, 196.0, 246.94)]
    seg = 4.0
    for ci, ch in enumerate(chords * (int(total / (seg * 4)) + 2)):
        t0 = ci * seg
        if t0 > total + 1:
            break
        i0, i1 = int(t0 * sr), min(n, int((t0 + seg + 1.0) * sr))
        tt = t[i0:i1] - t0
        env = np.minimum(1, tt / 1.0) * np.minimum(1, (seg + 1.0 - tt) / 1.0)
        sig = sum(np.sin(2 * np.pi * f * tt) + 0.5 * np.sin(2 * np.pi * (f * 1.004) * tt) for f in ch)
        out[i0:i1] += 0.0055 * env * sig * (0.85 + 0.15 * np.sin(2 * np.pi * 0.25 * tt))
    fade = np.minimum(1, t / 1.5) * np.minimum(1, np.maximum(0, (total + 0.5 - t)) / 1.5)
    out *= fade
    rng = np.random.default_rng(7)
    for st, kind in sfx_times:
        i = int(st * sr)
        if kind == "boom":
            m = int(0.7 * sr)
            tt = np.arange(m) / sr
            s = 0.34 * np.sin(2 * np.pi * (58 - 18 * np.minimum(1, tt / 0.5)) * tt) * np.exp(-tt * 6.5)
            nz = rng.normal(size=int(0.25 * sr))
            nz = np.convolve(nz, np.ones(14) / 14, mode="same") * 2.0
            s[:len(nz)] += 0.12 * nz * np.exp(-np.arange(len(nz)) / sr * 14)
        elif kind == "tick":
            m = int(0.14 * sr)
            tt = np.arange(m) / sr
            s = 0.07 * np.sin(2 * np.pi * 1180 * tt) * np.exp(-tt * 38)
        else:
            m = int(0.30 * sr)
            tt = np.arange(m) / sr
            noise = rng.normal(size=m)
            noise = np.convolve(noise, np.ones(28) / 28, mode="same") * 3.2
            s = 0.11 * noise * np.sin(np.pi * np.minimum(1, tt / 0.30)) ** 2
        j = min(n, i + len(s))
        if j > i:
            out[i:j] += s[:j - i]
    out = np.clip(out, -0.9, 0.9)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((out * 32767).astype("<i2").tobytes())


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def probe_duration(path):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).decode().strip())


def ease(p):
    p = min(1.0, max(0.0, p))
    return 1 - (1 - p) ** 3


# ----------------------------------------------------------------- Hauptprogramm
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--audio")
    ap.add_argument("--durations")
    ap.add_argument("--workdir", default="_work")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--lint", action="store_true")
    ap.add_argument("--no-music", action="store_true")
    a = ap.parse_args()

    spec = json.load(open(a.spec, encoding="utf-8"))
    if a.lint or not a.out:
        probs = lint_spec(spec)
        print("\n".join(probs) if probs else "Layout ok")
        return 1 if probs else 0

    import numpy as np
    import cv2

    # ---- Zeitplan
    beats = []
    for si, sc in enumerate(spec["scenes"]):
        for b in sc["beats"]:
            dur = max(MIN_BEAT, len(b["say"].split()) / WORDS_PER_SECOND + PAD)
            beats.append({"scene": si, "say": b["say"], "stage": b.get("stage", 0), "dur": dur})
    if a.durations:
        durs = json.load(open(a.durations))
        if len(durs) != len(beats):
            raise SystemExit(f"durations: {len(durs)} Werte, aber {len(beats)} Beats")
        for b, d in zip(beats, durs):
            b["dur"] = d
    elif a.audio:
        k = (probe_duration(a.audio) + 0.4) / sum(b["dur"] for b in beats)
        for b in beats:
            b["dur"] *= k
    t = 0.0
    for b in beats:
        b["start"] = t
        t += b["dur"]
    speech_end = t
    total = t + TAIL
    nframes = int(math.ceil(total * FPS))

    scenes = []
    for si, sc in enumerate(spec["scenes"]):
        bs = [b for b in beats if b["scene"] == si]
        els, issues = layout_scene(sc)
        start, end = bs[0]["start"], bs[-1]["start"] + bs[-1]["dur"]
        if si == len(spec["scenes"]) - 1:
            end = total
        for ei, el in enumerate(els):
            first = next((b for b in bs if b["stage"] >= el.stage), bs[0]) if el.stage else bs[0]
            el.reveal = first["start"] + el.delay + (0.05 if el.stage == 0 else 0.0)
            if el.stage == 0 and ei:
                el.reveal += min(0.12 * ei, 0.5)
        src = sc.get("source", "")
        src_img = None
        if src:
            sf = font(28, "regular")
            lines = wrap(src, sf, 940)
            if len(lines) > 2:
                sf = font(24, "regular")
                lines = wrap(src, sf, 960)[:2]
            src_img = text_img(lines, sf, COL["muted"], W, gap=1.3)
        scenes.append({"els": els, "bs": bs, "start": start, "end": end, "src": src_img,
                       "type": sc["type"], "issues": issues})
    probs = [p for s in scenes for p in s["issues"]]
    if probs:
        print("Layout-Hinweise:", "; ".join(probs), file=sys.stderr)

    # ---- Untertitel vorbereiten
    sub_cache = {}
    for b in beats:
        f, lines, _ = sub_layout(b["say"])
        words = b["say"].split()
        weights = [len(w.strip(".,;:!?\"'()")) + 1.5 for w in words]
        b["sub"] = (f, lines, words, weights)

    def sub_at(b, tb):
        f, lines, words, weights = b["sub"]
        span = max(0.4, b["dur"] - 0.30)
        x = min(span, max(0.0, tb - 0.05)) / span * sum(weights)
        acc, idx = 0.0, -1
        for i, w in enumerate(weights):
            acc += w
            idx = i
            if x <= acc:
                break
        if tb < 0.05:
            idx = -1
        key = (id(b), idx)
        if key not in sub_cache:
            sub_cache[key] = sub_image(f, lines, idx)
        return sub_cache[key]

    # ---- Hintergrund
    pw, ph = W + 240, H + 240
    yy = np.linspace(0, 1, ph)[:, None, None]
    top, bot = np.array(BG_TOP)[None, None, :], np.array(BG_BOT)[None, None, :]
    bg = top * (1 - yy) + bot * yy
    gy, gx = np.mgrid[0:ph, 0:pw]
    for (cx, cy, rad, rgb, amp) in ((260, 520, 620, (255, 200, 0), 0.16), (880, 1450, 720, (220, 38, 38), 0.20)):
        g = np.exp(-(((gx - cx) ** 2 + (gy - cy) ** 2) / (2 * rad ** 2)))[:, :, None]
        bg = bg + g * np.array(rgb)[None, None, :] * amp * 0.55
    bg[::120, :, :] += 5
    bg[:, ::120, :] += 5
    bg = np.clip(bg, 0, 255).astype(np.uint8)

    tag = spec.get("tag", "")
    tag_img = Image.new("RGBA", (W, 60), (0, 0, 0, 0))
    td = ImageDraw.Draw(tag_img)
    td.rounded_rectangle((70, 22, 96, 34), radius=6, fill=COL["teal"])
    td.text((112, 28), tag.upper(), font=font(34, "bold"), fill=COL["muted"], anchor="lm")

    dis_txt = spec.get("hinweis", "Keine Anlageberatung")
    dis_f = font(28, "semi")
    dis_w = int(dis_f.getlength(dis_txt)) + 56
    dis_img = round_box(dis_w, 46, 23, (255, 255, 255, 34))
    ImageDraw.Draw(dis_img).text((dis_w // 2, 23), dis_txt, font=dis_f, fill=(205, 211, 224), anchor="mm")

    # ---- Ton vorbereiten
    sfx = []
    for s in scenes:
        sfx.append((s["start"], "boom" if s["type"] == "hook" else "whoosh"))
        for el in s["els"]:
            if el.tick and el.reveal > s["start"] + 0.2:
                sfx.append((el.reveal, "tick"))
    os.makedirs(a.workdir, exist_ok=True)
    fx_path = os.path.join(a.workdir, "fx.wav")
    if not a.no_music:
        make_fx(total, sfx, fx_path)

    base = os.path.splitext(a.out)[0]
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    ins = 1
    filt = []
    if a.audio and not a.no_music:
        cmd += ["-i", a.audio, "-i", fx_path]
        filt = ["[1:a]aresample=44100,highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=5:release=80,"
                "volume=1.0[v]", "[2:a]volume=1.0[m]", "[v][m]amix=inputs=2:normalize=0:duration=longest[x]",
                "[x]loudnorm=I=-15:TP=-1.5:LRA=9,apad=pad_dur=1[aout]"]
    elif a.audio:
        cmd += ["-i", a.audio]
        filt = ["[1:a]aresample=44100,highpass=f=70,acompressor=threshold=-20dB:ratio=3,"
                "loudnorm=I=-15:TP=-1.5:LRA=9,apad=pad_dur=1[aout]"]
    elif not a.no_music:
        cmd += ["-i", fx_path]
        filt = ["[1:a]aresample=44100[aout]"]
    if filt:
        cmd += ["-filter_complex", ";".join(filt), "-map", "0:v", "-map", "[aout]",
                "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}"]
    else:
        cmd += ["-an"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", a.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    thumbs = {}
    sheet_marks = {}
    for b in beats:
        sheet_marks[int((b["start"] + min(b["dur"] * 0.8, 2.0)) * FPS)] = b["say"]

    scene_i = 0
    for fr in range(nframes):
        tm = fr / FPS
        while scene_i < len(scenes) - 1 and tm >= scenes[scene_i]["end"] - 1e-6:
            scene_i += 1
        s = scenes[scene_i]
        ox = int(120 + 60 * math.sin(tm * 0.35))
        oy = int(120 + 80 * math.cos(tm * 0.27))
        frame = Image.fromarray(bg[oy:oy + H, ox:ox + W])

        # Ausblenden am Szenenende (ausser letzte Szene)
        out_mult = 1.0
        if scene_i < len(scenes) - 1:
            out_mult = min(1.0, max(0.0, (s["end"] - tm) / EXIT))

        def put(el, a_mult, dx, dy, img):
            if a_mult <= 0.01:
                return
            alpha = img.getchannel("A")
            if a_mult < 0.995:
                alpha = alpha.point([int(i * a_mult) for i in range(256)])
            frame.paste(img.convert("RGB"), (int(el.x + dx), int(el.y + dy)), alpha)

        for el in s["els"]:
            el_t = tm - el.reveal
            if el_t < 0:
                continue
            p = ease(el_t / ENTER)
            dx = dy = 0
            if el.anim == "up":
                dy = int((1 - p) * 46)
            elif el.anim == "left":
                dx = int(-(1 - p) * 220)
            elif el.anim == "right":
                dx = int((1 - p) * 220)
            elif el.anim == "pop":
                dy = int((1 - p) * 24)
            img = el.dyn(el_t) if el.dyn else el.img
            if el.anim == "slam":
                q = min(1.0, el_t / 0.18)
                sc_ = 1.0 + 0.38 * (1 - ease(q))
                if sc_ > 1.004:
                    nw, nh = int(img.width * sc_), int(img.height * sc_)
                    dx, dy = -(nw - img.width) // 2, -(nh - img.height) // 2
                    img = img.resize((nw, nh), Image.BILINEAR)
                put(el, min(1.0, el_t / 0.08) * out_mult, dx, dy, img)
                continue
            put(el, p * out_mult, dx, dy, img)
        if s["src"] is not None:
            e = type("E", (), {"x": 0, "y": SRC_Y})
            put(e, ease((tm - s["start"] - 0.3) / 0.4) * out_mult, 0, 0, s["src"])

        # Zoom ueber die Szene
        prog = (tm - s["start"]) / max(0.1, s["end"] - s["start"])
        z = 1.0 + ZOOM * min(1.0, max(0.0, prog))
        if s["type"] == "hook":
            z += 0.09 * (1 - ease((tm - s["start"]) / 0.55))
        arr = np.asarray(frame)
        big = cv2.resize(arr, (int(W * z), int(H * z)), interpolation=cv2.INTER_LINEAR)
        cx, cy = (big.shape[1] - W) // 2, (big.shape[0] - H) // 2
        frame = Image.fromarray(big[cy:cy + H, cx:cx + W])

        if s["type"] == "hook" and tm - s["start"] < 0.22:
            fl = 1 - (tm - s["start"]) / 0.22
            frame = Image.blend(frame, Image.new("RGB", (W, H), (255, 255, 255)), 0.55 * fl)

        # Rahmen: Tag, Fortschritt, Untertitel
        frame.paste(tag_img.convert("RGB"), (0, 290), tag_img.getchannel("A"))
        if dis_txt:
            frame.paste(dis_img.convert("RGB"), ((W - dis_w) // 2, 192), dis_img.getchannel("A"))
        d = ImageDraw.Draw(frame)
        d.rounded_rectangle((60, 262, W - 60, 268), radius=3, fill=(255, 255, 255))
        d.rounded_rectangle((60, 262, W - 60, 268), radius=3, fill=(52, 52, 60))
        pw_ = int((W - 120) * min(1.0, tm / total))
        if pw_ > 6:
            d.rounded_rectangle((60, 262, 60 + pw_, 268), radius=3, fill=COL["teal"])
        beat = next((b for b in reversed(s["bs"]) if tm >= b["start"] - 1e-6), s["bs"][0])
        if s["type"] not in ("question", "hook") and tm < speech_end:
            si_ = sub_at(beat, tm - beat["start"])
            frame.paste(si_.convert("RGB"), (60, SUB_BOTTOM - si_.height), si_.getchannel("A"))

        proc.stdin.write(frame.tobytes())
        if fr in sheet_marks:
            thumbs[fr] = frame.resize((270, 480), Image.LANCZOS)

    proc.stdin.close()
    if proc.wait() != 0:
        raise SystemExit("ffmpeg fehlgeschlagen")

    # Vorschau (klein) und Bildbogen
    subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", a.out, "-vf", "scale=540:960",
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-c:a", "aac",
                           "-b:a", "96k", "-movflags", "+faststart", base + "_vorschau.mp4"])
    if thumbs:
        keys = sorted(thumbs)
        cols = min(5, len(keys))
        rows = (len(keys) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * 270, rows * 480))
        for i, kf in enumerate(keys):
            sheet.paste(thumbs[kf], ((i % cols) * 270, (i // cols) * 480))
        sheet.save(base + "_bogen.jpg", quality=85)

    srt, tl = [], []
    for i, b in enumerate(beats, 1):
        srt.append(f"{i}\n{srt_time(b['start'])} --> {srt_time(b['start'] + b['dur'])}\n{b['say']}\n")
        tl.append({"start": round(b["start"], 2), "dauer": round(b["dur"], 2), "text": b["say"]})
    open(base + ".srt", "w", encoding="utf-8").write("\n".join(srt))
    json.dump(tl, open(base + "_zeitplan.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not a.keep:
        import shutil
        shutil.rmtree(a.workdir, ignore_errors=True)
    print(f"fertig: {a.out}  ({total:.1f} s, {len(beats)} Beats, {nframes} Bilder)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
