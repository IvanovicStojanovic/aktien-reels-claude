#!/usr/bin/env python3
"""Teaser-Story über die offizielle Instagram-Schnittstelle posten.

  python3 engine/story.py vorab --id ID        Workflow "Posten": Story vor dem Reel, danach kurz warten (STORY_URL)
  python3 engine/story.py einzeln auftrag.json Workflow "Story": einzelne Story von Hand (VIDEO_URL)

Auftrag für "einzeln": {"id": "<ID des Reels>", "video": "storys/x.mp4", "modus": "test" | "posten"}
"test" legt nur einen Container an und veröffentlicht nichts. Zu jedem Reel gibt es höchstens eine Story
(state/storys.json). Sticker (Link, Umfrage) kann die Schnittstelle nicht.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import graph  # noqa: E402
from historie import load_json, note, save_json  # noqa: E402

LISTE = os.path.join(ROOT, "state", "storys.json")


def reel_bereit(rid):
    """Eine Story kündigt nur an, was wirklich kommt: Reel online oder Entwurf mit bestandenen Prüfungen (main)."""
    for ordner in ("done", "drafts"):
        r = subprocess.run(["git", "show", f"origin/main:{ordner}/{rid}.json"], cwd=ROOT, capture_output=True, text=True)
        if r.returncode:
            continue
        i = json.loads(r.stdout)
        return bool(i.get("gepostet")) if ordner == "done" else \
            all((i.get(k) or {}).get("ok") for k in ("technik", "faktencheck"))
    return False


def container(url):
    p = {"media_type": "STORIES", "video_url": url, "is_ai_generated": "true"}
    try:
        return graph.post(f"{graph.user_id()}/media", **p)["id"]
    except graph.GraphError as e:
        if "is_ai_generated" not in str(e):
            raise
        p.pop("is_ai_generated")  # der Hinweis "Mit KI erstellt" steht im Bild
        return graph.post(f"{graph.user_id()}/media", **p)["id"]


def hochladen(url):
    cid = container(url)
    for _ in range(12):  # wenige Abfragen, damit Meta uns nicht für auffällig hält
        time.sleep(30)
        st = graph.get(cid, fields="status_code,status")
        if st.get("status_code") == "FINISHED":
            return cid
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Verarbeitung fehlgeschlagen: {st}")
    raise RuntimeError("Verarbeitung dauert zu lange")


def posten(rid, url):
    liste = load_json(LISTE, [])
    if any(s["id"] == rid for s in liste):
        note(f"Zu {rid} gibt es schon eine Story")
        return False
    cid = hochladen(url)
    # Vor dem Veröffentlichen eintragen: Lieber eine Story zu wenig als dieselbe zweimal
    eintrag = {"id": rid, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    save_json(LISTE, liste + [eintrag])
    eintrag["media_id"] = graph.post(f"{graph.user_id()}/media_publish", creation_id=cid)["id"]
    save_json(LISTE, liste + [eintrag])
    note(f"📣 {rid}: Teaser-Story online seit {eintrag['ts']}")
    return True


def vorab(rid):
    cfg = load_json(os.path.join(ROOT, "config.json"), {}).get("storys") or {}
    if not cfg.get("aktiv"):
        return
    if os.environ.get("POST_DRY_RUN") == "true":
        note(f"🧪 Trockenlauf: Teaser-Story zu {rid} würde jetzt gepostet")
        return
    if posten(rid, os.environ["STORY_URL"]):
        time.sleep(60 * min(10, max(0, cfg.get("vorlauf_minuten", 5))))


def einzeln(pfad):
    a = json.load(open(pfad, encoding="utf-8"))
    if a.get("modus") != "posten":
        hochladen(os.environ["VIDEO_URL"])
        print("Test bestanden: Instagram nimmt das Video als Story an. Nichts veröffentlicht.")
    elif not reel_bereit(a["id"]):
        sys.exit(f"Reel {a['id']} ist nicht fertig geprüft, keine Story gepostet")
    else:
        posten(a["id"], os.environ["VIDEO_URL"])


if __name__ == "__main__":
    if sys.argv[1] == "vorab":
        vorab(sys.argv[sys.argv.index("--id") + 1])
    else:
        einzeln(sys.argv[2])
