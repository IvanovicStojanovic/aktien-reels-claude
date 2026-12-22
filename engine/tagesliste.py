#!/usr/bin/env python3
"""Tagesliste für Ivan: frische Beiträge passender Konten, unter denen sich ein eigener Kommentar lohnt.

Liest nur (business_discovery) und schreibt Zeilen "BEITRAG {json}" und "FOLGEN {json}" ins Log.
Folgen und Kommentieren bei anderen macht Ivan selbst: Fürs Folgen gibt es keine offizielle Schnittstelle,
und automatisierte Aktionen bei Fremden können das Konto kosten.

  python3 engine/tagesliste.py            Liste für heute
  python3 engine/tagesliste.py --pruefen  zeigt, welche Konten aus config.json abrufbar sind
"""
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import graph  # noqa: E402
from historie import load_json, note  # noqa: E402

CONFIG = load_json(os.path.join(ROOT, "config.json"), {})
AKT = CONFIG.get("aktivitaet", {})
NEWS = CONFIG.get("news", {})


def konto(name):
    r = graph.get(graph.user_id(), fields=(
        f"business_discovery.username({name}){{username,name,followers_count,media_count,"
        "media.limit(8){caption,like_count,comments_count,timestamp,permalink}}"))
    return r["business_discovery"]


def passt(caption):
    """Punkte für das Thema: Firmen und Rubriken des Kanals; None bei heiklen oder gesperrten Themen."""
    text = (caption or "").lower()
    if any(NEWS.get(k) and re.search(NEWS[k], text) for k in ("heikel", "sperre")):
        return None
    if re.search(r"gewinnspiel|\banzeige\b|\bwerbung\b", text):
        return None
    punkte = sum(k["gewicht"] for k in NEWS.get("kategorien", {}).values() if re.search(k["muster"], text))
    firmen = [f for f, namen in CONFIG.get("companies", {}).items()
              if any(re.search(rf"\b{re.escape(n.lower())}\b", text) for n in namen)]
    return punkte + 2 * min(len(firmen), 2)


def bewerten(bd, now):
    """Bester frischer Beitrag eines Kontos. Kleinere Konten zählen mehr, dort geht ein Kommentar nicht unter."""
    best = None
    for m in bd.get("media", {}).get("data", []):
        alter = (now - datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00"))) / timedelta(hours=1)
        thema = passt(m.get("caption"))
        if alter > AKT.get("max_alter_stunden", 30) or not thema or thema <= 0:
            continue
        komm = m.get("comments_count") or 0
        punkte = thema + min(komm, 30) / 10 - max(0, komm - 150) / 100 - alter / 12
        if (bd.get("followers_count") or 0) > 500_000:
            punkte -= 3
        if best is None or punkte > best["punkte"]:
            best = {"konto": bd["username"], "follower": bd.get("followers_count"), "link": m.get("permalink"),
                    "alter_stunden": round(alter), "kommentare": komm, "likes": m.get("like_count"),
                    "punkte": round(punkte, 1), "caption": (m.get("caption") or "")[:900]}
    return best


def folgen(konten, heute):
    """Jeden Tag die nächsten Konten der Liste, bis alle einmal dran waren."""
    n = AKT.get("folgen_pro_tag", 2)
    i = (heute - date.fromisoformat(AKT.get("start", str(heute)))).days * n
    return konten[i:i + n] if i >= 0 else []


def auswahl(konten, heute):
    """Konten für heute: ein Fenster, das täglich weiterrückt, plus die Folgen-Vorschläge. Ein Aufruf je Konto,
    das Aufruflimit der App teilen sich alle Workflows."""
    n = min(AKT.get("abfragen_pro_tag", 15), len(konten))
    i = heute.toordinal() * n
    fenster = [konten[(i + k) % len(konten)] for k in range(n)]
    return list(dict.fromkeys(folgen(konten, heute) + fenster))


def main():
    if not graph.ready():
        note("❌ IG_USER_ID oder IG_ACCESS_TOKEN fehlt")
        return 1
    now = datetime.now(timezone.utc)
    heute = now.astimezone(ZoneInfo("Europe/Berlin")).date()
    alle = AKT.get("konten", [])
    namen = alle if "--pruefen" in sys.argv else auswahl(alle, heute)
    treffer, daten = [], {}
    for name in namen:
        try:
            daten[name] = bd = konto(name)
        except graph.GraphError as e:
            if graph.token_expired(e):
                raise
            if graph.limit_erreicht(e):
                note("⚠️ Aufruflimit der App erreicht, Abfrage abgebrochen")
                break
            print(f"NICHT ABRUFBAR {name}: {e}")
            continue
        if "--pruefen" in sys.argv:
            media = bd.get("media", {}).get("data", [])
            print("KONTO " + json.dumps({"konto": name, "name": bd.get("name"), "follower": bd.get("followers_count"),
                                         "letzter": media[0]["timestamp"][:10] if media else None,
                                         "kommentare": [m.get("comments_count") for m in media],
                                         "beispiel": (media[0].get("caption") or "")[:90] if media else None},
                                        ensure_ascii=False))
        b = bewerten(bd, now)
        if b:
            treffer.append(b)
    for b in sorted(treffer, key=lambda b: -b["punkte"])[:AKT.get("beitraege_pro_tag", 5)]:
        print("BEITRAG " + json.dumps(b, ensure_ascii=False))
    for name in folgen(alle, heute):
        bd = daten.get(name)
        if bd:
            print("FOLGEN " + json.dumps({"konto": name, "name": bd.get("name"), "follower": bd.get("followers_count"),
                                          "link": f"https://www.instagram.com/{name}/"}, ensure_ascii=False))
    note(f"Tagesliste: {len(daten)} von {len(namen)} Konten abrufbar, {len(treffer)} mit passendem frischem Beitrag")
    return 0 if daten else 1


if __name__ == "__main__":
    sys.exit(main())
