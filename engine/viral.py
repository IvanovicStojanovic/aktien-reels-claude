#!/usr/bin/env python3
"""Virale Reels aus der Nische finden und vermessen (Workflow "Virale Videos", kostet keine Tokens).

Liest ueber die offizielle Instagram-Schnittstelle (business_discovery) die letzten Beitraege der
Konten aus config.json -> "vergleich_konten". Viral heisst hier: deutlich mehr Aufrufe als bei
diesem Konto ueblich (Faktor gegen den Median). So zaehlt der Inhalt und nicht die Groesse des Kontos.

Danach zwei Auswertungen:
1. Vergleich je Konto: staerkstes gegen schwaechstes Viertel. Nur was sich dort unterscheidet, kann
   den Erfolg miterklaeren (Merkmale aus Beitragstext, Schrift und Gesichtern im Titelbild, Uhrzeit).
2. Videos, die Instagram herausgibt (nur ein kleiner Teil): Laenge, Bildwechsel, gesprochener Einstieg.

Das Repo ist oeffentlich: Bilder und Videos anderer Konten werden nur im Speicher des Laufs gelesen
und nie gespeichert. Ins Repo kommen Zahlen, Links und gekuerzte Textanfaenge.

  python3 engine/viral.py
"""
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import graph  # noqa: E402
from historie import load_json, note, save_json  # noqa: E402

BERLIN = ZoneInfo("Europe/Berlin")
STANDARD = {"tage": 45, "min_alter_stunden": 24, "min_faktor": 2.5, "min_aufrufe": 20000,
            "min_reels_je_konto": 5, "min_basis_anteil": 0.05, "min_anteil": 0.005, "max_je_konto": 3, "liste": 30, "max_videos": 40,
            "konten_pro_lauf": 7, "beitraege_je_konto": 25, "pause_sekunden": 20}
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


def konten_heute(konten, c, now):
    """Pro Woche nur ein Teil der Konten, reihum. Alle Workflows teilen sich eine App: Viele Abfragen am Stück
    haben am 22.12.2026 zweimal das Aufruflimit ausgelöst, danach war der Zugang gesperrt."""
    n = min(c["konten_pro_lauf"], len(konten))
    start = (now.date().toordinal() // 7) * n
    return [konten[(start + i) % len(konten)] for i in range(n)]


def fruehere(alt, konten, now):
    """Reels und Konten der letzten vier Wochenläufe aus state/viral.json, damit Liste und Vergleich trotz
    Rotation auf allen Konten beruhen. Gerade neu gelesene Konten ersetzen ihren alten Stand."""
    grenze = (now - timedelta(days=27)).isoformat()
    behalten = {n: k for n, k in alt.get("konten", {}).items() if n not in konten and k.get("gelesen", "") >= grenze}
    return [r for r in alt.get("gelesen", []) if r["konto"] in behalten], behalten


def hole_konto(name, beitraege):
    r = graph.get(graph.user_id(), fields=(
        f"business_discovery.username({name}){{followers_count,media_count,media.limit({beitraege}){{{FELDER}}}}}"))
    return r.get("business_discovery", {})


def reels_mit_faktor(name, konto, c, now):
    """Reels des Kontos im Zeitraum, jeweils mit Faktor gegen den Median des Kontos."""
    # Test-Reels (nur Nicht-Followern gezeigt, oft unter 200 Aufrufe) wuerden Median und Vergleich verzerren
    untergrenze = c["min_anteil"] * (konto.get("followers_count") or 0)
    reels = []
    for m in konto.get("media", {}).get("data", []):
        if m.get("media_product_type") != "REELS" or not m.get("view_count") or not m.get("timestamp"):
            continue
        if m["view_count"] < untergrenze:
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
        "text_anfang": erster_satz(m.get("caption")), "_url": m.get("media_url"), "_text": m.get("caption") or "", "_bild": m.get("thumbnail_url"),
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


_modell = None


def transkript(pfad):
    """Gesprochener Text der ersten 40 Sekunden als Liste (Start, Ende, Text). Ohne faster-whisper: None."""
    global _modell
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    if _modell is None:
        _modell = WhisperModel("small", device="cpu", compute_type="int8")
    import numpy as np
    ton = subprocess.run(["ffmpeg", "-v", "error", "-i", pfad, "-t", "40", "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    if not ton:
        return []
    teile, _ = _modell.transcribe(np.frombuffer(ton, np.int16).astype(np.float32) / 32768, vad_filter=True)
    return [(round(t.start, 1), round(t.end, 1), t.text.strip()) for t in teile]


def titelbild(r):
    """Liest die Schrift (Tesseract) und zaehlt Gesichter (OpenCV) im Titelbild."""
    import cv2
    import numpy as np
    if not r.get("_bild"):
        return
    try:
        with urllib.request.urlopen(r["_bild"], timeout=30) as q:
            bild = cv2.imdecode(np.frombuffer(q.read(), np.uint8), cv2.IMREAD_GRAYSCALE)
        if bild is None:
            return
        bild = cv2.resize(bild, (1080, round(bild.shape[0] * 1080 / bild.shape[1])))
        erkenner = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        r["gesichter"] = len(erkenner.detectMultiScale(bild, 1.1, 8, minSize=(110, 110)))
        tsv = subprocess.run(["tesseract", "stdin", "stdout", "-l", "deu", "--psm", "11", "tsv"],
                             input=cv2.imencode(".png", bild)[1].tobytes(), capture_output=True, check=True,
                             env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout.decode(errors="replace")
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        print(f"   Titelbild {r['konto']}: {type(e).__name__}")
        return
    woerter = []
    for zeile in tsv.splitlines()[1:]:
        f = zeile.split("\t")
        # sicher erkannt, gross genug fuer eine Schlagzeile (kein Kleingedrucktes) und ein echtes Wort
        if len(f) == 12 and float(f[10]) >= 70 and int(f[9]) >= 28 and re.search(r"\w{2,}", f[11]):
            woerter.append(f[11].strip())
    r["titelbild_woerter"] = len(woerter)
    r["titelbild_text"] = " ".join(woerter[:12]) + (" …" if len(woerter) > 12 else "")


def merkmale(r):
    """Ja/Nein-Merkmale fuer den Vergleich stark gegen schwach. None = nicht messbar."""
    t = r["text_anfang"]
    bild = r.get("titelbild_woerter")
    return {
        "Beitragstext beginnt mit Frage": "?" in t,
        "Zahl im ersten Satz": bool(re.search(r"\d", t)),
        "Direkte Ansprache (du, dein, ihr)": bool(re.search(r"\b(du|dir|dich|dein\w*|ihr|euch|eure?\w*)\b", t, re.I)),
        "Zitat im ersten Satz": bool(re.search(r"[„“\"»]", t)),
        "Gesicht im Titelbild": None if r.get("gesichter") is None else r["gesichter"] > 0,
        "Titelbild ohne Schrift": None if bild is None else bild == 0,
        "Titelbild mit 1 bis 7 Wörtern": None if bild is None else 1 <= bild <= 7,
        "Titelbild mit mehr als 7 Wörtern": None if bild is None else bild > 7,
        "Zahl im Titelbild": None if bild is None else bool(re.search(r"\d", r["titelbild_text"])),
        "Gepostet 6 bis 11 Uhr": 6 <= int(r["gepostet"][11:13]) < 11,
        "Gepostet 11 bis 17 Uhr": 11 <= int(r["gepostet"][11:13]) < 17,
        "Gepostet 17 bis 23 Uhr": 17 <= int(r["gepostet"][11:13]) < 23,
    }


def viertel(alle):
    """Je Konto staerkstes und schwaechstes Viertel. So vergleicht sich jedes Konto mit sich selbst."""
    stark, schwach = [], []
    for name in {r["konto"] for r in alle}:
        reels = sorted((r for r in alle if r["konto"] == name), key=lambda x: -x["aufrufe"])
        n = len(reels) // 4
        if n:
            stark += reels[:n]
            schwach += reels[-n:]
    return stark, schwach


def vergleiche(stark, schwach):
    out = []
    for name in merkmale(stark[0]) if stark else []:
        a = [m for m in (merkmale(r)[name] for r in stark) if m is not None]
        b = [m for m in (merkmale(r)[name] for r in schwach) if m is not None]
        if len(a) >= 20 and len(b) >= 20:
            pa, pb = sum(a) / len(a), sum(b) / len(b)
            p = (sum(a) + sum(b)) / (len(a) + len(b))
            fehler = (p * (1 - p) * (1 / len(a) + 1 / len(b))) ** 0.5
            out.append({"merkmal": name, "stark": round(pa, 3), "schwach": round(pb, 3),
                        "deutlich": bool(fehler and abs(pa - pb) / fehler >= 2)})
    return out


def vermesse(r):
    with tempfile.TemporaryDirectory() as tmp:
        pfad = os.path.join(tmp, "v.mp4")
        try:
            with urllib.request.urlopen(r["_url"], timeout=120) as q, open(pfad, "wb") as f:
                f.write(q.read())
            sekunden = dauer(pfad)
            s = schnitte(pfad)
        except (OSError, ValueError, subprocess.CalledProcessError) as e:
            print(f"   Video {r['konto']}: {type(e).__name__}")
            return
        r.update(dauer=sekunden, schnitte=len(s), schnitte_erste_3s=sum(1 for t in s if t <= 3),
                 sekunden_pro_bild=round(sekunden / (len(s) + 1), 1))
        try:
            text = transkript(pfad)
        except Exception as e:  # ohne Transkript bleiben die Zahlen trotzdem nutzbar
            print(f"   Transkript {r['konto']}: {type(e).__name__}: {e}")
            return
        woerter = sum(len(t[2].split()) for t in text or [])
        r["gesprochen"] = woerter >= 10
        if r["gesprochen"]:
            r["erster_satz"] = erster_satz(" ".join(t[2] for t in text))
            r["woerter_pro_sekunde"] = round(woerter / min(sekunden, 40), 1)


def zahl(v):
    if v is None:
        return "–"
    return f"{v / 1e6:.1f} Mio.".replace(".", ",", 1) if v >= 1e6 else f"{v / 1000:.0f} Tsd." if v >= 10000 else f"{v:.0f}"


def reel_zeilen(reels):
    L = []
    for i, r in enumerate(reels, 1):
        z = (f"{i}. **{r['konto']}** ({r['gepostet'][:10]}): {zahl(r['aufrufe'])} Aufrufe, "
             f"{str(r['faktor']).replace('.', ',')}-fach")
        if r.get("dauer"):
            z += f", {r['dauer']:.0f} s, Bildwechsel alle {r['sekunden_pro_bild']:.1f} s"
        L += [f"{z}. {r['link']}", f"   - Beitragstext: {r['text_anfang']}"]
        if r.get("titelbild_text"):
            L.append(f"   - Schrift im Titelbild (automatisch gelesen): {r['titelbild_text']}")
        if r.get("erster_satz"):
            L.append(f"   - Gesprochener Einstieg: {r['erster_satz']}")
    return L


def bericht(treffer, schwach_liste, vergleich, anzahl, videos, konten, now):
    pz = lambda v: f"{v * 100:.0f} %"  # noqa: E731
    L = [f"# Virale Reels der Nische, Stand {now.astimezone(BERLIN):%d.%m.%Y}", "",
         "Automatisch aus engine/viral.py. Faktor = Aufrufe geteilt durch den Median des Kontos "
         "(mindestens 5 % der Follower). Reels mit Aufrufen unter 0,5 % der Follower gelten als "
         "Test-Reels und zählen nicht. Aufrufe können bezahlte Werbung enthalten. "
         "Prinzip übernehmen (Hook-Art, Aufbau, Auslöser zum Teilen), nie Text, Bild oder Ton.", "",
         "## Was starke von schwachen Reels unterscheidet", "",
         f"Je Konto stärkstes gegen schwächstes Viertel, zusammen {anzahl[0]} gegen {anzahl[1]} Reels. "
         "Fett = Unterschied größer als der übliche Zufall. Ein Zusammenhang, kein Beweis für die Ursache.", ""]
    for v in sorted(vergleich, key=lambda x: -abs(x["stark"] - x["schwach"])):
        m = f"**{v['merkmal']}**" if v["deutlich"] else v["merkmal"]
        L.append(f"- {m}: stark {pz(v['stark'])}, schwach {pz(v['schwach'])}")
    if videos:
        md = lambda k: statistics.median(r[k] for r in videos)  # noqa: E731
        L += ["", f"Vermessene Videos: {len(videos)} (mehr gibt Instagram nicht heraus). Median: {md('dauer'):.0f} s lang, "
              f"neues Bild alle {md('sekunden_pro_bild'):.1f} s."]
    L += ["", "## Stärkste Ausreißer", ""] + (reel_zeilen(treffer) or ["Keine Ausreißer im Zeitraum."])
    L += ["", "## Gegenprobe: schwächste Reels derselben Konten", ""] + reel_zeilen(schwach_liste)
    L += ["", "## Konten", ""]
    for name, k in konten.items():
        L.append(f"- {name}: " + (k["fehler"] if k.get("fehler") else
                 f"{zahl(k['follower'])} Follower, {k['reels']} Reels im Zeitraum, Median {zahl(k['median'])} Aufrufe"))
    return "\n".join(L) + "\n"


def main():
    if not graph.ready():
        note("ℹ️ Instagram-Zugang fehlt (IG_USER_ID/IG_ACCESS_TOKEN). Nichts zu tun.")
        return 0
    cfg = load_json(os.path.join(ROOT, "config.json"), {})
    c = {**STANDARD, **cfg.get("viral", {})}
    now = datetime.now(timezone.utc)
    alle, konten = [], {}
    for name in konten_heute(cfg.get("vergleich_konten", []), c, now):
        name = name.strip().lstrip("@")
        if konten:
            time.sleep(c["pause_sekunden"])
        try:
            k = hole_konto(name, c["beitraege_je_konto"])
        except graph.GraphError as e:
            if graph.token_expired(e):
                note("❌ Instagram-Token abgelaufen oder ungültig.")
                return 1
            if graph.limit_erreicht(e):  # gilt fuer die ganze App, also auch fuers Posten: sofort aufhoeren
                note(f"⏸️ Aufruflimit oder Sperre der Instagram-App, Abbruch nach {len(konten)} Konten. "
                     "state/viral.md bleibt auf dem alten Stand.")
                return 1
            konten[name] = {"fehler": f"nicht abrufbar ({str(e)[:120]})"}
            continue
        reels, median = reels_mit_faktor(name, k, c, now)
        konten[name] = {"follower": k.get("followers_count"), "reels": len(reels), "median": median,
                        "gelesen": now.isoformat(timespec="minutes")}
        alle += reels
    if konten and all(k.get("fehler") for k in konten.values()):
        note("❌ Kein Konto abrufbar: " + next(iter(konten.values()))["fehler"])
        return 1

    heikel = re.compile(cfg.get("news", {}).get("heikel") or r"(?!)", re.I)
    alle = [r for r in alle if not heikel.search(r["_text"])]
    alte_reels, alte_konten = fruehere(load_json(os.path.join(ROOT, "state", "viral.json"), {}), konten, now)
    alle += alte_reels
    konten.update(alte_konten)
    treffer = auswahl(alle, c)
    stark, schwach = viertel(alle)
    schwach_liste = sorted(schwach, key=lambda x: x["faktor"])[:15]

    # id() statt Liste: ein Reel kann in mehreren Gruppen stecken, soll aber nur einmal gelesen werden
    bilder = list({id(r): r for r in treffer + stark + schwach}.values())
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(titelbild, bilder))
    mit_video = [r for r in alle if r.get("_url")][: c["max_videos"]]
    for r in mit_video:
        vermesse(r)
    videos = [r for r in alle if r.get("dauer")]
    print(f"{sum(1 for r in bilder if r.get('titelbild_woerter') is not None)} von {len(bilder)} Titelbildern gelesen, "
          f"{sum(1 for r in mit_video if r.get('dauer'))} von {len(mit_video)} Videos vermessen")

    vergleich = vergleiche(stark, schwach)
    offen = lambda rs: [{k: v for k, v in r.items() if not k.startswith("_")} for r in rs]  # noqa: E731
    save_json(os.path.join(ROOT, "state", "viral.json"),
              {"stand": now.isoformat(timespec="minutes"), "vergleich": vergleich, "konten": konten,
               "reels": offen(treffer), "schwach": offen(schwach_liste), "videos": offen(videos), "gelesen": offen(alle)})
    with open(os.path.join(ROOT, "state", "viral.md"), "w", encoding="utf-8") as f:
        f.write(bericht(treffer, schwach_liste, vergleich, (len(stark), len(schwach)), videos, konten, now))
    note(f"🔥 {len(treffer)} virale Reels aus {sum(1 for k in konten.values() if not k.get('fehler'))} Konten "
         f"(von {len(alle)} geprüften Reels)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
