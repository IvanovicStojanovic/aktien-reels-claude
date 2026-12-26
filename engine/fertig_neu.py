"""Einmalig: fertiges Video proben/neu/reel.mp4 durch dieselben Kontrollen wie "Produzieren" schicken (wird wieder entfernt)."""
import json, os, shutil, subprocess, sys
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check, media, produce, selfcheck
item = json.load(open("proben/neu/auftrag.json", encoding="utf-8"))
rep = check.run(item)
assert rep["ok"], rep
out = os.path.join(produce.ROOT, "out", item["id"]); os.makedirs(out, exist_ok=True)
mp4 = os.path.join(out, "reel.mp4"); shutil.copy("proben/neu/reel.mp4", mp4)
json.dump([{"text": b["say"], "start": b["start"], "dauer": b["dauer"]} for b in json.load(open("proben/neu/words.json"))], open(os.path.join(out, "reel_zeitplan.json"), "w"), ensure_ascii=False)
import copy
spec, report = media.resolve(copy.deepcopy(item["spec"]), os.path.join(out, "media")); print(report)
json.dump(item, open(os.path.join(out, "auftrag.json"), "w", encoding="utf-8"), ensure_ascii=False)
item["cover_ms"] = 3300
def ff(*a): subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", *a])
ff("-ss", "3.3", "-i", mp4, "-frames:v", "1", "-vf", "scale=540:960", out + "/reel_cover.jpg")
ff("-i", mp4, "-vf", "scale=540:-2", "-crf", "30", "-c:a", "aac", "-b:a", "96k", out + "/reel_vorschau.mp4")
ff("-i", mp4, "-vf", "fps=0.45,scale=360:-1,tile=6x2", "-frames:v", "1", out + "/reel_bogen.jpg")
open(out + "/caption.txt", "w", encoding="utf-8").write(item["caption"])
produce.titelbild_bauen(item, spec, out)
produce.teaser_story(item, spec, out)
tech = selfcheck.check_video(mp4, 30); print(tech)
assert tech["ok"]
item["technik"] = tech
item["render"] = {"run_id": os.environ["GITHUB_RUN_ID"], "artifact": f"reels-neu-{os.environ['GITHUB_RUN_NUMBER']}", "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
os.makedirs("proben/neu/drafts", exist_ok=True)
for a, b in (("reel_vorschau.mp4", "_vorschau.mp4"), ("reel_bogen.jpg", "_bogen.jpg"), ("reel_cover.jpg", "_cover.jpg"), ("story_bild.jpg", "_story.jpg"), ("reel_titelbild.jpg", "_titelbild.jpg"), ("reel_titelbild_ohne.jpg", "_titelbild_ohne.jpg")):
    if os.path.exists(f"{out}/{a}"): shutil.copy(f"{out}/{a}", f"proben/neu/drafts/{item['id']}{b}")
json.dump(item, open(f"proben/neu/drafts/{item['id']}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
