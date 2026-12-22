#!/usr/bin/env python3
"""Virale Reels aus der Nische finden und vermessen (Workflow "Virale Videos", kostet keine Tokens).

Liest ueber die offizielle Instagram-Schnittstelle (business_discovery) die letzten Beitraege der
Konten aus config.json -> "vergleich_konten". Viral heisst hier: deutlich mehr Aufrufe als bei
diesem Konto ueblich (Faktor gegen den Median). So zaehlt der Inhalt und nicht die Groesse des Kontos.

Die staerksten Reels werden kurz heruntergeladen und vermessen: Laenge, Schnitte, gesprochener
Einstieg, Bildbogen. Ins Repo kommen nur Zahlen, Link und der erste Satz (state/viral.json,
state/viral.md). Bildbogen und Transkripte landen im Ordner --material, den der Workflow
nur wenige Tage als Artefakt aufhebt. Fremde Videos werden nie weiterverwendet.

  python3 engine/viral.py [--material <ordner>]
"""
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import graph  # noqa: E402
from historie import load_json, note, save_json  # noqa: E402

BERLIN = ZoneInfo("Europe/Berlin")
LIMIT_CODES = (4, 17, 32, 613)
STANDARD = {"tage": 45, "min_alter_stunden": 24, "min_faktor": 2.0, "min_aufrufe": 20000,
            "min_reels_je_konto": 5, "min_basis_anteil": 0.05, "max_je_konto": 3, "liste": 30, "vermessen": 16}
FELDER = ("id,caption,like_count,comments_count,view_count,timestamp,permalink,"
          "media_type,media_product_type,media_url,thumbnail_url")


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00").replace("+0000", "+00:00"))


def erster_satz(text, woerter=14):
    """Erster Satz, gekuerzt: genug, um die Hook-Art zu erkennen, keine Kopie des Textes."""
    text = re.sub(r"\s+", " ", (text or "").strip())
    satz = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    teile = satz.split()
    return " ".join(teile[:woerter]) + (" …" if len(teile) > woerter else "")


def hole_konto(name):
    r = graph.get(graph.user_id(), fields=(
        f"business_discovery.username({name}){{followers_count,media_count,media.limit(50){{{FELDER}}}}}"))
    return r.get("business_discovery", {})


def reels_mit_faktor(name, konto, c, now):
    """Reels des Kontos im Zeitraum, jeweils mit Faktor gegen den Median des Kontos."""
    reels = []
    for m in konto.get("media", {}).get("data", []):
        if m.get("media_product_type") != "REELS" or not m.get("view_count") or not m.get("timestamp"):
            continue
        alter = now - ts(m["timestamp"])
        if timedelta(hours=c["min_alter_stunden"]) <= alter <= timedelta(days=c["tage"]):
            reels.append(m)
    if len(reels) < c["min_reels_je_konto"]:
        return [], None
    median = statistics.median(m["view_count"] for m in reels)
    # Konten mit vielen Test-Reels haben einen winzigen Median. Ohne Untergrenze waere dort alles "viral".
    basis = max(median, c["min_basis_anteil"] * (konto.get("followers_count") or 0), 1)
    out = [{
        "konto": name, "follower": konto.get("followers_count"), "link": m.get("permalink", ""),
        "gepostet": ts(m["timestamp"]).astimezone(BERLIN).strftime("%Y-%m-%d %H:%M"),
        "aufrufe": m["view_count"], "faktor": round(m["view_count"] / basis, 1),
        "likes": m.get("like_count"), "kommentare": m.get("comments_count"),
        "kommentare_pro_1000": round(1000 * (m.get("comments_count") or 0) / m["view_count"], 1),
        "text_anfang": erster_satz(m.get("caption")), "_url": m.get("media_url"), "_bild": m.get("thumbnail_url"), "_id": m["id"],
    } for m in reels]
    return out, median


def auswahl(alle, c):
    """Staerkste Ausreisser, hoechstens max_je_konto pro Konto, damit kein Konto die Liste fuellt."""
    treffer, je_konto = [], {}
    for r in sorted(alle, key=lambda x: -x["faktor"]):
        if r["faktor"] < c["min_faktor"] or r["aufrufe"] < c["min_aufrufe"]:
            continue
        if je_konto.get(r["konto"], 0) >= c["max_je_konto"]:
            continue
        je_konto[r["konto"]] = je_konto.get(r["konto"], 0) + 1
        treffer.append(r)
    return treffer[: c["liste"]]


def dauer(pfad):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", pfad],
                       capture_output=True, text=True, check=True)
    return round(float(r.stdout.strip()), 1)


def schnitte(pfad):
    """Zeitpunkte der Bildwechsel (Schwelle niedrig, damit auch weiche Blenden zaehlen)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", pfad, "-an", "-vf",
                        "scale=270:-2,select='gt(scene,0.1)',showinfo", "-f", "null", "-"],
                       capture_output=True, text=True, check=True)
    return [round(float(t), 1) for t in re.findall(r"pts_time:([\d.]+)", r.stderr) if float(t) > 0.2]


def bildbogen(pfad, ziel, sekunden):
    """Obere Reihe: die ersten 3 Sekunden im Halbsekundentakt. Darunter: das ganze Video verteilt."""
    schritt = max(sekunden / 12, 0.5)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", pfad, "-filter_complex",
                    "[0:v]split[a][b];"
                    "[a]trim=0:3,fps=2,scale=270:480:force_original_aspect_ratio=decrease,"
                    "pad=270:480:(ow-iw)/2:(oh-ih)/2,tile=6x1[oben];"
                    f"[b]fps=1/{schritt:.3f},scale=270:480:force_original_aspect_ratio=decrease,"
                    "pad=270:480:(ow-iw)/2:(oh-ih)/2,tile=6x2[unten];"
                    "[oben][unten]vstack", "-frames:v", "1", "-q:v", "4", ziel], check=True)


_modell = None


def transkript(pfad):
    """Gesprochener Text als Liste (Start, Ende, Text). Ohne faster-whisper: None."""
    global _modell
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    if _modell is None:
        _modell = WhisperModel("small", device="cpu", compute_type="int8")
    import numpy as np
    ton = subprocess.run(["ffmpeg", "-v", "error", "-i", pfad, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    if not ton:
        return []
    teile, _ = _modell.transcribe(np.frombuffer(ton, np.int16).astype(np.float32) / 32768, vad_filter=True)
    return [(round(t.start, 1), round(t.end, 1), t.text.strip()) for t in teile]


def titelbilder(reels, ziel):
    """Titelbilder als Tafel, 6 pro Reihe, in der Reihenfolge der Liste (leeres Feld = nicht abrufbar)."""
    with tempfile.TemporaryDirectory() as tmp:
        for i, r in enumerate(reels):
            roh = os.path.join(tmp, "roh")
            filter_ = "scale=270:480:force_original_aspect_ratio=decrease,pad=270:480:(ow-iw)/2:(oh-ih)/2"
            try:
                with urllib.request.urlopen(r["_bild"] or "", timeout=30) as q, open(roh, "wb") as f:
                    f.write(q.read())
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", roh, "-vf", filter_, "-frames:v", "1",
                                os.path.join(tmp, f"{i:03d}.png")], check=True)
            except (OSError, ValueError, subprocess.CalledProcessError):
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=270x480",
                                "-frames:v", "1", os.path.join(tmp, f"{i:03d}.png")], check=True)
        if reels:
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", os.path.join(tmp, "%03d.png"), "-vf",
                            f"tile=6x{(len(reels) + 5) // 6}", "-frames:v", "1", "-q:v", "4", ziel], check=True)


def vermesse(r, nr, material):
    with tempfile.TemporaryDirectory() as tmp:
        pfad = os.path.join(tmp, "v.mp4")
        try:
            with urllib.request.urlopen(r["_url"], timeout=120) as q, open(pfad, "wb") as f:
                f.write(q.read())
            r["dauer"] = dauer(pfad)
            s = schnitte(pfad)
            r["schnitte"] = len(s)
            r["schnitte_erste_3s"] = sum(1 for t in s if t <= 3)
            r["sekunden_pro_bild"] = round(r["dauer"] / (len(s) + 1), 1)
            try:
                text = transkript(pfad)
            except Exception as e:  # ohne Transkript bleiben Zahlen und Bildbogen trotzdem nutzbar
                print(f"   Transkript fehlgeschlagen: {type(e).__name__}: {e}")
                text = None
            if text is not None:
                woerter = sum(len(t[2].split()) for t in text)
                r["gesprochen"] = woerter >= 10
                if r["gesprochen"]:
                    r["erster_satz"] = erster_satz(" ".join(t[2] for t in text))
                    r["woerter_pro_sekunde"] = round(woerter / r["dauer"], 1)
            if material:
                name = f"{nr:02d}_{r['konto']}"
                bildbogen(pfad, os.path.join(material, name + ".jpg"), r["dauer"])
                if text:
                    with open(os.path.join(material, name + ".txt"), "w", encoding="utf-8") as f:
                        f.write(r["link"] + "\n\n" + "\n".join(f"{a:6.1f} {t}" for a, _, t in text) + "\n")
            r["vermessen"] = "ok"
        except (OSError, ValueError, subprocess.CalledProcessError) as e:
            r["vermessen"] = f"fehlgeschlagen ({type(e).__name__})"


def zahl(v):
    if v is None:
        return "–"
    return f"{v / 1e6:.1f} Mio.".replace(".", ",", 1) if v >= 1e6 else f"{v / 1000:.0f} Tsd." if v >= 10000 else f"{v:.0f}"


def bericht(treffer, konten, now):
    L = [f"# Virale Reels der Nische, Stand {now.astimezone(BERLIN):%d.%m.%Y}", "",
         "Automatisch aus engine/viral.py. Faktor = Aufrufe geteilt durch den Median des Kontos "
         "(mindestens 5 % der Follower). Aufrufe können bezahlte Werbung enthalten. "
         "Prinzip übernehmen (Hook-Art, Aufbau, Auslöser zum Teilen), nie Text, Bild oder Ton.", ""]
    gemessen = [r for r in treffer if r.get("vermessen") == "ok"]
    if gemessen:
        m = lambda k: statistics.median(r[k] for r in gemessen)  # noqa: E731
        L += ["## Mittelwerte der vermessenen Reels (Median)", "",
              f"- {len(gemessen)} Reels, Länge {m('dauer'):.0f} s, neues Bild alle {m('sekunden_pro_bild'):.1f} s, "
              f"{m('schnitte_erste_3s'):.0f} Schnitte in den ersten 3 Sekunden", ""]
    L += ["## Stärkste Ausreißer", ""]
    for i, r in enumerate(treffer, 1):
        zeile = (f"{i}. **{r['konto']}** ({r['gepostet'][:10]}): {r['faktor']}-fach, {zahl(r['aufrufe'])} Aufrufe, "
                 f"{r['kommentare_pro_1000']} Kommentare je 1000")
        if r.get("dauer"):
            zeile += f", {r['dauer']:.0f} s, Bildwechsel alle {r['sekunden_pro_bild']} s"
        L.append(zeile + f". {r['link']}")
        if r.get("erster_satz"):
            L.append(f"   - Gesprochener Einstieg: „{r['erster_satz']}“")
        L.append(f"   - Beitragstext: „{r['text_anfang']}“")
    if not treffer:
        L.append("Keine Ausreißer im Zeitraum.")
    L += ["", "## Konten", ""]
    for name, k in konten.items():
        L.append(f"- {name}: " + (k["fehler"] if k.get("fehler") else
                 f"{zahl(k['follower'])} Follower, {k['reels']} Reels im Zeitraum, Median {zahl(k['median'])} Aufrufe"))
    return "\n".join(L) + "\n"


def main():
    if not graph.ready():
        note("ℹ️ Instagram-Zugang fehlt (IG_USER_ID/IG_ACCESS_TOKEN). Nichts zu tun.")
        return 0
    material = sys.argv[sys.argv.index("--material") + 1] if "--material" in sys.argv else None
    if material:
        os.makedirs(material, exist_ok=True)
    cfg = load_json(os.path.join(ROOT, "config.json"), {})
    c = {**STANDARD, **cfg.get("viral", {})}
    now = datetime.now(timezone.utc)
    alle, konten = [], {}
    for name in cfg.get("vergleich_konten", []):
        name = name.strip().lstrip("@")
        try:
            k = hole_konto(name)
        except graph.GraphError as e:
            if graph.token_expired(e):
                note("❌ Instagram-Token abgelaufen oder ungültig.")
                return 1
            if e.code in LIMIT_CODES:  # gilt fuer die ganze App, also auch fuers Posten: sofort aufhoeren
                note(f"⏸️ Aufruflimit der Instagram-App erreicht, Abbruch nach {len(konten)} Konten. "
                     "state/viral.md bleibt auf dem alten Stand.")
                return 1
            konten[name] = {"fehler": f"nicht abrufbar ({str(e)[:120]})"}
            continue
        reels, median = reels_mit_faktor(name, k, c, now)
        konten[name] = {"follower": k.get("followers_count"), "reels": len(reels), "median": median}
        alle += reels
    if konten and all(k.get("fehler") for k in konten.values()):
        note("❌ Kein Konto abrufbar: " + next(iter(konten.values()))["fehler"])
        return 1

    print(f"Von {len(alle)} Reels liefert die Schnittstelle {sum(1 for r in alle if r['_url'])} Videos "
          f"und {sum(1 for r in alle if r['_bild'])} Titelbilder")
    heikel = re.compile(cfg.get("news", {}).get("heikel") or r"(?!)", re.I)
    alle = [r for r in alle if not heikel.search(r["text_anfang"])]
    treffer = auswahl(alle, c)
    # Instagram gibt nur einen Teil der Videos heraus. Fuer den Rest gibt es Titelbild, Text und Zahlen.
    mit_video = [(i, r) for i, r in enumerate(treffer, 1) if r["_url"]]
    for i, r in mit_video[: c["vermessen"]]:
        vermesse(r, i, material)
        print(f"{i:2} {r['konto']} {r['faktor']}x: {r['vermessen']}")
    if material:
        save_json(os.path.join(material, "alle.json"),
                  [{k: v for k, v in r.items() if not k.startswith("_")} for r in alle])
        # Gegenprobe: die schwaechsten Reels derselben Konten. Was dort genauso vorkommt, erklaert keinen Erfolg.
        namen = {r["konto"] for r in treffer}
        schwach = []
        for name in sorted(namen):
            schwach += sorted((r for r in alle if r["konto"] == name), key=lambda x: x["faktor"])[:2]
        titelbilder(treffer, os.path.join(material, "titelbilder_viral.jpg"))
        titelbilder(schwach, os.path.join(material, "titelbilder_schwach.jpg"))
        with open(os.path.join(material, "schwach.txt"), "w", encoding="utf-8") as f:
            for i, r in enumerate(schwach, 1):
                f.write(f"{i}. {r['konto']} {r['faktor']}x, {zahl(r['aufrufe'])}: {r['text_anfang']} {r['link']}\n")
    for r in treffer:
        r.pop("_url"), r.pop("_bild"), r.pop("_id")
    save_json(os.path.join(ROOT, "state", "viral.json"),
              {"stand": now.isoformat(timespec="minutes"), "konten": konten, "reels": treffer})
    with open(os.path.join(ROOT, "state", "viral.md"), "w", encoding="utf-8") as f:
        f.write(bericht(treffer, konten, now))
    note(f"🔥 {len(treffer)} virale Reels aus {sum(1 for k in konten.values() if not k.get('fehler'))} Konten "
         f"(von {len(alle)} geprüften Reels)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
