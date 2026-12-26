"""Stil v5: Regie statt fester Bühne.

Jedes Reel wird in kurze Einstellungen zerlegt (höchstens gut 2,5 Sekunden), geschnitten auf den Wortanfängen der
Stimme. Fotos füllen das Bild, die Kamera schneidet zwischen weit und nah, dazwischen kommen Zitat, Zahl, Abzüge und
Globus. Farbe und Reihenfolge der Übergänge wechseln je Reihe und je Reel.

Aufruf nur über render.py (--stil v5). Gleiche Felder wie v4, zusätzlich optional je Satz:
  "beats": [{"say": "...", "foto": {"commons": "File:..."} oder {"wiki": "..."} oder {"query": "..."}}]
"""
import functools
import math
import re
import zlib

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import globus as g
from globus import H, TINTE, W, WEISS, auftritt, ease, einfuegen, feder, klemm, schatten, schrift, umbruch, weich

AKZENT = {"erklaert": (52, 224, 161), "welt": (255, 98, 84), "marken": (86, 182, 255), "geld": (255, 214, 10),
          "kurios": (255, 150, 60), "woche": (196, 160, 255)}
MAX_EINSTELLUNG = 2.6
WECHSEL = 0.36        # Dauer eines Übergangs
UEBERGAENGE = ("band", "zoom", "kreis", "schub")
TEXT_Y = 1395         # Mitte der Untertitel


def nur_wort(w):
    return re.sub(r"[^\wäöüß]", "", w.lower())


# ----------------------------------------------------------------- Foto
class Bild:
    """Foto, das den ganzen Schirm füllt; die Kamera kennt den Kopf der Person oder den Fokuspunkt."""

    RESERVE = 1.5     # so weit darf die Kamera heran, ohne unscharf zu werden

    def __init__(self, m, person=False):
        im = Image.open(m["file"]).convert("RGB")
        fok = m.get("focus") if isinstance(m.get("focus"), list) else None
        self.person = person
        maske = person_maske(im) if person else None
        self.kopf = kopf_finden(maske, im) if maske is not None else None
        self.fok = self.kopf[:2] if self.kopf else fok or (.5, .33 if person else .5)
        s = max(W / im.width, H / im.height) * max(1.0, float(m.get("zoom") or 1.0))
        k = s * self.RESERVE
        gross = im.resize((int(im.width * k + 1), int(im.height * k + 1)), Image.LANCZOS)
        if k > 1.05:  # hochgerechnete Fotos leicht nachschärfen
            gross = gross.filter(ImageFilter.UnsharpMask(2.2, 60, 2))
        self.im = np.asarray(gross)
        self.vorn = self.hinten = None
        if self.kopf:  # Person und Hintergrund getrennt bewegen: Tiefe, ohne am Foto etwas zu verändern
            deck = np.clip((maske - .3) / .5, 0, 1)
            self.vorn = cv2.resize((deck * 255).astype(np.uint8), gross.size, interpolation=cv2.INTER_CUBIC)
            klein = cv2.GaussianBlur(cv2.resize(self.im, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA), (0, 0), 2.2)
            self.hinten = cv2.resize(klein, gross.size, interpolation=cv2.INTER_LINEAR)
        self.nachweis = nachweis(m)

    def zeichne(self, z, ziel_y, dx=0.0, dy=0.0, tiefe=0.0):
        """z = 1: gerade bildfüllend. Der Fokus landet möglichst auf (Mitte, ziel_y)."""
        h, w = self.im.shape[:2]
        s = z / self.RESERVE
        x = min(max(self.fok[0] * w * s - W / 2 + dx, 0), max(0, w * s - W))
        y = min(max(self.fok[1] * h * s - ziel_y + dy, 0), max(0, h * s - H))

        def lage(im, k):  # k = zusätzliche Vergrößerung um den unteren Rand herum
            M = np.float32([[s * k, 0, W / 2 - (W / 2 + x) * k], [0, s * k, H - (H + y) * k]])
            return cv2.warpAffine(im, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        if self.vorn is None or tiefe <= 0:
            return lage(self.im, 1)
        m = cv2.cvtColor(lage(self.vorn, 1 + tiefe), cv2.COLOR_GRAY2RGB)
        a = cv2.multiply(lage(self.im, 1 + tiefe), m, scale=1 / 255)
        return cv2.add(a, cv2.multiply(lage(self.hinten, 1), 255 - m, scale=1 / 255))


    @functools.lru_cache(8)
    def abzug(self, name, sub):
        """Gerahmter Abzug mit Name und Zusatz unter dem Foto."""
        b, h = 460, 600
        hoch, breit = self.im.shape[:2]
        s = max(b / breit, h / hoch)
        im = Image.fromarray(self.im).resize((int(breit * s + 1), int(hoch * s + 1)), Image.LANCZOS)
        x = int(min(max(self.fok[0] * im.width - b / 2, 0), im.width - b))
        y = int(min(max(self.fok[1] * im.height - h * .42, 0), im.height - h))
        f, k = schrift(46, 850, 95), schrift(30, 600)
        zn, zs = umbruch(name, f, b), umbruch(sub, k, b)[:2] if sub else []
        o = Image.new("RGBA", (b + 40, h + 50 + 52 * len(zn) + 38 * len(zs)), (255, 255, 255, 255))
        o.paste(im.crop((x, y, x + b, y + h)), (20, 20))
        d, y = ImageDraw.Draw(o), h + 66
        for z in zn:
            d.text((24, y), z, font=f, fill=TINTE, anchor="ls")
            y += 52
        for z in zs:
            d.text((24, y - 8), z, font=k, fill=(86, 92, 108), anchor="ls")
            y += 38
        return np.asarray(schatten(o, 20, .5, 14))


def nachweis(m):
    """Bildnachweis in einer Zeile, ohne Zeichen, die unsere Schrift nicht hat."""
    text = re.sub(r"[^\u0000-\u024f·–’]", "", str(m.get("credit") or ""))
    art = "Video: " if text.startswith("Video:") else "Foto: "
    text = text.removeprefix("Video:").replace("Foto:", "")
    teile = [x.strip() for x in text.split("·") if x.strip()]
    return art + " · ".join(teile)[:88] if teile else ""


def person_maske(im):
    try:
        import titelbild
        return titelbild.maske(im)
    except Exception as e:  # noqa: BLE001
        print(f"Person nicht gefunden ({type(e).__name__}), Kamera nimmt die obere Bildmitte")
        return None


def kopf_finden(m, im):
    """(x, y, Größe) des Kopfs, 0 bis 1, aus der Maske der Person. None, wenn sie nicht eindeutig ist."""
    voll = m > .5
    zeilen = np.flatnonzero(voll.mean(1) > .03)
    if voll.mean() < .08 or not len(zeilen):
        return None
    oben, h = int(zeilen[0]), m.shape[0]
    teil = voll[oben:oben + max(8, int((h - oben) * .22))]
    spalten = np.flatnonzero(teil.any(0))
    breite = (spalten[-1] - spalten[0]) / m.shape[1]
    hoch = breite * im.width / im.height * 1.25
    return float(spalten.mean() / m.shape[1]), float(oben / h + hoch * .5), float(hoch)


@functools.lru_cache(None)
def abdunkeln(art):
    """Helligkeit je Zeile: unten Platz für Text, oben für das Schild."""
    p = {"foto": [(0, .62), (330, .9), (700, 1.0), (1000, .86), (1250, .42), (1600, .2), (H, .1)],
         "hook": [(0, .6), (330, .9), (620, 1.0), (880, .72), (1080, .3), (1500, .13), (H, .08)],
         "tief": [(0, .3), (H, .3)]}[art]
    z = np.interp(np.arange(H), [x[0] for x in p], [x[1] for x in p]).astype(np.float32)[:, None]
    return np.repeat((z * np.ones((1, W), np.float32))[:, :, None], 3, 2)


def dunkler(a, art):
    return cv2.multiply(a, abdunkeln(art), dtype=cv2.CV_8U)


def zweiton(a, farbe):
    """Foto in Tinte und Akzentfarbe: Hintergrund für Zahl und Frage."""
    grau = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    t = np.linspace(0, 1, 256)[:, None]
    tab = (np.array(TINTE) * (1 - t) + np.array(farbe) * .75 * t).astype(np.uint8)
    return cv2.LUT(cv2.merge([grau] * 3), tab.reshape(1, 256, 3))


# ----------------------------------------------------------------- Texte
@functools.lru_cache(4096)
def wort(text, s, farbe, kasten=None, rand=7, w=850, b=95):
    """Ein Wort als Bild (mit Rand und Schatten) plus Versatz der Grundlinie."""
    f = schrift(s, w, b)
    bw, p = int(f.getlength(text)), 26
    im = Image.new("RGBA", (bw + 2 * p, int(s * 1.4) + 2 * p))
    d, y = ImageDraw.Draw(im), p + s
    if kasten:
        d.rounded_rectangle((p - 14, y - s * .84, p + bw + 14, y + s * .2), 10, fill=kasten)
        d.text((p, y), text, font=f, fill=farbe, anchor="ls")
    elif not rand:
        d.text((p, y), text, font=f, fill=farbe, anchor="ls")
    else:
        sch = Image.new("RGBA", im.size)
        ImageDraw.Draw(sch).text((p, y + 5), text, font=f, fill=(0, 0, 0, 190), anchor="ls", stroke_width=rand, stroke_fill=(0, 0, 0, 190))
        im = sch.filter(ImageFilter.GaussianBlur(7))
        ImageDraw.Draw(im).text((p, y), text, font=f, fill=farbe, anchor="ls", stroke_width=rand, stroke_fill=(8, 10, 16))
    return np.asarray(im)


def setze(a, im, x, y, s, k=1.0, al=1.0):
    """Wortbild mit linker Grundlinie (x, y) zeichnen, um die eigene Mitte skaliert."""
    if al <= .01:
        return
    h, w = im.shape[:2]
    if abs(k - 1) > .01:
        im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_LINEAR if k > 1 else cv2.INTER_AREA)
    einfuegen(a, im, x - 26 + (w - im.shape[1]) / 2, y - 26 - s + (h - im.shape[0]) / 2, al)


class Satz:
    """Großer Text, dessen Wörter mit der Stimme einschlagen; markierte Wörter bekommen einen Kasten."""

    def __init__(self, woerter, breite, hoehe, smax, smin=60, farbe=WEISS, kasten=None, rand=7, links=False):
        # woerter: [(Text, markiert, Startzeit)]
        self.farbe, self.kasten, self.rand = farbe, kasten, rand
        for s in range(smax, smin - 1, -4):
            f, z = schrift(s, 850, 95), [[]]
            for w in woerter:
                if z[-1] and f.getlength(" ".join(q[0] for q in z[-1] + [w])) + 14 * len(z[-1]) > breite:
                    z.append([])
                z[-1].append(w)
            if len(z) * s * 1.14 <= hoehe and max(f.getlength(" ".join(q[0] for q in r)) for r in z) <= breite:
                break
        self.s, self.h, self.w = s, len(z) * s * 1.14, []
        sp = f.getlength(" ") + (20 if kasten else 6)
        for i, r in enumerate(z):
            lang = sum(f.getlength(q[0]) for q in r) + sp * (len(r) - 1)
            x = 0 if links else -lang / 2
            for t, mark, von in r:
                self.w.append((t, mark, von, x, (i + 1) * s * 1.14 - s * .2))
                x += f.getlength(t) + sp

    def zeichne(self, a, x, y, t, al=1.0):
        for text, mark, von, dx, dy in self.w:
            p = (t - von) / .2
            if p <= 0:
                continue
            im = wort(text, self.s, TINTE if mark and self.kasten else self.farbe, self.kasten if mark else None, self.rand)
            setze(a, im, x + dx, y + dy + (1 - ease(p)) * 26, self.s, 1.28 - .28 * ease(p), al * klemm(p * 2.5))


def zeiten_zuordnen(text, woerter):
    """Bildtext auf die gesprochenen Wörter legen: [(Wort, markiert, Zeit)]. Nicht Gesprochenes folgt dem Wort davor."""
    aus, an, j = [], False, 0
    gesagt = [nur_wort(w) for _, w in woerter]
    zeit = woerter[0][0] if woerter else 0
    for roh in text.split():
        w, mark = roh.replace("*", ""), an or "*" in roh
        an ^= roh.count("*") % 2 == 1
        n = nur_wort(w)
        treffer = next((k for k in range(j, min(len(gesagt), j + 6)) if gesagt[k] == n), None) if n else None
        if treffer is not None:
            zeit, j = woerter[treffer][0], treffer + 1
        else:
            zeit += .06
        aus.append((w, mark, zeit))
    return aus


def gruppen(woerter):
    aus, c = [], []
    for t, w in woerter:
        if c and (len(c) == 3 or len(" ".join([q[1] for q in c] + [w])) > 20):
            aus.append(c)
            c = []
        c.append((t, w))
        if w[-1] in ".,:?!":
            aus.append(c)
            c = []
    return aus + ([c] if c else [])


# ----------------------------------------------------------------- Regie
class Regie:
    def __init__(self, spec, beats, total, audio=None, reihe=None):
        self.total, self.sfx, self._welt = total, [], None
        self.farbe = AKZENT.get(reihe, AKZENT["geld"])
        self.reihe = next((sc["kicker"] for sc in spec["scenes"] if sc.get("kicker")), "")
        self.los = zlib.crc32((spec["scenes"][0].get("text", "")).encode())
        zeiten = g.wortzeiten(beats, audio)
        self.sz, self.e, self._fotos = [], [], {}
        n = len(spec["scenes"])
        for i, sc in enumerate(spec["scenes"]):
            art = (sc.get("media") or {}).get("kind")
            if sc["type"] not in g.KANN or (sc["type"] == "media" and art not in (None, "photo")):
                raise ValueError(f"Szene '{sc['type']}/{art or '-'}' kann dieser Stil noch nicht")
            bs = [dict(b, w=z) for b, z in zip(beats, zeiten) if b["scene"] == i]
            for b, quelle in zip(bs, sc["beats"]):
                b["foto"] = next((f for f in (quelle.get("foto"), quelle.get("objekt")) if (f or {}).get("resolved")), None)
            t0 = bs[0]["start"]
            t1 = total if i == n - 1 else bs[-1]["start"] + bs[-1]["dur"]
            s = dict(sc, _bs=bs, _t0=t0, _t1=t1, _ort=g.Buehne._ort(sc.get("ort")), _i=i, _w=[x for b in bs for x in b["w"]])
            self._szene(s)
            self.sz.append(s)
        if not self.e:
            raise ValueError("keine Szenen")

    @property
    def welt(self):
        if self._welt is None:
            self._welt = g.Welt()
        return self._welt

    def _foto(self, m, person=False):
        if not m:
            return None
        if m["file"] not in self._fotos:
            self._fotos[m["file"]] = Bild(m, person)
        return self._fotos[m["file"]]

    # ---- Szene in Einstellungen zerlegen
    def _szene(self, s):
        typ, bs, t0, t1 = s["type"], s["_bs"], s["_t0"], s["_t1"]
        karten = s.get("cards") or []
        mit = [c for c in karten if (c.get("photo") or {}).get("resolved")]
        haupt = next((m for m in (s.get("media"), s.get("bg")) if isinstance(m, dict) and m.get("resolved")), None)
        grund = self._foto(mit[0]["photo"], True) if mit else self._foto(haupt, bool((haupt or {}).get("wiki")) and typ == "hook")
        for b in bs:
            if b["foto"]:
                b["bild"] = self._foto(b["foto"], bool(b["foto"].get("wiki")))
            else:
                b["bild"] = grund
        letztes = grund or next((b["bild"] for b in bs if b["bild"]), None) or (self.sz[-1]["_bild"] if self.sz else None)
        if letztes is None:
            raise ValueError(f"Szene {s['_i'] + 1} hat kein Foto")
        s["_bild"] = letztes
        teile = []   # (von, bis, art, Bild, Daten)
        if typ == "bignumber":
            teile.append((t0, t1, "zahl", letztes, None))
        elif typ == "question":
            teile.append((t0, t1, "frage", letztes, None))
        elif typ == "cards" and len(mit) == 2:
            teile.append((t0, t1, "paar", None, [(self._foto(c["photo"], True), c) for c in mit]))
        else:
            for b in bs:
                teile.append((b["start"], b["start"] + b["dur"], "hook" if typ == "hook" else "foto", b["bild"] or letztes, None))
            teile[-1] = (teile[-1][0], t1, *teile[-1][2:])
            if s["_ort"]:
                bis = min(t0 + 1.7, (t0 + t1) / 2)
                bis = min((w[0] for w in s["_w"] if w[0] > t0 + 1.1), key=lambda x: abs(x - bis), default=bis)
                teile = [(t0, bis, "globus", None, s["_ort"])] + [(max(a, bis), *r) for a, *r in teile if r[0] > bis + .3]
            teile = self._zitat(s, teile, mit)
        s["_erste"] = len(self.e)
        for teil in teile:
            self._schneiden(s, *teil)
        self._texte(s, mit)

    def _zitat(self, s, teile, mit):
        """Steht im Bildtext ein Zitat und fällt es im Ton, bekommt es eine eigene Einstellung."""
        texte = [s.get("text") or ""] + [c.get("small") or "" for c in s.get("cards") or []]
        z = next((m.group(1) for x in texte for m in [re.search(r"„([^“”\"]+)[“”\"]", x)] if m), None)
        if not z:
            return teile
        ziel, gesagt = [nur_wort(w) for w in z.split()], [nur_wort(w) for _, w in s["_w"]]
        k = next((i for i in range(len(gesagt)) if gesagt[i:i + len(ziel)] == ziel), None)
        if k is None:
            return teile
        von = max(s["_t0"], s["_w"][k][0] - .12)
        ende = s["_w"][k + len(ziel)][0] if k + len(ziel) < len(gesagt) else s["_t1"]
        bis = min(s["_t1"], max(ende, von + 1.5))
        if s["_t1"] - bis < .7:
            bis = s["_t1"]
        wer = mit[0]["big"] if mit else re.sub(r"^Quellen?:\s*", "", s.get("source") or "")
        satz = Satz([(w, False, t) for w, (t, _) in zip(z.split(), s["_w"][k:])], 900, 420, 190, farbe=TINTE, rand=0)
        bild = next((b["bild"] for b in reversed(s["_bs"]) if b["start"] <= von + .2 and b["bild"]), s["_bild"])
        self.zitate = getattr(self, "zitate", 0) + 1
        aus = []
        for t in teile:
            if t[0] < von - .3:
                aus.append((t[0], min(t[1], von), *t[2:]))
        aus.append((von, bis, "zitat", bild, (satz, wer, self.zitate % 2)))
        for t in teile:
            if t[1] > bis + .3:
                aus.append((max(t[0], bis), *t[1:]))
        self.sfx.append((von, "tief"))
        return aus

    def _schneiden(self, s, von, bis, art, bild, daten):
        """Lange Einstellungen am nächsten Wortanfang teilen und jeweils eine andere Kamera nehmen."""
        n = max(1, math.ceil((bis - von) / MAX_EINSTELLUNG)) if art in ("foto", "hook") else 1
        grenzen = [von]
        for j in range(1, n):
            soll = von + (bis - von) * j / n
            w = min((t - .05 for t, _ in s["_w"] if von + .8 < t < bis - .8), key=lambda x: abs(x - soll), default=soll)
            if w > grenzen[-1] + .7:
                grenzen.append(w)
        grenzen.append(bis)
        for a, b in zip(grenzen, grenzen[1:]):
            gleich = sum(1 for e in self.e if e["bild"] is bild and bild is not None)
            form = {2: "streifen", 3: "rahmen"}.get(gleich % 4) if art == "foto" else None
            self.e.append({"von": a, "bis": b, "art": art, "form": form, "bild": bild, "daten": daten, "sz": s, "nr": len(self.e),
                           "kam": self._kamera(bild, gleich, art, len(self.e))})

    def _kamera(self, bild, gleich, art, nr):
        """(Zoom von, Zoom bis, Zielhöhe, Schwenk) – jede Einstellung desselben Fotos sieht anders aus."""
        if bild is None:
            return None
        richtung = 1 if (self.los + nr) % 2 else -1
        if bild.person:
            y = 560 if art == "hook" else 620
            k = bild.kopf[2] if bild.kopf else .3
            nah = min(1.5, max(1.14, .36 / max(.1, k)))
            return [(1.0, 1.07, y, 0), (nah, nah * 1.05, y + 40, 0), (1.16, 1.04, y, 26 * richtung), (nah * .92, nah, y + 20, 0)][gleich % 4]
        return [(1.02, 1.12, 760, 90 * richtung), (1.42, 1.3, 740, -60 * richtung), (1.16, 1.28, 800, 130 * -richtung),
                (1.3, 1.08, 760, 0)][gleich % 4]

    # ---- Texte der Szene vorbereiten
    def _texte(self, s, mit):
        typ, t0 = s["type"], s["_t0"]
        s["_unter"], s["_schild"] = [], None
        if typ == "hook":
            w = zeiten_zuordnen(s.get("text", ""), s["_w"])
            erst = next((i for i, x in enumerate(w) if x[0][-1:] in ".?!:"), len(w) - 1)
            # Der erste Satz steht schon im ersten Bild, der Rest schlägt mit der Stimme ein.
            w = [(a, m, -1.0 if i <= erst else z) for i, (a, m, z) in enumerate(w)]
            s["_satz"] = Satz(w, 960, 560, 150, kasten=self.farbe)
            self.sfx.append((0.0, "tief"))
        elif typ == "question":
            s["_satz"] = Satz(zeiten_zuordnen(s.get("text", ""), s["_w"]), 940, 620, 150, kasten=self.farbe)
            if len(s["_bs"]) > 1:  # Gesprochenes vor der Frage bleibt Untertitel
                erste = min(z for _, _, z in zeiten_zuordnen(s.get("text", ""), s["_bs"][-1]["w"]))
                s["_satz"] = Satz(zeiten_zuordnen(s.get("text", ""), s["_bs"][-1]["w"]), 940, 620, 150, kasten=self.farbe)
                s["_unter"] = [q for b in s["_bs"][:-1] for q in gruppen(b["w"])]
                s["_frage"] = erste
        else:
            s["_unter"] = [q for b in s["_bs"] for q in gruppen(b["w"])]
            if typ == "bignumber":
                m = re.match(r"^(\D*?)(\d+)(\D.*)?$", re.sub(r"(?<=\d)\.(?=\d{3})", "", str(s.get("value", ""))))
                s["_zahl"] = (m.groups(default="") if m else None, str(s.get("value", "")), s.get("label", ""))
                self.sfx.append((t0 + .25, "tief"))
            elif len(mit) == 1:
                klein = mit[0].get("small", "")
                s["_schild"] = (mit[0]["big"], "" if "„" in klein else klein)
            elif typ == "cards" and not mit:
                s["_tafeln"] = [(c, next((b["start"] for b in s["_bs"] if b["stage"] >= c.get("stage", 0)), t0)) for c in s.get("cards") or []]
                self.sfx += [(z + .15, "plopp") for _, z in s["_tafeln"]]
            elif s.get("text") and "„" not in s["text"]:
                s["_schild"] = (s["text"], "")

    # ---- Einstellungen zeichnen
    def _bild(self, e, t):
        art, u, s = e["art"], t - e["von"], e["sz"]
        p = klemm(u / max(.5, e["bis"] - e["von"]))
        if e["bild"] is not None:
            z0, z1, y, schwenk = e["kam"]
            stoss = .07 * (1 - ease(u / .32)) if e["nr"] else 0
            z = z0 + (z1 - z0) * p + stoss
            a = e["bild"].zeichne(z, y, schwenk * (p - .5) + 3 * math.sin(t * 1.3), 3 * math.cos(t * 1.7), .012 + .05 * p)
        if art == "foto":
            if e["form"] == "rahmen":
                return self._rahmen(a, t, u)
            return dunkler(self._streifen(a, u) if e["form"] else a, "foto")
        if art == "hook":
            return dunkler(a, "hook")
        if art == "globus":
            return self._globus(e, u)
        if art == "paar":
            return self._paar(e, t, u)
        if art == "zitat":
            return self._zitatbild(e, t, u, a)
        if art == "zahl":
            a = zweiton(a, self.farbe)
            return cv2.multiply(a, (.8, .8, .8, 0))
        return cv2.multiply(zweiton(a, self.farbe), (.85, .85, .85, 0))  # frage

    def _globus(self, e, u):
        o = e["daten"]
        lon, lat, gr = g.lage(o["land"])
        if o["pfeil"]:
            b = g.lage(o["pfeil"])
            A, B = g.v3(lon, lat), g.v3(b[0], b[1])
            weite = math.degrees(math.acos(max(-1.0, min(1.0, float(A @ B)))))
            lon, lat = g.lonlat(g.zwischen(A, B, .5))
            nah = min(2.0, max(.3, 26.2 * (weite + (gr + b[2]) / 2) / 900))
        else:
            nah = min(1.6, max(.1, gr * 26.2 / 780))
        q = weich(u / 1.15)
        d = math.exp(math.log(min(3.2, nah * 5 + .6)) * (1 - q) + math.log(nah) * q) * (1 - .05 * klemm(u / 3))
        K = g.Kamera(lon - 16 * (1 - q), lat - 7 * (1 - q), d, 8 + 26 * q * (nah < 1), 860)
        al = klemm((u - .35) / .35)
        for land in (o["land"], o["pfeil"]):
            if land:
                self.welt.flagge(land)
        a = K.bild(self.welt, [(x, al) for x in (o["land"], o["pfeil"]) if x])
        if o["pfeil"]:
            a = g.bogen(a, K, g.lage(o["land"])[:2], g.lage(o["pfeil"])[:2], ease((u - .5) / .7))
        if o["punkt"]:
            a = g.nadel(a, K, *o["punkt"], u, .6)
        return dunkler(a, "foto")

    def _paar(self, e, t, u):
        """Zwei Personen als Abzüge nebeneinander, Namen auf dem weißen Rand. Gesichter bleiben ganz."""
        o = self._flaeche((22, 26, 40), t, 1.5)
        k = ease(u / .4)
        cv2.fillPoly(o, [np.int32([(0, 520), (int(W * k), 420), (int(W * k), 1000), (0, 1100)])], self.farbe, cv2.LINE_AA)
        for j, (b, c) in enumerate(e["daten"]):
            r = b.abzug(c["big"], c.get("small", ""))
            q, seite = ease((u - .15 * j) / .4), -1 if j == 0 else 1
            M = cv2.getRotationMatrix2D((r.shape[1] / 2, r.shape[0] / 2), -seite * 3 + seite * 14 * (1 - q) + .6 * math.sin(t * 1.2 + j), 1)
            einfuegen(o, cv2.warpAffine(r, M, r.shape[1::-1]), W / 2 + seite * (252 + 700 * (1 - q)) - r.shape[1] / 2, 750 - r.shape[0] / 2)
        return o

    def _streifen(self, a, u):
        """Das Foto fährt in vier Streifen ein, abwechselnd von oben und unten."""
        if u > .6:
            return a
        o, b = np.empty_like(a), W // 4
        o[:] = self.farbe
        for j in range(4):
            y = int(H * (1 - ease((u - .05 * j) / .42))) * (1 if j % 2 else -1)
            if abs(y) < H:
                o[max(0, y):H + min(0, y), j * b:(j + 1) * b] = a[max(0, -y):H - max(0, y), j * b:(j + 1) * b]
        return o

    def _flaeche(self, farbe, t, kraft=.86):
        o = np.empty((H, W, 3), np.uint8)
        o[:] = farbe
        o[raster(int(t * 24) % 40)] = tuple(int(c * kraft) for c in farbe)
        return o

    def _rahmen(self, a, t, u):
        """Foto als großer Abzug auf dunkler Fläche, die Farbe der Reihe liegt schräg dahinter."""
        o = self._flaeche((22, 26, 40), t, 1.5)
        k = ease(u / .4)
        x = int(-W + (W + 60) * k)
        cv2.fillPoly(o, [np.int32([(x - 60, 420), (x + W, 300), (x + W, 1010), (x - 60, 1130)])], self.farbe, cv2.LINE_AA)
        im = Image.new("RGBA", (800, 840), (255, 255, 255, 255))
        im.paste(Image.fromarray(cv2.resize(a[130:1250], (760, 788), interpolation=cv2.INTER_AREA)), (20, 20))
        r = np.asarray(schatten(im, 20, .5, 14))
        M = cv2.getRotationMatrix2D((r.shape[1] / 2, r.shape[0] / 2), 3 - 9 * (1 - k) + .7 * math.sin(t * 1.2), .8 + .2 * feder(u / .4))
        einfuegen(o, cv2.warpAffine(r, M, r.shape[1::-1]), W / 2 - r.shape[1] / 2, 720 - r.shape[0] / 2 + 160 * (1 - k), klemm(u / .1))
        return o

    def _zitatbild(self, e, t, u, a):
        """Farbfläche mit wanderndem Punktraster, Foto als schräge Karte, Zitat in großer Schrift."""
        satz, wer, bunt = e["daten"]
        o = self._flaeche(self.farbe if bunt else (246, 244, 238), t, .86 if bunt else .93)
        if not bunt:
            cv2.fillPoly(o, [np.int32([(0, 0), (W, 0), (W, int(560 * ease(u / .35))), (0, int(760 * ease(u / .35)))])], self.farbe, cv2.LINE_AA)
        k = feder(u / .38)
        karte = cv2.resize(a[180:1140, 60:1020], (620, 620), interpolation=cv2.INTER_AREA)
        rahmen = Image.new("RGBA", (660, 660), (255, 255, 255, 255))
        rahmen.paste(Image.fromarray(karte), (20, 20))
        r = np.asarray(schatten(rahmen, 18, .5, 14))
        w = (-4 if bunt else 4) + 7 * (1 - ease(u / .5)) + .8 * math.sin(t * 1.2)
        M = cv2.getRotationMatrix2D((r.shape[1] / 2, r.shape[0] / 2), w, .7 + .3 * k)
        einfuegen(o, cv2.warpAffine(r, M, r.shape[1::-1]), W / 2 - r.shape[1] / 2, 640 - r.shape[0] / 2 + (1 - ease(u / .3)) * 200, klemm(u / .1))
        setze(o, wort("“", 330, TINTE, None, 0, 900, 90), 56, 690, 330, .6 + .4 * k, klemm(u / .15))
        satz.zeichne(o, W / 2, 1010, t)
        if wer:
            x = (W - schrift(44, 700).getlength(wer)) / 2
            setze(o, wort(wer, 44, TINTE, None, 0, 700, 100), x, 1035 + satz.h + 60, 44, 1, klemm((u - .25) / .25))
        return o

    # ---- Übergang
    def _uebergang(self, art, e0, e1, t, q):
        a, b = self._mit_text(e0, min(t, e0["bis"])), self._mit_text(e1, max(t, e1["von"] + .02))
        s = weich(q)
        if art == "band":  # drei schräge Bänder in Akzentfarbe ziehen durch
            m = np.zeros((H, W), np.uint8)
            x = -500 + (W + 1300) * s
            cv2.fillPoly(m, [np.int32([(-600, 0), (x, 0), (x - 420, H), (-600, H)])], 255, cv2.LINE_AA)
            o = np.where(m[:, :, None] > 127, b, a)
            for j, (breit, f) in enumerate(((210, self.farbe), (90, WEISS), (46, TINTE))):
                x0 = x + [0, 230, 340][j] - 100
                cv2.fillPoly(o, [np.int32([(x0, 0), (x0 + breit, 0), (x0 + breit - 420, H), (x0 - 420, H)])], f, cv2.LINE_AA)
            return o
        if art == "zoom":  # durch das alte Bild hindurch ins neue
            def skal(im, k):
                M = np.float32([[k, 0, W / 2 * (1 - k)], [0, k, 760 * (1 - k)]])
                return cv2.warpAffine(im, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            u = klemm((q - .3) / .4)
            x = cv2.addWeighted(skal(a, 1 + 1.1 * s), 1 - u, skal(b, .72 + .28 * s), u, 0)
            n = int(26 * math.sin(math.pi * q)) // 2 * 2 + 1
            return cv2.blur(x, (n, n)) if n > 1 else x
        if art == "kreis":
            m = np.zeros((H, W), np.uint8)
            r = int(1450 * s)
            cv2.circle(m, (W // 2, 800), r, 255, -1, cv2.LINE_AA)
            o = np.where(m[:, :, None] > 127, b, a)
            if r > 20:
                cv2.circle(o, (W // 2, 800), r, self.farbe, max(2, int(34 * (1 - s))), cv2.LINE_AA)
            return o
        y = int(H * s)  # schub
        o = np.concatenate([a[y:], b[:y]], 0)
        n = 1 + int(110 * math.sin(math.pi * q))
        return cv2.blur(o, (1, n))

    # ---- Texte zeichnen
    def _mit_text(self, e, t):
        a, s, u = self._bild(e, t), e["sz"], t - e["von"]
        if not a.flags.writeable:
            a = a.copy()
        t0 = s["_t0"]
        if e["art"] == "hook":
            s["_satz"].zeichne(a, W / 2, 1500 - s["_satz"].h, t)
        elif e["art"] == "frage":
            self._frage(a, s, t)
        elif e["art"] == "zahl":
            self._zahl(a, s, t - t0)
        if s.get("_tafeln") and e["art"] != "globus":
            y = 640
            for c, von in s["_tafeln"]:
                im = tafel(c["big"], c.get("small", ""), self.farbe)
                auftritt(a, im, W / 2, y + im.shape[0] / 2 - 60, t, von + .15, s["_t1"])
                y += im.shape[0] - 120 + 28
        # Der Name steht nur auf dem Foto der Person, nicht auf dem Bild zu einem einzelnen Satz.
        if s["_schild"] and e["art"] == "foto" and (s["type"] != "cards" or e["bild"] is s["_bild"]):
            erste = next(x for x in self.e[s["_erste"]:] if x["art"] == "foto" and (s["type"] != "cards" or x["bild"] is s["_bild"]))
            self._schild(a, *s["_schild"], 1255 if e["form"] == "rahmen" else 1210, t - erste["von"] - .2)
        if e["art"] != "zitat" and not (s.get("_frage") and t > s["_frage"] - .15):
            self._untertitel(a, s, t)
        self._rand(a, e, t)
        return a

    def _schild(self, a, name, sub, y, u):
        """Bauchbinde ohne Kasten: Farbbalken wächst, Schrift schiebt sich dahinter hervor."""
        if u <= 0:
            return
        s = 72
        while schrift(s, 850, 100).getlength(name) > 900 and s > 40:
            s -= 2
        h = s * 1.05 + (54 if sub else 0)
        q, y0 = ease(u / .3), y - s * .9
        cv2.rectangle(a, (60, int(y0 + h * (1 - q))), (72, int(y0 + h)), self.farbe, -1)
        al, dx = klemm((u - .1) / .2), (1 - ease((u - .1) / .35)) * -50
        setze(a, wort(name, s, WEISS, None, 4, 850, 100), 96 + dx, y, s, 1, al)
        if sub:
            f = 42
            while schrift(f, 600).getlength(sub) > 900 and f > 26:
                f -= 2
            setze(a, wort(sub, f, (222, 228, 240), None, 3, 600, 100), 96 + dx * 1.4, y + 56, f, 1, klemm((u - .2) / .2))

    def _untertitel(self, a, s, t):
        x = [q for q in s["_unter"] if q[0][0] - .05 <= t]
        if not x or t > s["_t1"]:
            return
        w, z = x[-1], 112
        while schrift(z, 850, 95).getlength(" ".join(q[1] for q in w)) > 930:
            z -= 4
        f = schrift(z, 850, 95)
        sp = f.getlength(" ") + 6
        px = (W - sum(f.getlength(q[1]) for q in w) - sp * (len(w) - 1)) / 2
        aktiv = max(i for i, q in enumerate(w) if q[0] - .05 <= t)
        for i, (von, text) in enumerate(w):
            p = (t - von + .05) / .14
            if p > 0:
                setze(a, wort(text, z, self.farbe if i == aktiv else WEISS), px, TEXT_Y + z * .35, z, 1.18 - .18 * ease(p), klemm(p * 3))
            px += f.getlength(text) + sp

    def _zahl(self, a, s, u):
        teile, wert, label = s["_zahl"]
        if teile and int(teile[1]) >= 5 and u < 1.0:
            n = int(int(teile[1]) * ease((u - .1) / .85))
            wert = teile[0] + (f"{n:,}".replace(",", ".") if "." in wert else str(n)) + teile[2]
        k = 1.5 - .5 * ease((u - .05) / .22)
        voll, z = str(s.get("value", "")), 340
        while schrift(z, 850, 95).getlength(voll) > 940:
            z -= 6
        x = (W - schrift(z, 850, 95).getlength(wert)) / 2
        setze(a, wort(wert, z, WEISS, None, 9), x, 800, z, k, klemm((u - .05) / .1))
        b = int(860 * ease((u - .3) / .8))
        if b > 8:
            cv2.rectangle(a, (110, 880), (110 + b, 900), self.farbe, -1)
        f = schrift(56, 700, 100)
        for i, zeile in enumerate(umbruch(label, f, 900)):
            setze(a, wort(zeile, 56, WEISS, None, 5, 700, 100), (W - f.getlength(zeile)) / 2, 985 + i * 68, 56, 1, klemm((u - .35) / .25))

    def _frage(self, a, s, t):
        von = s.get("_frage", s["_t0"])
        s["_satz"].zeichne(a, W / 2, 760 - s["_satz"].h / 2, t)
        ende = max(z for _, _, z, _, _ in s["_satz"].w) + .35
        u = t - min(ende, self.total - 1.6)
        if u > 0 and t > von:  # Kommentarfeld, in dem getippt wird
            text = "Schreib es in die Kommentare"
            n = int(len(text) * klemm((u - .2) / .8))
            auftritt(a, eingabe(text[:n] + ("|" if int(t * 3) % 2 else ""), self.farbe), W / 2, 1230 + 5 * math.sin(t * 3), t, t - u, 999)

    def _rand(self, a, e, t):
        """Reihe oben, Quelle und Bildnachweis klein unten."""
        s = e["sz"]
        if self.reihe:
            im = plakette(self.reihe.upper(), self.farbe if e["art"] != "zitat" else TINTE, TINTE if e["art"] != "zitat" else WEISS)
            einfuegen(a, im, 60, 236)
        zeilen = list(s.get("lines") or []) if s["type"] == "question" else [s["source"]] if s.get("source") else []
        if e["bild"] is not None and e["bild"].nachweis:
            zeilen.append(e["bild"].nachweis)
        if e["art"] == "paar":
            zeilen += [b.nachweis for b, _ in e["daten"] if b.nachweis]
        if zeilen:
            im = kleintext(tuple(zeilen), TINTE if e["art"] == "zitat" else (226, 231, 242))
            einfuegen(a, im, (W - im.shape[1]) / 2, 1650 - im.shape[0])

    def bild(self, t):
        i = max([0] + [k for k, e in enumerate(self.e) if e["von"] <= t])
        for k in (i, i + 1):
            if 0 < k < len(self.e) and self.e[k]["sz"] is not self.e[k - 1]["sz"]:
                q = (t - self.e[k]["von"]) / WECHSEL + .5
                if 0 < q < 1:
                    n = self.e[k]["sz"]["_i"]
                    vorher = self.e[k - 1]["art"]
                    art = "kreis" if vorher == "globus" else UEBERGAENGE[(self.los + n * (1 + self.los % 3 // 2 * 2)) % 4]
                    return self._uebergang(art, self.e[k - 1], self.e[k], t, q)
        k = i
        if k and self.e[k - 1]["art"] == "globus" and t - self.e[k]["von"] < WECHSEL:
            return self._uebergang("kreis", self.e[k - 1], self.e[k], t, (t - self.e[k]["von"]) / WECHSEL)
        return self._mit_text(self.e[i], t)


# ----------------------------------------------------------------- Feste Bildteile
@functools.lru_cache(None)
def raster(v):
    yy, xx = np.mgrid[0:H, 0:W]
    r = 4 + 9 * (yy / H)
    return ((xx + v) % 40 - 20) ** 2 + ((yy + v) % 40 - 20) ** 2 < r ** 2


@functools.lru_cache(None)
def plakette(text, farbe, schriftfarbe):
    f = schrift(34, 850, 110)
    im = Image.new("RGBA", (int(f.getlength(text)) + 40, 58))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, 57), 10, fill=farbe)
    d.text((20, 30), text, font=f, fill=schriftfarbe, anchor="lm")
    return np.asarray(im)


@functools.lru_cache(None)
def kleintext(zeilen, farbe):
    f = schrift(24, 500)
    z = [x for l in zeilen for x in umbruch(l, f, 920)][:6]
    im = Image.new("RGBA", (960, 32 * len(z) + 8))
    d = ImageDraw.Draw(im)
    for i, l in enumerate(z):
        hell = sum(farbe) > 380
        d.text((480, 18 + i * 32), l, font=f, fill=farbe, anchor="mm", stroke_width=2 if hell else 0, stroke_fill=(6, 8, 16))
    return np.asarray(im)


@functools.lru_cache(None)
def tafel(gross, klein, farbe):
    f, k = schrift(64, 850, 100), schrift(42, 600)
    zg, zk = umbruch(gross, f, 780), umbruch(klein, k, 780) if klein else []
    h = int(len(zg) * 74 + len(zk) * 52 + 56)
    im = Image.new("RGBA", (900, h))
    im.paste((250, 250, 248, 255), (0, 0, 900, h), g.rund(900, h, 22))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((24, 26, 36, h - 26), 6, fill=farbe)
    y = 84
    for z in zg:
        d.text((64, y), z, font=f, fill=TINTE, anchor="ls")
        y += 74
    for z in zk:
        d.text((64, y - 14), z, font=k, fill=(86, 92, 108), anchor="ls")
        y += 52
    return np.asarray(schatten(im, 18, .5, 12))


@functools.lru_cache(64)
def eingabe(text, farbe):
    im = Image.new("RGBA", (900, 120))
    im.paste((250, 250, 248, 255), (0, 0, 900, 120), g.rund(900, 120, 60))
    d = ImageDraw.Draw(im)
    d.ellipse((22, 22, 98, 98), fill=farbe)
    d.ellipse((47, 36, 73, 62), fill=TINTE)
    d.pieslice((36, 66, 84, 114), 180, 360, fill=TINTE)
    d.text((124, 62), text, font=schrift(46, 650), fill=TINTE, anchor="lm")
    return np.asarray(schatten(im, 18, .5, 12))
