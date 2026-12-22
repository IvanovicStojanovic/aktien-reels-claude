#!/usr/bin/env python3
"""Eine Story über die offizielle Instagram-Schnittstelle posten (Workflow "Story").

  python3 engine/story.py storys/auftrag.json

Auftrag: {"id": "<ID des Reels>", "video": "storys/<ID>.mp4", "modus": "test" | "posten"}
  test     Container anlegen und Verarbeitung abwarten, veröffentlicht NICHTS
  posten   nur wenn das Reel online ist (done/<ID>.json auf main) und es noch keine Story dazu gibt
Instagram holt das Video selbst ab (VIDEO_URL). Sticker (Link, Umfrage) kann die Schnittstelle nicht.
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


def reel_online(rid):
    """Link des geposteten Reels laut main, sonst None."""
    r = subprocess.run(["git", "show", f"origin/main:done/{rid}.json"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        return None
    g = json.loads(r.stdout).get("gepostet") or {}
    return g.get("permalink") or g.get("media_id")


def container(url):
    p = {"media_type": "STORIES", "video_url": url, "is_ai_generated": "true"}
    try:
        return graph.post(f"{graph.user_id()}/media", **p)["id"]
    except graph.GraphError as e:
        if "is_ai_generated" not in str(e):
            raise
        print("KI-Kennzeichnung für Storys nicht unterstützt, der Hinweis steht im Bild")
        p.pop("is_ai_generated")
        return graph.post(f"{graph.user_id()}/media", **p)["id"]


def warten(cid):
    for _ in range(40):
        st = graph.get(cid, fields="status_code,status")
        if st.get("status_code") == "FINISHED":
            return
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Verarbeitung fehlgeschlagen: {st}")
        time.sleep(10)
    raise RuntimeError("Verarbeitung dauert zu lange")


def main():
    a = json.load(open(sys.argv[1], encoding="utf-8"))
    rid, posten = a["id"], a.get("modus") == "posten"
    beleg = os.path.join(ROOT, "storys", rid + ".json")
    if posten:
        if os.path.exists(beleg):
            sys.exit(f"Zu {rid} gibt es schon eine Story, nichts gepostet")
        reel = reel_online(rid)
        if not reel:
            sys.exit(f"Reel {rid} ist noch nicht online, nichts gepostet")
    cid = container(os.environ["VIDEO_URL"])
    warten(cid)
    if not posten:
        print("Test bestanden: Instagram nimmt das Video als Story an. Nichts veröffentlicht.")
        return
    mid = graph.post(f"{graph.user_id()}/media_publish", creation_id=cid)["id"]
    info = {"id": rid, "media_id": mid, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "reel": reel}
    with open(beleg, "w", encoding="utf-8") as f:  # sofort sichern, damit nichts doppelt gepostet wird
        json.dump(info, f, ensure_ascii=False, indent=1)
    try:
        info.update(graph.get(mid, fields="permalink,media_product_type"))
    except graph.GraphError as e:
        print("Link nicht abrufbar:", e)
    print("Story gepostet:", json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()
