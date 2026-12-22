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
WORDS_PER_SECOND = 3.2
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
    for i, c in enumerate(cards):
        ph = c.get("photo") if (c.get("photo") or {}).get("resolved") else None
        ps = int(170 * min(1.0, k)) if ph else 0  # Portraet rechts auf der Karte
        cw, tx = W - 140, 56
        tw = cw - tx - 36 - (ps + 24 if ph else 0)
        bf, bl, ok = fit_lines(c["big"], "xbold", sizes(104 * k, 46), tw, 1)
        if not ok:
            bf, bl, ok = fit_lines(c["big"], "xbold", sizes(72 * k, 42), tw, 2)
        if not ok:
            issues.append(f"Karte {i + 1}: Haupttext '{c['big']}' zu lang")
        sf, sl, ok2 = fit_lines(c["small"], "semi", sizes(40 * k, 30, 2), tw, 4)
        if not ok2:
            issues.append(f"Karte {i + 1}: Zusatztext zu lang")
        bh, lh = int(bf.size * 1.08), int(sf.size * 1.3)
        ch = max(30 + bh * len(bl) + 10 + lh * len(sl) + 30, ps + 40 if ph else 0)
        acc = color(c.get("color", "white"))
        card = round_box(cw, ch, 34, (*CARD, 255))
        d = ImageDraw.Draw(card)
        if ph:
            try:
                src_im = Image.open(ph["file"]).convert("RGB")
                # Gesicht sitzt meist im oberen Drittel: quadratisch von oben zuschneiden
                side = min(src_im.width, src_im.height)
                top = 0 if src_im.height > src_im.width else (src_im.height - side) // 2
                left = (src_im.width - side) // 2
                face = src_im.crop((left, top, left + side, top + side)).resize((ps, ps), Image.LANCZOS)
                mask = Image.new("L", (ps, ps), 0)
                ImageDraw.Draw(mask).ellipse((0, 0, ps - 1, ps - 1), fill=255)
                px, py = cw - ps - 26, (ch - ps) // 2
                d.ellipse((px - 5, py - 5, px + ps + 4, py + ps + 4), fill=acc)
                card.paste(face, (px, py), mask)
            except Exception as e:  # noqa: BLE001
                issues.append(f"Karte {i + 1}: Foto nicht lesbar ({e})")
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
    f, lines, ok = fit_lines(plain, "xbold", sizes(150 * k, 64, 6), 920, 4)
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
                els.append(El(int(x) - 12, y + li * lh, img, anim="slam", delay=min(0.07, 0.5 / max(1, len(toks))) * idx, tick=False))
                x += f.getlength(w) + space
                idx += 1
        return els
    blocks.append(blk(lh * len(lines), 28, make_words))
    if sc.get("sub"):
        f2, l2, ok2 = fit_lines(sc["sub"], "bold", sizes(54 * k, 38), 900, 3)
        if not ok2:
            issues.append("Unterzeile zu lang")
        simg = text_img(l2, f2, COL["teal"], W)
        blocks.append(blk(simg.height, 20, lambda y, t=simg: [El(0, y, t, delay=0.6, anim="up")]))
    hint = sc.get("hinweis", "")
    if hint:
        hf = font(34, "semi")
        hw = int(hf.getlength(hint)) + 70
        hp = round_box(hw, 62, 31, (255, 255, 255, 30))
        ImageDraw.Draw(hp).text((hw // 2, 31), hint, font=hf, fill=(214, 222, 236), anchor="mm")
        blocks.append(blk(62, 0, lambda y, im=hp: [El((W - im.width) // 2, y, im, delay=0.3, anim="up")]))
        blocks[-2]["gap"] = max(blocks[-2]["gap"], 56)
    return blocks, issues


# ----------------------------------------------------------------- Bildmaterial (engine/media.py)
MEDIA_TOP, MEDIA_BOT = 372, 1262
YELLOW = (255, 214, 10)


def ease_io(p):
    p = min(1.0, max(0.0, p))
    return p * p * (3 - 2 * p)


def _np():
    import numpy as np
    import cv2
    return np, cv2


def cover(img, w, h):
    """Bild so skalieren und zuschneiden, dass es w x h ganz füllt."""
    s = max(w / img.width, h / img.height)
    im = img.resize((max(w, int(img.width * s + 0.5)), max(h, int(img.height * s + 0.5))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def rounded_mask(w, h, r):
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=255)
    return m


def source_pill(text, icon=None, dark=True):
    f = font(30, "semi")
    iw = 44 if icon else 0
    pw = int(f.getlength(text)) + 48 + (iw + 12 if icon else 0)
    pill = round_box(pw, 60, 30, (8, 9, 14, 215) if dark else (255, 255, 255, 235))
    x = 24
    if icon:
        try:
            ic = Image.open(icon).convert("RGBA").resize((iw, iw), Image.LANCZOS)
            pill.paste(ic, (x, 8), ic)
            x += iw + 12
        except Exception:
            pass
    ImageDraw.Draw(pill).text((x, 30), text, font=f, fill=(240, 242, 246) if dark else (20, 20, 24), anchor="lm")
    return pill


def _finish(arr_or_img, w, h, mask, overlays=()):
    img = arr_or_img if isinstance(arr_or_img, Image.Image) else Image.fromarray(arr_or_img)
    img = img.convert("RGBA")
    for ov, pos in overlays:
        img.alpha_composite(ov, pos)
    img.putalpha(mask)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=36, outline=(255, 255, 255, 46), width=2)
    return img


def panel_screenshot(m, w, h):
    np, cv2 = _np()
    arr = np.asarray(Image.open(m["file"]).convert("RGB"))
    sh, sw = arr.shape[:2]
    marks = m.get("marks") or []
    if marks:
        cx = (min(r[0] for r in marks) + max(r[2] for r in marks)) / 2
        cy = (min(r[1] for r in marks) + max(r[3] for r in marks)) / 2
    else:
        cx, cy = sw / 2, 0
    mask = rounded_mask(w, h, 36)
    pill = source_pill(m.get("domain", ""), m.get("icon"))
    yel = np.array(YELLOW, dtype=np.float32) / 255.0
    total_w = sum(r[2] - r[0] for r in marks) or 1

    def fn(t, dur):
        p = ease_io(t / max(1.0, dur))
        z = (1.0 + 0.25 * p) if marks else (1.0 + 0.07 * p)
        cw = sw / z
        ch = cw * h / w
        if ch > sh:
            ch, cw = sh, sh * w / h
        x0 = min(max(0, sw / 2 + (cx - sw / 2) * p - cw / 2), sw - cw)
        y0 = min(max(0, cy - ch / 2), sh - ch)
        crop = arr[int(y0):int(y0 + ch), int(x0):int(x0 + cw)]
        out = cv2.resize(crop, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32)
        hp = ease((t - 0.85) / 0.6)
        if marks and hp > 0:
            budget = hp * total_w
            k = w / cw
            for r in marks:
                rw = r[2] - r[0]
                part = min(rw, budget)
                budget -= part
                if part <= 0:
                    break
                ax0 = int((r[0] - x0) * k) - 6
                ax1 = int((r[0] + part - x0) * k) + 6
                ay0 = int((r[1] - y0) * k) - 4
                ay1 = int((r[3] - y0) * k) + 4
                ax0, ax1 = max(0, ax0), min(w, ax1)
                ay0, ay1 = max(0, ay0), min(h, ay1)
                if ax1 > ax0 and ay1 > ay0:
                    out[ay0:ay1, ax0:ax1] *= yel
        return _finish(out.astype(np.uint8), w, h, mask, [(pill, (22, 22))])
    return fn


def _layout_words(words, f, max_w):
    """Woerter in Zeilen setzen: [(wort, x, zeile)]."""
    out, x, line, space = [], 0, 0, f.getlength(" ")
    for wd in words:
        ww = f.getlength(wd)
        if x > 0 and x + ww > max_w:
            line += 1
            x = 0
        out.append((wd, x, line))
        x += ww + space
    return out, line + 1


def panel_card(m, w, h):
    np, cv2 = _np()
    pad = 56
    base = Image.new("RGBA", (w, h), (247, 247, 249, 255))
    d = ImageDraw.Draw(base)
    x = pad
    if m.get("icon"):
        try:
            ic = Image.open(m["icon"]).convert("RGBA").resize((72, 72), Image.LANCZOS)
            base.paste(ic, (pad, pad), ic)
            x += 92
        except Exception:
            pass
    d.text((x, pad + 8), (m.get("site") or m.get("domain", ""))[:40], font=font(36, "bold"), fill=(24, 24, 28), anchor="lt")
    d.text((x, pad + 52), (m.get("date") or m.get("domain", "")), font=font(28, "regular"), fill=(110, 116, 128), anchor="lt")
    d.line((pad, pad + 112, w - pad, pad + 112), fill=(222, 224, 230), width=2)
    words = m["title"].split()
    for s_ in sizes(104, 44, 4):
        f = font(s_, "xbold")
        lay, n = _layout_words(words, f, w - 2 * pad)
        if n * f.size * 1.2 <= h - 300 and n <= 6:
            break
    lh = int(f.size * 1.2)
    ty = pad + 150 + max(0, (h - 300 - n * lh) // 3)
    want = [x_.lower().strip(".,:;!?\"'„“") for x_ in (m.get("mark") or "").split()]
    low = [x_.lower().strip(".,:;!?\"'„“") for x_ in words]
    hl = set(range(len(words)))
    if want:
        for i in range(len(low) - len(want) + 1):
            if low[i:i + len(want)] == want:
                hl = set(range(i, i + len(want)))
                break
    rects = []
    for i, (wd, wx, ln) in enumerate(lay):
        if i in hl:
            rects.append((pad + wx - 6, ty + ln * lh + int(f.size * 0.18), pad + wx + f.getlength(wd) + 6,
                          ty + ln * lh + int(f.size * 1.12)))
    txt = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    td = ImageDraw.Draw(txt)
    for wd, wx, ln in lay:
        td.text((pad + wx, ty + ln * lh + asc(f)), wd, font=f, fill=(16, 16, 20), anchor="ls")
    ImageDraw.Draw(base).text((pad, h - pad), "Quelle: " + m.get("domain", ""), font=font(28, "semi"),
                              fill=(120, 126, 138), anchor="ls")
    mask = rounded_mask(w, h, 36)
    total = sum(r[2] - r[0] for r in rects) or 1

    def fn(t, dur):
        img = base.copy()
        hp = ease((t - 0.7) / 0.7)
        if hp > 0:
            dd = ImageDraw.Draw(img)
            budget = hp * total
            for r in rects:
                part = min(r[2] - r[0], budget)
                budget -= part
                if part <= 0:
                    break
                dd.rectangle((r[0], r[1], r[0] + part, r[3]), fill=(*YELLOW, 255))
        img.alpha_composite(txt)
        z = 1.0 + 0.04 * ease_io(t / max(1.0, dur))
        if z > 1.001:
            big = img.resize((int(w * z), int(h * z)), Image.BILINEAR)
            ox, oy = (big.width - w) // 2, (big.height - h) // 3
            img = big.crop((ox, oy, ox + w, oy + h))
        return _finish(img, w, h, mask)
    return fn


def kenburns(m, w, h, zoom=0.12):
    np, cv2 = _np()
    src = Image.open(m["file"]).convert("RGB")
    big = np.asarray(cover(src, int(w * 1.0), int(h * 1.0)))
    fx, fy = (m.get("focus") or [0.5, 0.45])[:2] if isinstance(m.get("focus"), list) else (0.5, 0.45)

    def frame(t, dur):
        p = ease_io(t / max(1.0, dur))
        z = 1.0 + zoom * p
        cw, ch = w / z, h / z
        x0 = (w - cw) * (0.5 + (fx - 0.5) * p)
        y0 = (h - ch) * (0.5 + (fy - 0.5) * p)
        return cv2.resize(big[int(y0):int(y0 + ch), int(x0):int(x0 + cw)], (w, h), interpolation=cv2.INTER_LINEAR)
    return frame


def panel_photo(m, w, h):
    np, _ = _np()
    kb = kenburns(m, w, h)
    mask = rounded_mask(w, h, 36)
    grad = Image.new("RGBA", (w, 160), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for i in range(160):
        gd.line((0, i, w, i), fill=(0, 0, 0, int(170 * i / 160)))
    cf = font(22, "regular")
    gd.text((w - 24, 140), m.get("credit", "")[:90], font=cf, fill=(220, 224, 232), anchor="rs")

    def fn(t, dur):
        return _finish(kb(t, dur), w, h, mask, [(grad, (0, h - 160))])
    return fn


def de_num(v, dec=2):
    return f"{v:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def panel_chart(m, w, h):
    np, cv2 = _np()
    from datetime import datetime
    pts = m["points"]
    ys = np.array([p[1] for p in pts], dtype=np.float64)
    first, last = ys[0], ys[-1]
    chg = (last / first - 1) * 100
    up = chg >= 0
    col = COL["green"] if up else COL["red"]
    base = Image.new("RGBA", (w, h), (*CARD, 255))
    d = ImageDraw.Draw(base)
    d.text((48, 52), m.get("label", "")[:30], font=font(48, "xbold"), fill=COL["white"], anchor="lt")
    rng = {"1mo": "1 Monat", "3mo": "3 Monate", "6mo": "6 Monate", "1y": "12 Monate", "2y": "2 Jahre",
           "5y": "5 Jahre"}.get(m.get("range"), m.get("range", ""))
    d.text((48, 118), f"Kursverlauf · {rng}", font=font(30, "semi"), fill=COL["muted"], anchor="lt")
    pf = font(42, "xbold")
    ptxt = ("+" if up else "\u2212") + de_num(abs(chg), 1) + NB + "%"
    pw_ = int(pf.getlength(ptxt)) + 56
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.rounded_rectangle((w - 48 - pw_, 48, w - 48, 120), radius=36, fill=(*col, 52), outline=col, width=3)
    x0, x1, y0, y1 = 56, w - 150, 210, h - 120
    lo, hi = ys.min(), ys.max()
    span = (hi - lo) or 1
    xs = np.linspace(x0, x1, len(ys))
    yy = y1 - (ys - lo) / span * (y1 - y0)
    for gy in np.linspace(y0, y1, 4):
        od.line((x0, gy, x1 + 40, gy), fill=(255, 255, 255, 22), width=2)
    base.alpha_composite(ov)
    d = ImageDraw.Draw(base)
    d.text((w - 48 - pw_ // 2, 84), ptxt, font=pf, fill=col, anchor="mm")
    df = font(26, "regular")
    d.text((x0, h - 72), datetime.fromtimestamp(pts[0][0]).strftime("%m/%Y"), font=df, fill=COL["muted"], anchor="ls")
    d.text((x1, h - 72), datetime.fromtimestamp(pts[-1][0]).strftime("%m/%Y"), font=df, fill=COL["muted"], anchor="rs")
    d.text((w - 30, h - 26), "Daten: " + m.get("source", ""), font=font(22, "regular"), fill=(120, 128, 144), anchor="rs")
    base_arr = np.asarray(base.convert("RGB")).copy()
    mask = rounded_mask(w, h, 36)
    cur = m.get("currency", "")
    cur = {"EUR": "\u20ac", "USD": "$"}.get(cur, cur)
    lf_ = font(34, "bold")
    ltxt = de_num(last) + NB + cur
    lab = round_box(int(lf_.getlength(ltxt)) + 36, 56, 28, (8, 9, 14, 230))
    ImageDraw.Draw(lab).text((lab.width // 2, 28), ltxt, font=lf_, fill=col, anchor="mm")

    def fn(t, dur):
        q = ease((t - 0.25) / 1.5)
        n = max(2, int(q * (len(ys) - 1)) + 1)
        img = base_arr.copy()
        P = np.stack([xs[:n], yy[:n]], 1).astype(np.int32)
        poly = np.vstack([P, [[P[-1][0], y1], [P[0][0], y1]]]).astype(np.int32)
        ov = img.copy()
        cv2.fillPoly(ov, [poly], col)
        img = cv2.addWeighted(ov, 0.16, img, 0.84, 0)
        cv2.polylines(img, [P], False, col, 6, cv2.LINE_AA)
        ex, ey = int(P[-1][0]), int(P[-1][1])
        if q >= 1:
            pr = (t - 1.75) % 1.4 / 1.4
            ring = img.copy()
            cv2.circle(ring, (ex, ey), int(12 + 34 * pr), col, 3, cv2.LINE_AA)
            img = cv2.addWeighted(ring, 1 - pr, img, pr, 0)
        cv2.circle(img, (ex, ey), 12, col, -1, cv2.LINE_AA)
        ovs = []
        if q >= 1:
            ovs.append((lab, (max(10, min(w - lab.width - 10, ex - lab.width // 2)), max(150, ey - 80))))
        return _finish(img, w, h, mask, ovs)
    return fn


_LAND = None


def _countries():
    global _LAND
    if _LAND is None:
        p = os.path.join(os.path.dirname(ASSETS), "karten", "laender.json")
        _LAND = json.load(open(p, encoding="utf-8"))
    return _LAND


def _rings(feat):
    return [poly[0] for poly in feat["c"]] if feat["t"] == "MultiPolygon" else [feat["c"][0]]


def panel_map(m, w, h):
    np, cv2 = _np()
    feats = _countries()
    focus = next((f for f in feats if f["iso"] == m["focus"]), None) or next(f for f in feats if f["iso"] in m["countries"])
    ring = max(_rings(focus), key=len)
    lons, lats = [p[0] for p in ring], [p[1] for p in ring]
    clon, clat = (min(lons) + max(lons)) / 2, (min(lats) + max(lats)) / 2
    cosl = math.cos(math.radians(clat))
    bw = max(6.0, (max(lons) - min(lons)) * cosl * 1.6, (max(lats) - min(lats)) * 1.6 * w / h)
    ratio = 2.6
    CW, CH = int(w * ratio), int(h * ratio)
    s = w / bw  # Pixel pro Grad im engen Ausschnitt

    def proj(pts):
        a = np.array(pts, dtype=np.float64)
        x = (a[:, 0] - clon) * cosl * s + CW / 2
        y = -(a[:, 1] - clat) * s + CH / 2
        return np.stack([x, y], 1).astype(np.int32)
    land = np.zeros((CH, CW, 3), np.uint8)
    land[:] = (14, 18, 30)
    hil = land.copy()
    for f in feats:
        polys = [proj(r) for r in _rings(f)] if f["t"] == "Polygon" else [proj(p[0]) for p in f["c"]]
        polys = [p for p in polys if len(p) > 2]
        if not polys:
            continue
        cv2.fillPoly(land, polys, (46, 52, 66), cv2.LINE_AA)
        cv2.polylines(land, polys, True, (78, 86, 104), 2, cv2.LINE_AA)
        if f["iso"] in m["countries"]:
            cv2.fillPoly(hil, polys, YELLOW if f["iso"] == m["focus"] else (255, 138, 43), cv2.LINE_AA)
            cv2.polylines(hil, polys, True, (255, 255, 255), 3, cv2.LINE_AA)
        else:
            cv2.fillPoly(hil, polys, (46, 52, 66), cv2.LINE_AA)
            cv2.polylines(hil, polys, True, (78, 86, 104), 2, cv2.LINE_AA)
    fx, fy = CW / 2, CH / 2
    mask = rounded_mask(w, h, 36)
    lab = None
    if m.get("label"):
        lf = font(40, "xbold")
        lw = int(lf.getlength(m["label"])) + 56
        lab = round_box(lw, 70, 35, (8, 9, 14, 230))
        ImageDraw.Draw(lab).text((lw // 2, 35), m["label"], font=lf, fill=COL["white"], anchor="mm")

    def fn(t, dur):
        p = ease_io(t / min(2.4, max(1.0, dur * 0.6)))
        cw = CW + (w - CW) * p
        ch = cw * h / w
        x0, y0 = fx - cw / 2, fy - ch / 2
        a = ease((t - 0.5) / 0.6)
        src = cv2.addWeighted(hil, a, land, 1 - a, 0) if 0 < a < 1 else (hil if a >= 1 else land)
        out = cv2.resize(src[int(y0):int(y0 + ch), int(x0):int(x0 + cw)], (w, h), interpolation=cv2.INTER_AREA)
        k = w / cw
        px, py = int((fx - x0) * k), int((fy - y0) * k)
        if a >= 1:
            pr = (t - 1.1) % 1.3 / 1.3
            ring_ = out.copy()
            cv2.circle(ring_, (px, py), int(14 + 60 * pr), (255, 255, 255), 3, cv2.LINE_AA)
            out = cv2.addWeighted(ring_, 1 - pr, out, pr, 0)
        ovs = []
        if lab is not None and a > 0.3:
            ovs.append((lab, (max(10, min(w - lab.width - 10, px - lab.width // 2)), max(10, py - 150))))
        return _finish(out, w, h, mask, ovs)
    return fn


def tilt(img, q):
    """Bild kippt aus der Tiefe nach vorne (2,5D), q = 0..1."""
    np, cv2 = _np()
    w, h = img.size
    a = np.asarray(img)
    k = 1 - q
    inset, drop, sc_ = 0.10 * w * k, 0.10 * h * k, 1 - 0.10 * k
    cx = w / 2
    dst = np.float32([[cx - (w / 2 - inset) * sc_, drop], [cx + (w / 2 - inset) * sc_, drop],
                      [cx + w / 2 * sc_, h * sc_ + drop * 0.3], [cx - w / 2 * sc_, h * sc_ + drop * 0.3]])
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), dst)
    return Image.fromarray(cv2.warpPerspective(a, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0)))


PANELS = {"screenshot": panel_screenshot, "card": panel_card, "photo": panel_photo, "chart": panel_chart,
          "map": panel_map}
MEDIA_KINDS = set(PANELS)


def layout_media(sc):
    """Szene mit Bild: optionale Überschrift, darunter das Bild in voller Breite."""
    issues, els = [], []
    y = MEDIA_TOP
    if sc.get("text"):
        f, lines, ok = fit_lines(sc["text"], "xbold", sizes(64, 44), 940, 2)
        if not ok:
            issues.append("Überschrift zu lang")
        timg = text_img(lines, f, COL["white"], W, gap=1.1)
        els.append(El(0, y, timg, anim="up"))
        y += timg.height + 22
    m = sc.get("media") or {}
    if m.get("kind") not in MEDIA_KINDS:
        issues.append(f"unbekannte Bildart '{m.get('kind')}'")
        return els, issues
    w, h = W - 100, MEDIA_BOT - y
    if h < 520:
        issues.append("zu wenig Platz für das Bild")
    if m.get("resolved"):
        el = El(50, y, size=(w, h), anim="tilt", delay=0.05)
        fn = PANELS[m["kind"]](m, w, h)
        el.dur = 6.0
        el.dyn = lambda t, el=el, fn=fn: fn(t, el.dur)
        el.kind = m["kind"]
        els.append(el)
    return els, issues


BUILD = {"bignumber": build_bignumber, "cards": build_cards, "bars": build_bars,
         "question": build_question, "hook": build_hook}


def layout_scene(sc):
    """Waehlt die groesste Skalierung, bei der alles in den Inhaltsbereich passt."""
    if sc["type"] == "media":
        if (sc.get("media") or {}).get("resolved") or not sc.get("_render"):
            return layout_media(sc)
        # Bild konnte nicht besorgt werden: Ueberschrift als Textszene
        return layout_scene(dict(sc, type="question" if not sc.get("text") else "hook",
                                 text=sc.get("text") or "Was steckt dahinter?", accent="teal"))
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
        ort = sc.get("ort")
        if ort is not None:
            import globus
            gut = isinstance(ort, dict) and all(str(ort.get(k) or "EU").upper() in {"EU", *globus.laender()} for k in ("land", "pfeil"))
            if not gut or not ort.get("land"):
                probs.append(f"Szene {i}: ort braucht ein zweistelliges Länderkürzel, z. B. {{\"land\": \"NL\"}}")
        src = sc.get("source", "")
        if src and font(28, "regular").getlength(src) > 2 * 940:
            probs.append(f"Szene {i}: Quellenzeile zu lang")
    return probs


# ----------------------------------------------------------------- Ton
def _write_wav(path, out, sr):
    import numpy as np
    out = np.clip(out, -0.95, 0.95)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((out * 32767).astype("<i2").tobytes())


def make_music(total, path, sr=44100, bpm=100):
    """Ruhiger Nachrichten-Beat (Kick, Hi-Hat, Bass, Flaechen), wird unter der Stimme geduckt."""
    import numpy as np
    n = int((total + 0.5) * sr)
    out = np.zeros(n)
    t = np.arange(n) / sr
    beat = 60.0 / bpm
    rng = np.random.default_rng(3)
    roots = [55.0, 43.65, 65.41, 49.0]           # A, F, C, G
    chords = [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (196.0, 261.63, 329.63), (196.0, 246.94, 293.66)]
    bar = beat * 4

    def add(i, sig):
        j = min(n, i + len(sig))
        if j > i:
            out[i:j] += sig[:j - i]
    kick_t = np.arange(int(0.35 * sr)) / sr
    kick = np.sin(2 * np.pi * (48 + 70 * np.exp(-kick_t * 30)) * kick_t) * np.exp(-kick_t * 9) * 0.30
    hat_n = rng.normal(size=int(0.05 * sr))
    hat = np.diff(hat_n, prepend=0) * np.exp(-np.arange(len(hat_n)) / sr * 90) * 0.035
    nb = int(total / beat) + 2
    for b in range(nb):
        st = int(b * beat * sr)
        if b % 4 in (0, 2) or (b % 8 == 7):
            add(st, kick * (0.8 if b % 4 == 2 else 1.0))
        add(st + int(beat / 2 * sr), hat)
        if b % 2 == 1:
            add(st, hat * 0.6)
        ci = (b // 4) % 4
        bt = np.arange(int(beat * 0.9 * sr)) / sr
        bass = (np.sin(2 * np.pi * roots[ci] * bt) + 0.3 * np.sin(2 * np.pi * roots[ci] * 2 * bt)) \
            * np.minimum(1, bt / 0.01) * np.exp(-bt * 3.2) * 0.10
        add(st, bass)
    for c in range(int(total / bar) + 2):
        ch = chords[c % 4]
        i0 = int(c * bar * sr)
        pt = np.arange(int((bar + 0.6) * sr)) / sr
        env = np.minimum(1, pt / 0.6) * np.minimum(1, np.maximum(0, bar + 0.6 - pt) / 0.6)
        pad = sum(np.sin(2 * np.pi * f * pt) + 0.4 * np.sin(2 * np.pi * f * 1.006 * pt) for f in ch)
        add(i0, pad * env * 0.012)
        # Pluck-Arpeggio fuer Bewegung
        for k in range(8):
            f = ch[k % 3] * (2 if k % 4 == 3 else 1)
            ptk = np.arange(int(0.4 * sr)) / sr
            add(i0 + int(k * beat / 2 * sr), np.sin(2 * np.pi * f * ptk) * np.exp(-ptk * 11) * 0.025)
    fade = np.minimum(1, t / 0.8) * np.minimum(1, np.maximum(0, (total + 0.5 - t)) / 1.2)
    _write_wav(path, out * fade, sr)


def make_sfx(total, sfx_times, path, sr=44100):
    import numpy as np
    n = int((total + 0.5) * sr)
    out = np.zeros(n)
    rng = np.random.default_rng(7)

    def bandnoise(m, lo, hi):
        nz = rng.normal(size=m)
        spec = np.fft.rfft(nz)
        fr = np.fft.rfftfreq(m, 1 / sr)
        spec[(fr < lo) | (fr > hi)] = 0
        x = np.fft.irfft(spec, m)
        return x / (np.abs(x).max() + 1e-9)
    for st, kind in sfx_times:
        i = int(max(0, st) * sr)
        if kind == "boom":
            m = int(0.9 * sr)
            tt = np.arange(m) / sr
            s = 0.45 * np.sin(2 * np.pi * (42 + 60 * np.exp(-tt * 12)) * tt) * np.exp(-tt * 5)
            s[:int(0.3 * sr)] += 0.15 * bandnoise(int(0.3 * sr), 100, 3000) * np.exp(-np.arange(int(0.3 * sr)) / sr * 16)
        elif kind == "tick":
            m = int(0.12 * sr)
            tt = np.arange(m) / sr
            s = 0.08 * np.sin(2 * np.pi * 1320 * tt) * np.exp(-tt * 45)
        elif kind == "pop":
            m = int(0.18 * sr)
            tt = np.arange(m) / sr
            s = 0.16 * np.sin(2 * np.pi * (380 + 500 * np.exp(-tt * 40)) * tt) * np.exp(-tt * 24)
        elif kind == "shutter":
            m = int(0.16 * sr)
            s = 0.20 * bandnoise(m, 1500, 9000) * np.exp(-np.arange(m) / sr * 50)
            s[int(0.07 * sr):] += 0.15 * bandnoise(m - int(0.07 * sr), 1200, 7000) * np.exp(-np.arange(m - int(0.07 * sr)) / sr * 60)
        elif kind == "marker":
            m = int(0.55 * sr)
            tt = np.arange(m) / sr
            s = 0.09 * bandnoise(m, 2500, 7500) * (0.6 + 0.4 * np.sin(2 * np.pi * 22 * tt) ** 2) \
                * np.minimum(1, tt / 0.03) * np.minimum(1, (0.55 - tt) / 0.1)
        else:  # whoosh: Rauschen mit wanderndem Filter
            m = int(0.42 * sr)
            tt = np.arange(m) / sr
            lo = bandnoise(m, 200, 1200)
            hi = bandnoise(m, 1200, 6000)
            mix = np.sin(np.pi * tt / 0.42)
            s = 0.16 * (lo * (1 - tt / 0.42) + hi * (tt / 0.42)) * mix ** 2
        j = min(n, i + len(s))
        if j > i:
            out[i:j] += s[:j - i]
    _write_wav(path, out, sr)


# ----------------------------------------------------------------- Neuer Stil (stil = "v3")
WISCH = 0.14          # halbe Dauer des Uebergangs zwischen zwei Szenen
SUB_MITTE = 1450      # Mitte der grossen Untertitel


def voll_szene(sc):
    """Foto-Szenen bildfuellend: aus der Bildtafel wird der Hintergrund, eine einzelne Personenkarte wird gross."""
    m = sc.get("media") or {}
    if sc["type"] == "media" and m.get("resolved") and m.get("kind") == "photo":
        return dict(sc, type="voll", bg=m, media=None)
    karten = sc.get("cards") or []
    if sc["type"] == "cards" and len(karten) == 1 and (karten[0].get("photo") or {}).get("resolved"):
        return dict(sc, type="person", bg=dict(karten[0]["photo"], kind="photo", portrait=True))
    return sc


def schatten_text(lines, f, fill, gap=1.1):
    """Text mit weichem Schatten, lesbar auf jedem Foto."""
    from PIL import ImageFilter
    img = text_img(lines, f, fill, W, gap=gap, pad=24)
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sh.putalpha(img.getchannel("A").filter(ImageFilter.GaussianBlur(9)).point(lambda v: min(255, int(v * 1.7))))
    sh.alpha_composite(img)
    return sh


def layout_voll(sc):
    if not sc.get("text"):
        return [], []
    f, lines, ok = fit_lines(sc["text"], "xbold", sizes(112, 44), 940, 2)
    return [El(0, 350, schatten_text(lines, f, COL["white"]), anim="slam")], [] if ok else ["Überschrift zu lang"]


def layout_person(sc):
    """Name und Aussage gross unter dem bildfuellenden Portraet."""
    c, issues = sc["cards"][0], []
    f, lines, ok = fit_lines(c["big"], "xbold", sizes(128, 42), 940, 2)
    f2, l2, ok2 = fit_lines(c["small"], "bold", sizes(50, 30, 2), 900, 4)
    if not (ok and ok2):
        issues.append("Text zur Person zu lang")
    a = schatten_text(lines, f, color(c.get("color", "white")))
    b = schatten_text(l2, f2, COL["white"], gap=1.2)
    y = 1290 - b.height - a.height + 30
    els = [El(0, y, a, anim="slam", tick=True), El(0, y + a.height - 30, b, delay=0.2)]
    if sc.get("title"):
        ft, lt, _ = fit_lines(sc["title"], "bold", sizes(64, 44), 900, 1)
        els.append(El(0, 350, schatten_text(lt, ft, COL["white"])))
    return els, issues


def kamera(m, w, h):
    """Foto fuellt das ganze Bild; breite Fotos werden abgeschwenkt, sonst langsamer Zoom (ohne Ruckeln)."""
    np, cv2 = _np()
    src = Image.open(m["file"]).convert("RGB")
    if m.get("portrait"):  # Gesicht frei ueber dem Namen: Foto oben, darunter ins Dunkle auslaufen lassen
        s = max(w * 1.04 / src.width, 1250 / src.height)
        foto = src.resize((int(src.width * s + 0.5), int(src.height * s + 0.5)), Image.LANCZOS)
        ph_ = min(foto.height, h)
        maske = Image.fromarray(np.interp(np.arange(ph_), [0, ph_ * 0.72, ph_ - 1], [255, 255, 0])
                                .astype(np.uint8)[:, None].repeat(foto.width, 1))
        src = Image.new("RGB", (foto.width, int(h * 1.04)), BG_TOP)
        src.paste(foto.crop((0, 0, foto.width, ph_)), (0, 0), maske)
    s = max(w / src.width, h / src.height) * 1.04 * max(1.0, float(m.get("zoom") or 1.0))  # zoom: naeher ans Motiv
    big = np.asarray(src.resize((int(src.width * s + 0.5), int(src.height * s + 0.5)), Image.LANCZOS))
    bh, bw = big.shape[:2]
    fokus = m.get("focus") if isinstance(m.get("focus"), list) else None
    fx, fy = fokus[:2] if fokus else (0.5, 0.0 if m.get("portrait") else 0.5)
    weg = 0 if m.get("portrait") else min((bw - w) * 0.5, w * 0.30)

    def frame(t, dur):
        p = min(1.0, max(0.0, t / max(1.0, dur)))
        z = 1.0 + 0.10 * p
        cw, ch = w / z, h / z
        x0 = min(max(0.0, bw * fx - cw / 2 + weg * (p - 0.5)), bw - cw)
        y0 = min(max(0.0, (bh - ch) * fy), bh - ch)
        return cv2.warpAffine(big, np.float32([[z, 0, -x0 * z], [0, z, -y0 * z]]), (w, h), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_REPLICATE)
    return frame


def sub_gruppen(text):
    """Sprechtext in kurze Gruppen teilen: hoechstens 3 Woerter, Schnitt nach Satzzeichen."""
    words, out, cur = text.split(), [], []
    for w in words:
        if cur and len(" ".join(cur + [w])) > 21:
            out.append(cur)
            cur = []
        cur.append(w)
        if len(cur) == 3 or re.search(r"[.,:;!?]$", w) and not re.search(r"\d\.$", w):
            out.append(cur)
            cur = []
    if cur:
        # ein einzelnes kurzes Wort am Ende nicht allein stehen lassen
        if out and len(cur) == 1 and len(" ".join(out[-1] + cur)) <= 21 and not re.search(r"[.,:;!?]$", out[-1][-1]):
            out[-1] += cur
        else:
            out.append(cur)
    return out


def sub_gross(woerter, aktiv):
    """Grosse Untertitel ohne Kasten: weiss mit schwarzer Kontur, das gesprochene Wort gelb."""
    text = " ".join(woerter)
    for s in sizes(88, 48):
        f = font(s, "xbold")
        if f.getlength(text) + s * 0.12 * len(woerter) <= 900:
            break
    img = Image.new("RGBA", (W, int(f.size * 1.6)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sp = f.getlength(" ") + f.size * 0.12
    x = (W - sum(f.getlength(w) for w in woerter) - sp * (len(woerter) - 1)) / 2
    for i, w in enumerate(woerter):
        d.text((x, f.size * 1.2), w, font=f, fill=COL["teal"] if i == aktiv else COL["white"], anchor="ls",
               stroke_width=9, stroke_fill=(0, 0, 0))
        x += f.getlength(w) + sp
    return img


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
    ap.add_argument("--stil", choices=["v2", "v3", "v4"],
                    help="v3 = Wisch-Übergänge, Fotos bildfüllend; v4 = Globus als Bühne (engine/globus.py)")
    a = ap.parse_args()

    spec = json.load(open(a.spec, encoding="utf-8"))
    if a.lint or not a.out:
        probs = lint_spec(spec)
        print("\n".join(probs) if probs else "Layout ok")
        return 1 if probs else 0

    import numpy as np
    import cv2
    stil = a.stil or os.environ.get("REEL_STIL") or spec.get("stil") or "v2"
    neu = stil in ("v3", "v4")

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

    buehne = None
    if stil == "v4":  # Kann der Globus eine Szene nicht zeigen, wird das ganze Reel in v3 gerendert.
        try:
            import globus
            buehne = globus.Buehne(spec, beats, total, a.audio)
            for b in beats:
                buehne.bild(b["start"] + 0.7 * b["dur"])
        except Exception as e:  # noqa: BLE001
            print(f"::warning::Globus-Stil nicht möglich, nehme v3: {type(e).__name__}: {e}")
            buehne = None

    scenes = []
    for si, sc in enumerate(spec["scenes"]):
        sc["_render"] = True
        if neu:
            sc = voll_szene(sc)
        bs = [b for b in beats if b["scene"] == si]
        els, issues = {"voll": layout_voll, "person": layout_person}.get(sc["type"], layout_scene)(sc)
        start, end = bs[0]["start"], bs[-1]["start"] + bs[-1]["dur"]
        if si == len(spec["scenes"]) - 1:
            end = total
        for ei, el in enumerate(els):
            first = next((b for b in bs if b["stage"] >= el.stage), bs[0]) if el.stage else bs[0]
            el.reveal = first["start"] + el.delay + (0.05 if el.stage == 0 else 0.0)
            if sc.get("type") == "hook" and el.stage == 0:
                # Hook: schon das erste Bild zeigt Inhalt (wer scrollt, entscheidet in Sekundenbruchteilen).
                el.reveal = first["start"] + el.delay - 0.2
            elif el.stage == 0 and ei:
                el.reveal += min(0.12 * ei, 0.5)
            if neu and el.stage == 0 and sc.get("type") != "hook":
                # Der Wisch bringt die Szene mit: Inhalt steht schon, wenn sie ankommt.
                el.reveal = start - 0.40 + min(0.05 * ei, 0.2)
        for el in els:
            if hasattr(el, "dur"):
                el.dur = max(1.0, end - el.reveal)
        bgfn = None
        bgm = sc.get("bg") or {}
        if bgm.get("resolved") and bgm.get("kind") == "photo":
            kb = kamera(bgm, W, H) if neu else kenburns(bgm, W, H, zoom=0.10)
            vign = np.ones((H, 1, 1), np.float32) * 0.42
            vign[:500] = np.linspace(0.18, 0.42, 500)[:, None, None]
            vign[-700:] = np.linspace(0.42, 0.12, 700)[:, None, None]
            if sc["type"] in ("voll", "person"):  # Foto hell zeigen, nur hinter Text abdunkeln
                hell = [(0, 0.45), (330, 0.55), (640, 0.95), (1000, 0.95), (1400, 0.45), (H, 0.25)]
                if sc["type"] == "person":
                    hell = [(0, 0.6), (420, 1.0), (930, 1.0), (1120, 0.42), (H, 0.2)]
                vign[:, 0, 0] = np.interp(np.arange(H), [p[0] for p in hell], [p[1] for p in hell])
            bgfn = (lambda t, d, kb=kb, v=vign: (kb(t, d).astype(np.float32) * v).astype(np.uint8))
            credit = text_img([bgm.get("credit", "")[:90]], font(22, "regular"), (200, 204, 214), W)
        src = sc.get("source", "")
        def kurz(cr):  # "Foto: Name · Lizenz · Wikimedia Commons" -> "Name (Lizenz)"
            parts = [x.strip() for x in cr.replace("Foto: ", "").split("·")]
            return f"{parts[0]} ({parts[1]})" if len(parts) > 1 else parts[0]
        credits = [kurz(c["photo"]["credit"]) for c in (sc.get("cards") or [])
                   if (c.get("photo") or {}).get("resolved") and c["photo"].get("credit") and sc["type"] != "person"]
        if bgfn is not None and sc["type"] != "hook" and bgm.get("credit"):
            credits.insert(0, kurz(bgm["credit"]))
        if credits:
            src = (src + " · " if src else "") + "Fotos Wikimedia Commons: " + ", ".join(credits)
        if bgfn is not None and sc["type"] == "hook" and not sc.get("source"):
            src = None
        src_img = None
        if src:
            sf = font(28, "regular")
            lines = wrap(src, sf, 940)
            if len(lines) > 2:
                sf = font(24, "regular")
                lines = wrap(src, sf, 960)
            if len(lines) > 3:
                sf = font(21, "regular")
                lines = wrap(src, sf, 980)[:3]
            src_img = text_img(lines, sf, (214, 220, 232) if neu and bgfn is not None else COL["muted"], W, gap=1.3)
        if bgfn is not None and sc["type"] == "hook":
            src_img = credit
        scenes.append({"els": els, "bs": bs, "start": start, "end": end, "src": src_img,
                       "type": sc["type"], "issues": issues, "bgfn": bgfn,
                       "src_y": 1300 if neu and sc["type"] in ("voll", "person", "media") else SRC_Y})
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

    def sub_neu(b, tb):
        """(Bild, Versatz) der grossen Untertitel; jede neue Wortgruppe springt kurz hoch."""
        _, _, _, weights = b["sub"]
        span = max(0.4, b["dur"] - 0.30)
        x = min(span, max(0.0, tb - 0.05)) / span * sum(weights)
        acc, n = 0.0, 0
        gruppen = sub_gruppen(b["say"])
        for gi, g in enumerate(gruppen):
            g_start = acc
            for wi in range(len(g)):
                acc += weights[n]
                n += 1
                if x <= acc or n == len(weights):
                    key = (id(b), gi, wi)
                    if key not in sub_cache:
                        sub_cache[key] = sub_gross(g, wi)
                    seit = tb - 0.05 - g_start / sum(weights) * span
                    return sub_cache[key], int(16 * (1 - ease(seit / 0.14)))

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
    td.text((112, 28), tag.upper(), font=font(34, "bold"), fill=COL["white"] if neu else COL["muted"], anchor="lm")

    dis_txt = spec.get("hinweis", "Keine Anlageberatung")
    dis_f = font(28, "semi")
    dis_w = int(dis_f.getlength(dis_txt)) + 56
    dis_img = round_box(dis_w, 46, 23, (255, 255, 255, 34))
    ImageDraw.Draw(dis_img).text((dis_w // 2, 23), dis_txt, font=dis_f, fill=(205, 211, 224), anchor="mm")

    # ---- Ton vorbereiten
    sfx = []
    for s in scenes:
        sfx.append((s["start"] - (0.12 if s["start"] > 0.3 else 0), "boom" if s["type"] == "hook" else "whoosh"))
        for el in s["els"]:
            if el.tick and el.reveal > s["start"] + 0.2:
                sfx.append((el.reveal, "tick"))
            kind = getattr(el, "kind", None)
            if kind == "screenshot":
                sfx += [(el.reveal + 0.05, "shutter"), (el.reveal + 0.85, "marker")]
            elif kind == "card":
                sfx += [(el.reveal + 0.05, "shutter"), (el.reveal + 0.7, "marker")]
            elif kind == "chart":
                sfx += [(el.reveal + 1.75, "pop")]
            elif kind == "map":
                sfx += [(el.reveal + 0.5, "pop")]
    os.makedirs(a.workdir, exist_ok=True)
    fx_path = os.path.join(a.workdir, "fx.wav")
    mus_path = os.path.join(a.workdir, "musik.wav")
    if buehne:
        sfx = buehne.sfx
    if not a.no_music:
        make_sfx(total, sfx, fx_path)
        make_music(total, mus_path)

    base = os.path.splitext(a.out)[0]
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    ins = 1
    filt = []
    if a.audio and not a.no_music:
        cmd += ["-i", a.audio, "-i", fx_path, "-i", mus_path]
        filt = ["[1:a]aresample=44100,highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=5:release=80,"
                "volume=1.0,asplit=2[v][sc]",
                "[3:a]volume=0.9[mu]",
                "[mu][sc]sidechaincompress=threshold=0.02:ratio=8:attack=15:release=350:makeup=1[md]",
                "[2:a]volume=1.0[fx]",
                "[v][md][fx]amix=inputs=3:normalize=0:duration=longest[x]",
                "[x]loudnorm=I=-15:TP=-1.5:LRA=9,apad=pad_dur=1[aout]"]
    elif a.audio:
        cmd += ["-i", a.audio]
        filt = ["[1:a]aresample=44100,highpass=f=70,acompressor=threshold=-20dB:ratio=3,"
                "loudnorm=I=-15:TP=-1.5:LRA=9,apad=pad_dur=1[aout]"]
    elif not a.no_music:
        cmd += ["-i", fx_path, "-i", mus_path]
        filt = ["[1:a][2:a]amix=inputs=2:normalize=0:duration=longest[aout]"]
    if filt:
        cmd += ["-filter_complex", ";".join(filt), "-map", "0:v", "-map", "[aout]",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-t", f"{total:.3f}"]
    else:
        cmd += ["-an"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", a.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    thumbs = {}
    sheet_marks = {}
    for b in beats:
        sheet_marks[int((b["start"] + min(b["dur"] * 0.8, 2.0)) * FPS)] = b["say"]

    def szene(s, tm):
        """Eine Szene ohne Rahmen und Untertitel zum Zeitpunkt tm."""
        ox = int(120 + 60 * math.sin(tm * 0.35))
        oy = int(120 + 80 * math.cos(tm * 0.27))
        if s["bgfn"] is not None:
            frame = Image.fromarray(s["bgfn"](tm - s["start"], s["end"] - s["start"]))
        else:
            frame = Image.fromarray(bg[oy:oy + H, ox:ox + W])

        # Ausblenden am Szenenende (ausser letzte Szene)
        out_mult = 1.0
        if not neu and s is not scenes[-1]:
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
            if el.anim == "tilt":
                q = ease(el_t / 0.65)
                if q < 0.999:
                    img = tilt(img, q)
                put(el, min(1.0, el_t / 0.22) * out_mult, 0, int((1 - q) * 60), img)
                continue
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
            e = type("E", (), {"x": 0, "y": s["src_y"]})
            put(e, ease((tm - s["start"] - 0.3) / 0.4) * out_mult, 0, 0, s["src"])

        # Zoom ueber die Szene
        prog = (tm - s["start"]) / max(0.1, s["end"] - s["start"])
        z = 1.0 + ZOOM * min(1.0, max(0.0, prog))
        if s["type"] == "hook":
            z += 0.10 * (1 - ease((tm - s["start"]) / 0.6))
        # Kleiner Ruck bei jedem neuen Satz: das Auge bekommt alle 2 bis 3 Sekunden einen neuen Reiz.
        for b in s["bs"]:
            bt = tm - b["start"]
            if b["start"] > s["start"] + 0.1 and 0 <= bt < 0.28:
                z += 0.04 * (1 - ease(bt / 0.28))
        arr = np.asarray(frame)
        big = cv2.resize(arr, (int(W * z), int(H * z)), interpolation=cv2.INTER_LINEAR)
        cx, cy = (big.shape[1] - W) // 2, (big.shape[0] - H) // 2
        if s["type"] == "hook" and tm - s["start"] < 0.35:  # Kamera-Ruck beim Einschlag
            amp = 9 * (1 - (tm - s["start"]) / 0.35)
            cx = min(big.shape[1] - W, max(0, cx + int(amp * math.sin(round(tm * FPS) * 2.7))))
            cy = min(big.shape[0] - H, max(0, cy + int(amp * math.cos(round(tm * FPS) * 3.1))))
        frame = Image.fromarray(big[cy:cy + H, cx:cx + W])

        if s["type"] == "hook" and tm - s["start"] < 0.22:
            fl = 1 - (tm - s["start"]) / 0.22
            frame = Image.blend(frame, Image.new("RGB", (W, H), (255, 255, 255)), 0.3 * fl)
        return frame

    def uebergang(k, tm):
        """Schneller Wisch von Szene k-1 zu k mit Bewegungsunschaerfe; nie ein leeres Bild dazwischen."""
        q = ease_io((tm - scenes[k]["start"] + WISCH) / (2 * WISCH))
        ax = k % 2  # abwechselnd nach oben und zur Seite
        paar = [np.asarray(szene(scenes[k - 1], min(tm, scenes[k - 1]["end"]))),
                np.asarray(szene(scenes[k], max(tm, scenes[k]["start"] + 0.12)))]
        off = int(q * (W if ax else H))
        streifen = np.concatenate(paar, axis=ax)
        bild = streifen[:, off:off + W] if ax else streifen[off:off + H]
        n = 1 + int(150 * math.sin(math.pi * q))
        return Image.fromarray(cv2.blur(np.ascontiguousarray(bild), (n, 1) if ax else (1, n)))

    scene_i = 0
    fertig = globus.bilder(buehne, [fr / FPS for fr in range(nframes)]) if buehne else None
    for fr in range(nframes):
        tm = fr / FPS
        if fertig:
            roh = next(fertig)
            proc.stdin.write(roh)
            if fr in sheet_marks:
                thumbs[fr] = Image.frombytes("RGB", (W, H), roh).resize((270, 480), Image.LANCZOS)
            continue
        while scene_i < len(scenes) - 1 and tm >= scenes[scene_i]["end"] - 1e-6:
            scene_i += 1
        s = scenes[scene_i]
        schnitt = next((k for k in range(1, len(scenes)) if abs(tm - scenes[k]["start"]) < WISCH), None) if neu else None
        frame = uebergang(schnitt, tm) if schnitt else szene(s, tm)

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
            if neu:
                si_, dy = sub_neu(beat, tm - beat["start"])
                frame.paste(si_.convert("RGB"), (0, SUB_MITTE - si_.height // 2 + dy), si_.getchannel("A"))
            else:
                si_ = sub_at(beat, tm - beat["start"])
                frame.paste(si_.convert("RGB"), (60, SUB_BOTTOM - si_.height), si_.getchannel("A"))

        proc.stdin.write(frame.tobytes())
        if fr in sheet_marks:
            thumbs[fr] = frame.resize((270, 480), Image.LANCZOS)

    if fertig:
        fertig.close()  # Rechenprozesse beenden, sonst bleibt die Leitung zu ffmpeg offen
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
