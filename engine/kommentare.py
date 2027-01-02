#!/usr/bin/env python3
"""Antworten auf Kommentare unter den EIGENEN Reels (offizielle Schnittstelle, Workflow "Kommentare").

  abruf                    offene Kommentare als Zeilen "KOMMENTAR {json}" ins Log schreiben
  antworten [--freigeben]  Antworten aus antworten/*.json posten
  erster --id ID           erster eigener Kommentar unter dem gerade geposteten Reel (Workflow "Posten")

Das Repo ist öffentlich: Nutzernamen und Kommentartexte werden deshalb nie gespeichert, im Log steht
nur der Text ohne Namen und @-Erwähnungen. Kommentiert wird ausschließlich unter eigenen Beiträgen.

Auftrag: antworten/<name>.json = [{"comment_id": "...", "text": "...", "heikel": false}]
Ohne --freigeben nur mit config.json kommentare.automatisch=true und nie bei "heikel".
Braucht die Berechtigung instagram_manage_comments.
"""
import argparse
import glob
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import graph  # noqa: E402
from historie import load_json, note, save_json  # noqa: E402

RECHT = "instagram_manage_comments"
PROTOKOLL = os.path.join(ROOT, "state", "kommentare.json")
RULES = {"automatisch": False, "max_pro_lauf": 10, "tage": 14, "erster_kommentar_warten_sekunden": 240}
RULES.update({k: v for k, v in load_json(os.path.join(ROOT, "config.json"), {}).get("kommentare", {}).items()
              if not k.startswith("_")})
MAX_ZEICHEN = 300
# Meldet Instagram nach Angaben anderer Anbieter, wenn es einen Kommentar für Spam hält (Text der Meldung ist irreführend)
SPAM_CODES = {1772107, 1772111}
ERSATZFRAGEN = ["Was ist eure Meinung dazu? 👇", "Wie seht ihr das? Schreibt es gern in die Kommentare.",
                "Was denkt ihr, wie geht das weiter?", "Findet ihr das richtig oder falsch? 👇"]
VERBOTEN = [
    (r"https?://|www\.", "enthält einen Link"),
    (r"\b(?:kauft?|verkauft?|kaufen|verkaufen|einsteigen|aussteigen|nachkaufen)\b.{0,30}\b(?:jetzt|sofort|unbedingt)\b"
     r"|\b(?:jetzt|sofort|unbedingt)\b.{0,30}\b(?:kaufen|verkaufen|einsteigen|aussteigen|nachkaufen)\b"
     r"|\b(?:kaufempfehlung|kursziel|garantiert)\b", "klingt nach Anlageberatung"),
]


def ohne_namen(text):
    return re.sub(r"@[\w.]+", "@…", text or "").strip()


def text_fehler(text):
    text = (text or "").strip()
    if not text:
        return "leer"
    if len(text) > MAX_ZEICHEN:
        return f"länger als {MAX_ZEICHEN} Zeichen"
    for muster, grund in VERBOTEN:
        if re.search(muster, text, re.I):
            return grund
    return None


def erster_text(item):
    """Frage für den ersten eigenen Kommentar: aus dem Auftrag ("erster_kommentar"), sonst eine allgemeine.
    Bei heiklen Themen nie die allgemeine."""
    text = (item.get("erster_kommentar") or "").strip()
    if text and not text_fehler(text):
        return text
    if item.get("heikel"):
        return None
    return ERSATZFRAGEN[sum(map(ord, item.get("id", ""))) % len(ERSATZFRAGEN)]


def erster_kommentar(item, media_id):
    """Kommentiert das eigene, gerade gepostete Reel. Gibt die Kommentar-ID zurück oder None."""
    text = erster_text(item)
    if RULES.get("erster_kommentar") is not True or not text:
        return None
    return graph.post(f"{media_id}/comments", message=text).get("id")


def cmd_erster(rid):
    """Einmaliger Versuch, einige Minuten nach dem Reel. Kein zweiter Versuch: Lehnt Instagram ab, sagt das Log
    warum und nennt den Text, damit Ivan ihn von Hand schreiben kann. Das Reel ist davon nie betroffen."""
    pfad = os.path.join(ROOT, "done", rid + ".json")
    item = load_json(pfad, None)
    info = (item or {}).get("gepostet") or {}
    if not info.get("media_id") or info.get("erster_kommentar_id") or info.get("erster_kommentar_fehler"):
        print("Kein erster Kommentar nötig.")
        return 0
    if RULES.get("erster_kommentar") is not True or not erster_text(item):
        print("Erster Kommentar ist aus oder ohne Text.")
        return 0
    pause = str(RULES.get("erster_kommentar_pause_bis") or "")
    if datetime.now(timezone.utc).date().isoformat() < pause:
        note(f"⏸️ Erster Kommentar pausiert bis {pause}. Von Hand möglich: „{erster_text(item)}“")
        return 0
    time.sleep(max(0, float(RULES["erster_kommentar_warten_sekunden"])))
    try:
        info["erster_kommentar_id"] = erster_kommentar(item, info["media_id"])
        note("💬 Erster Kommentar steht unter dem Reel")
    except (graph.GraphError, OSError) as e:
        info["erster_kommentar_fehler"] = str(e)[:400]
        grund = "Instagram hält ihn vermutlich für Spam. " if getattr(e, "subcode", None) in SPAM_CODES else ""
        note(f"⚠️ {rid}: Erster Kommentar nicht gepostet (Reel ist online). {grund}{e} "
             f"Von Hand möglich: „{erster_text(item)}“")
    save_json(pfad, item)
    return 0


def seiten(path, **params):
    """Alle Einträge einer Liste, höchstens 10 Seiten."""
    for _ in range(10):
        r = graph.get(path, **params)
        yield from r.get("data", [])
        after = r.get("paging", {}).get("cursors", {}).get("after")
        if not after or not r.get("paging", {}).get("next"):
            return
        params["after"] = after


def offene(now=None):
    """Fremde Kommentare unter eigenen Beiträgen der letzten Tage, bei denen das Konto noch nicht das letzte
    Wort hatte. Antwortet jemand auf unsere Antwort, zählt die neueste fremde Nachricht als offen.
    "_faden" und "_name" (oberster Kommentar, Nutzername) sind nur intern und dürfen nie ins Log."""
    now = now or datetime.now(timezone.utc)
    felder = "id,text,timestamp,username,hidden,replies.limit(50){id,text,timestamp,username,hidden}"
    # Alles in einer Abfrage, weil sich alle Workflows das Aufruflimit teilen (höchstens 4 Reels pro Tag)
    r = graph.get(graph.user_id(), fields=(
        f"username,media.limit(30){{id,caption,timestamp,comments_count,permalink,comments.limit(50){{{felder}}}}}"))
    ich = r["username"].lower()
    out = []
    for m in r.get("media", {}).get("data", []):
        alt = now - datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00"))
        if alt > timedelta(days=RULES["tage"]) or not m.get("comments_count"):
            continue
        teil = m.get("comments")
        if teil is None or teil.get("paging", {}).get("next"):  # nicht mitgeliefert oder mehr als 50
            kommentare = seiten(f"{m['id']}/comments", fields=felder, limit=50)
        else:
            kommentare = teil.get("data", [])
        kommentare = list(kommentare)
        gelesen = sum(1 + len(c.get("replies", {}).get("data", [])) for c in kommentare)
        print(f"Gelesen: {gelesen} von {m['comments_count']} Kommentaren unter {m.get('permalink')}")
        for c in kommentare:
            if c.get("hidden"):
                continue
            verlauf = sorted((x for x in c.get("replies", {}).get("data", []) if not x.get("hidden")),
                             key=lambda x: x.get("timestamp") or "")
            letzter = verlauf[-1] if verlauf else c
            if (letzter.get("username") or "").lower() == ich:
                continue
            eintrag = {"comment_id": letzter["id"], "text": ohne_namen(letzter.get("text")),
                       "zeit": letzter.get("timestamp"), "reel": m.get("permalink"),
                       "caption": (m.get("caption") or "").split("\n")[0][:200],
                       "_faden": c["id"], "_name": letzter.get("username") if verlauf else None}
            if verlauf:
                eintrag["verlauf"] = [("wir: " if (x.get("username") or "").lower() == ich else "fremd: ")
                                      + ohne_namen(x.get("text")) for x in [c] + verlauf[:-1]][-6:]
            out.append(eintrag)
    return out


def bereit():
    if not graph.ready():
        note("❌ IG_USER_ID oder IG_ACCESS_TOKEN fehlt")
        return False
    r = graph.rechte()
    if r is not None and RECHT not in r:
        note(f"❌ Dem Token fehlt die Berechtigung {RECHT}. Kommentare lassen sich damit weder lesen noch beantworten.")
        return False
    return True


def cmd_abruf():
    if not bereit():
        return 1
    offen = offene()
    for k in offen:
        print("KOMMENTAR " + json.dumps({f: v for f, v in k.items() if f[0] != "_"}, ensure_ascii=False))
    note(f"Offene Kommentare: {len(offen)}")
    return 0


def cmd_antworten(freigeben):
    dateien = sorted(glob.glob(os.path.join(ROOT, "antworten", "*.json")))
    if not dateien:
        print("Keine Antworten in der Warteschlange.")
        return 0
    if not freigeben and RULES["automatisch"] is not True:
        note("Antworten warten auf Freigabe (config.json kommentare.automatisch ist aus).")
        return 0
    if not bereit():
        return 1
    erlaubt = {k["comment_id"]: k for k in offene()}
    protokoll = load_json(PROTOKOLL, [])
    fertig = {p["comment_id"] for p in protokoll if p["status"] in ("beantwortet", "unklar")}
    gepostet, fehler = 0, 0
    for datei in dateien:
        rest = []
        for a in load_json(datei, []):
            cid, text = str(a.get("comment_id", "")), (a.get("text") or "").strip()
            if a.get("heikel") and not freigeben:
                rest.append(a)
                continue
            if cid in fertig:
                continue
            grund = text_fehler(text) or (None if cid in erlaubt else
                                          "kein offener Kommentar unter einem eigenen Beitrag")
            if grund:
                status = "abgelehnt"
                note(f"⚠️ Antwort auf {cid} nicht gepostet: {grund}")
            elif gepostet >= RULES["max_pro_lauf"]:
                rest.append(a)
                continue
            else:
                if gepostet:
                    time.sleep(20)
                try:
                    ziel = erlaubt[cid]  # Antworten hängen immer am obersten Kommentar, deshalb die Person nennen
                    anrede = f"@{ziel['_name']} " if ziel["_name"] else ""
                    graph.post(f"{ziel['_faden']}/replies", message=anrede + text)
                    status, gepostet = "beantwortet", gepostet + 1
                    fertig.add(cid)
                except graph.GraphError as e:
                    status, grund, fehler = "fehler", str(e), fehler + 1
                    note(f"❌ Antwort auf {cid}: {e}")
                except OSError as e:  # Zeitüberschreitung: könnte angekommen sein, deshalb nicht wiederholen
                    status, grund, fehler = "unklar", str(e), fehler + 1
                    fertig.add(cid)
                    note(f"❌ Antwort auf {cid} unklar: {e}")
            protokoll.append({"comment_id": cid, "status": status, "grund": grund,
                              "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")})
            save_json(PROTOKOLL, protokoll[-500:])
        if rest:
            save_json(datei, rest)
        else:
            os.remove(datei)
    note(f"Antworten gepostet: {gepostet}, Fehler: {fehler}")
    return 1 if fehler else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("abruf")
    p = sub.add_parser("antworten")
    p.add_argument("--freigeben", action="store_true")
    e = sub.add_parser("erster")
    e.add_argument("--id", required=True)
    args = ap.parse_args()
    if args.cmd == "erster":
        sys.exit(cmd_erster(args.id))
    sys.exit(cmd_abruf() if args.cmd == "abruf" else cmd_antworten(args.freigeben))
