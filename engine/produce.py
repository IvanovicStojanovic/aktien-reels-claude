#!/usr/bin/env python3
"""Fertigung: queue/*.json -> Pruefung -> Stimme -> Video -> Entwurf oder Posten.

  python3 engine/produce.py             neue Auftraege als Entwurf (Video im GitHub-Artefakt)
  python3 engine/produce.py --post      neue Auftraege direkt posten (AUTO_POST=true)
  python3 engine/produce.py --approve   aeltesten Entwurf posten (Freigabe)
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import traceback
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import check  # noqa: E402
import tts  # noqa: E402

HISTORY = os.path.join(ROOT, "state", "history.json")


def note(line):
    print(line)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n\n")


def move(path, folder):
    dest_dir = os.path.join(ROOT, folder)
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(path))
    shutil.move(path, dest)
    return dest


def remember(item, status, media_id=None):
    hist = json.load(open(HISTORY, encoding="utf-8")) if os.path.exists(HISTORY) else []
    hist = [h for h in hist if h.get("id") != item["id"]]
    now = datetime.now(timezone.utc)
    hist.append({"company": item.get("company", "?"), "date": now.strftime("%Y-%m-%d"),
                 "ts": now.isoformat(timespec="seconds"), "id": item.get("id", "?"),
                 "status": status, "media_id": media_id})
    json.dump(hist[-500:], open(HISTORY, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def publish_preview(item_id, out):
    """Kleine Vorschau und Bildbogen ins Repo (drafts/), damit man sie am Handy ansehen kann."""
    dest = os.path.join(ROOT, "drafts")
    os.makedirs(dest, exist_ok=True)
    for src, name in (("reel_vorschau.mp4", f"{item_id}_vorschau.mp4"), ("reel_bogen.jpg", f"{item_id}_bogen.jpg")):
        if os.path.exists(os.path.join(out, src)):
            shutil.copy(os.path.join(out, src), os.path.join(dest, name))
    # nur die neuesten 8 Vorschauen behalten, damit das Repo klein bleibt
    old = sorted(glob.glob(os.path.join(dest, "*_vorschau.mp4")), key=os.path.getmtime)[:-8]
    for f in old:
        os.remove(f)
        jpg = f.replace("_vorschau.mp4", "_bogen.jpg")
        if os.path.exists(jpg):
            os.remove(jpg)


def build(item, engine):
    out = os.path.join(ROOT, "out", item["id"])
    os.makedirs(out, exist_ok=True)
    spec_path = os.path.join(out, "spec.json")
    json.dump(item["spec"], open(spec_path, "w", encoding="utf-8"), ensure_ascii=False)
    voice, durs = tts.synth(item["spec"], out, engine)
    mp4 = os.path.join(out, "reel.mp4")
    subprocess.check_call([sys.executable, os.path.join(HERE, "render.py"), spec_path, mp4,
                           "--audio", voice, "--durations", durs, "--workdir", os.path.join(out, "_work")])
    open(os.path.join(out, "caption.txt"), "w", encoding="utf-8").write(item["caption"])
    publish_preview(item["id"], out)
    return mp4


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--post", action="store_true")
    ap.add_argument("--approve", action="store_true")
    a = ap.parse_args()

    files = sorted(glob.glob(os.path.join(ROOT, "drafts" if a.approve else "queue", "*.json")))
    if a.approve:
        files = files[:1]
    if not files:
        note("Keine Aufträge." if not a.approve else "Kein Entwurf zum Freigeben.")
        return 0

    engine = tts.make_engine(os.environ.get("TTS_ENGINE", "piper"),
                             voice=os.environ.get("PIPER_VOICE", "de_DE-thorsten-high"),
                             voices_dir=os.path.join(ROOT, "voices"),
                             ref=os.environ.get("VOICE_REF"))
    failed = 0
    for f in files:
        item = json.load(open(f, encoding="utf-8"))
        rep = check.run(item)
        if not rep["ok"]:
            failed += 1
            dest = move(f, "failed")
            json.dump(rep, open(dest.replace(".json", ".bericht.txt"), "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            remember(item, "fehlgeschlagen")
            note(f"❌ {item.get('id', f)}: Prüfung nicht bestanden: " + "; ".join(rep["errors"][:4]))
            continue
        try:
            mp4 = build(item, engine)
        except Exception:
            failed += 1
            traceback.print_exc()
            move(f, "failed")
            remember(item, "fehlgeschlagen")
            note(f"❌ {item['id']}: Video konnte nicht erstellt werden (siehe Log)")
            continue

        if a.post or a.approve:
            try:
                import post_instagram
                mid = post_instagram.post_reel(mp4, item["caption"])
            except Exception as e:
                failed += 1
                if not a.approve:
                    move(f, "drafts")
                remember(item, "entwurf")
                note(f"⚠️ {item['id']}: Video fertig, Posten fehlgeschlagen: {e}")
                continue
            move(f, "done")
            remember(item, "gepostet", mid)
            note(f"✅ {item['id']} gepostet (Instagram-ID {mid})")
        else:
            move(f, "drafts")
            remember(item, "entwurf")
            note(f"📝 {item['id']}: Entwurf fertig. Video im Artefakt dieses Laufs. "
                 f"Freigeben: Actions > Produzieren > Run workflow > Haken bei Freigeben")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
