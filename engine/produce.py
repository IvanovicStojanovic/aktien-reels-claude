#!/usr/bin/env python3
"""Fertigung: queue/*.json -> Pruefung -> Stimme -> Video -> technische Kontrolle -> Entwurf.

  python3 engine/produce.py

Gepostet wird hier nie. Das erledigt engine/publish.py (Workflow "Posten") mit genau dem
Video, das hier gebaut und geprueft wurde (GitHub-Artefakt dieses Laufs).
"""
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
import neugier  # noqa: E402
import selfcheck  # noqa: E402
import tts  # noqa: E402
from historie import note, remember  # noqa: E402


def move(path, folder):
    dest_dir = os.path.join(ROOT, folder)
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(path))
    shutil.move(path, dest)
    return dest


def publish_preview(item_id, out):
    """Kleine Vorschau und Bildbogen ins Repo (drafts/), damit man sie am Handy ansehen kann."""
    dest = os.path.join(ROOT, "drafts")
    os.makedirs(dest, exist_ok=True)
    for src, name in (("reel_vorschau.mp4", f"{item_id}_vorschau.mp4"), ("reel_bogen.jpg", f"{item_id}_bogen.jpg"),
                      ("reel_cover.jpg", f"{item_id}_cover.jpg"), ("story_bild.jpg", f"{item_id}_story.jpg"),
                      ("reel_titelbild.jpg", f"{item_id}_titelbild.jpg"),
                      ("reel_titelbild_ohne.jpg", f"{item_id}_titelbild_ohne.jpg")):
        if os.path.exists(os.path.join(out, src)):
            shutil.copy(os.path.join(out, src), os.path.join(dest, name))
    # nur die neuesten 8 Vorschauen behalten, damit das Repo klein bleibt
    old = sorted(glob.glob(os.path.join(dest, "*_vorschau.mp4")), key=os.path.getmtime)[:-8]
    for f in old:
        os.remove(f)
        for jpg in (f.replace("_vorschau.mp4", "_bogen.jpg"), f.replace("_vorschau.mp4", "_cover.jpg"),
                    f.replace("_vorschau.mp4", "_story.jpg"),
                    f.replace("_vorschau.mp4", "_titelbild.jpg"), f.replace("_vorschau.mp4", "_titelbild_ohne.jpg")):
            if os.path.exists(jpg):
                os.remove(jpg)


def teaser_story(item, spec, out):
    """Teaser-Story zum Reel (engine/teaser.py). Ein Fehler hier hält das Reel nie auf, dann gibt es keine Story."""
    item.pop("story_video", None)
    if not (json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8")).get("storys") or {}).get("aktiv"):
        return
    erste = spec["scenes"][0]
    foto = next((m for m in (erste.get("bg"), erste.get("media")) if isinstance(m, dict) and m.get("resolved")
                 and m.get("kind", "photo") == "photo"), None)
    if foto:
        json.dump(foto, open(os.path.join(out, "story_foto.json"), "w", encoding="utf-8"), ensure_ascii=False)
    try:
        ziel = os.path.join(out, "story.mp4")
        subprocess.check_call([sys.executable, os.path.join(HERE, "teaser.py"), os.path.join(out, "auftrag.json"), ziel]
                              + (["--foto-json", os.path.join(out, "story_foto.json")] if foto else []), timeout=600)
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-ss", "2.5", "-i", ziel, "-frames:v", "1",
                               "-vf", "scale=540:960", os.path.join(out, "story_bild.jpg")])
        item["story_video"] = True
    except (OSError, subprocess.SubprocessError) as e:
        note(f"⚠️ {item['id']}: Teaser-Story nicht erstellt, das Reel ist davon nicht betroffen: {e}")


def build(item, engine):
    out = os.path.join(ROOT, "out", item["id"])
    os.makedirs(out, exist_ok=True)
    if item.get("bereich") == "news":
        item["spec"].setdefault("hinweis", "")
    spec = item["spec"]
    if any(isinstance(sc.get("media"), dict) or isinstance(sc.get("bg"), dict) for sc in spec["scenes"]):
        import copy
        import media
        spec, report = media.resolve(copy.deepcopy(spec), os.path.join(out, "media"))
        item["medien"] = report
        bad = [r for r in report if "fehlgeschlagen" in r]
        if bad:
            note(f"🖼️ {item['id']}: " + "; ".join(bad) + " (Szene ohne Bild gerendert)")
    spec_path = os.path.join(out, "spec.json")
    json.dump(item, open(os.path.join(out, "auftrag.json"), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump(spec, open(spec_path, "w", encoding="utf-8"), ensure_ascii=False)
    voice, durs = tts.synth(item["spec"], out, engine)
    item["stimme"] = tts.STIMME
    if tts.STIMME != type(engine).__name__:
        note(f"🎙️ {item['id']}: Ersatzstimme {tts.STIMME} statt {type(engine).__name__}")
    mp4 = os.path.join(out, "reel.mp4")
    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    stil = item.get("stil") or (cfg.get("stil_je_reihe") or {}).get(item.get("reihe")) or cfg.get("stil", "v2")
    stil, wechsel = neugier.umsetzen(item, stil)
    stil = os.environ.get("REEL_STIL") or stil
    subprocess.check_call([sys.executable, os.path.join(HERE, "render.py"), spec_path, mp4,
                           "--audio", voice, "--durations", durs, "--workdir", os.path.join(out, "_work"),
                           "--stil", stil, "--wechsel", wechsel, "--reihe", item.get("reihe") or ""])
    benutzt = open(os.path.join(out, "reel_stil.txt"), encoding="utf-8").read().strip()
    item["stil_benutzt"] = benutzt
    exp = item.get("experiment")
    if exp:
        exp.pop("umgesetzt", None)
        if benutzt != stil:  # Ersatzstil: zählt nicht als Experiment, das nächste Reel holt es nach
            exp["umgesetzt"] = False
        note(f"🧪 {item['id']}: Experiment {exp['dimension']} = {exp['variante']}"
             + ("" if benutzt == stil else f" hat nicht geklappt, gerendert in {benutzt}"))
    open(os.path.join(out, "caption.txt"), "w", encoding="utf-8").write(item["caption"])
    try:  # Cover: Ende des Hooks, Schlagzeile und Foto voll sichtbar
        tl = json.load(open(os.path.join(out, "reel_zeitplan.json"), encoding="utf-8"))
        n0 = len(item["spec"]["scenes"][0]["beats"])
        end0 = tl[n0 - 1]["start"] + tl[n0 - 1]["dauer"]
        item["cover_ms"] = int(max(800, (end0 - 0.35) * 1000))
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{item['cover_ms'] / 1000:.2f}", "-i", mp4,
                               "-frames:v", "1", "-vf", "scale=540:960", os.path.join(out, "reel_cover.jpg")])
    except Exception as e:  # noqa: BLE001
        print("Cover nicht bestimmt:", e)
    item.pop("titelbild_datei", None)
    try:
        titelbild_bauen(item, spec, out)
    except Exception as e:  # noqa: BLE001  Ein Fehler hier darf das Reel nicht aufhalten.
        note(f"🖼️ {item['id']}: Eigenes Titelbild nicht möglich ({type(e).__name__}: {e}), nehme das Standbild aus dem Video")
    teaser_story(item, spec, out)
    publish_preview(item["id"], out)
    return mp4


def titelbild_bauen(item, spec, out):
    """Eigenes Titelbild (engine/titelbild.py) nach out/, wenn eingeschaltet und im Auftrag beschrieben."""
    variante = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8")).get("titelbild", "aus")
    tb = item.get("titelbild")
    if variante in ("K", "S"):
        import titelbild
        titelbild.kanal(item, os.path.join(out, "reel_titelbild.jpg"), variante)
        item["titelbild_tag"] = ""
        item["titelbild_datei"] = f"drafts/{item['id']}_titelbild.jpg"
        return
    if variante not in ("A", "B", "C") or not tb:
        return
    import titelbild
    fotos = [m for sc in spec["scenes"] for m in [sc.get("bg"), sc.get("media")] + [c.get("photo") for c in sc.get("cards") or []]
             if isinstance(m, dict) and m.get("resolved") and m.get("file") and m.get("kind", "photo") == "photo"]
    if isinstance(tb.get("foto"), dict):
        import media
        ordner = os.path.join(out, "titelbild")
        os.makedirs(ordner, exist_ok=True)
        eigenes = media.photo(tb["foto"], ordner, 0)
        if eigenes:
            fotos.insert(0, eigenes)
        elif tb.get("umriss"):
            raise RuntimeError("Foto zum Umriss nicht gefunden")
    if not fotos:
        raise RuntimeError("kein Foto vorhanden")
    tag = titelbild.heute()
    titelbild.bauen(item, fotos[0]["file"], os.path.join(out, "reel_titelbild.jpg"), variante, tag,
                    os.path.join(out, "reel_titelbild_ohne.jpg"))
    item["titelbild_tag"] = tag.isoformat() if variante == "A" else ""
    item["titelbild_datei"] = f"drafts/{item['id']}_titelbild.jpg"
    nachweis = str(fotos[0].get("credit") or "")
    zeile = "Titelbild: " + nachweis.replace("Foto: ", "Foto von ")
    if nachweis and zeile not in item["caption"]:  # im Titelbild selbst steht kein Bildnachweis
        teile = item["caption"].rstrip().rsplit("\n\n", 1)
        item["caption"] = f"{teile[0]}\n{zeile}\n\n{teile[1]}" if len(teile) == 2 and teile[1].startswith("#") \
            else item["caption"].rstrip() + "\n" + zeile
        open(os.path.join(out, "caption.txt"), "w", encoding="utf-8").write(item["caption"])


def main():
    files = sorted(glob.glob(os.path.join(ROOT, "queue", "*.json")))
    if not files:
        note("Keine Aufträge.")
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

        tech = selfcheck.check_video(mp4, item["spec"].get("max_seconds"))
        item["technik"] = tech
        item["render"] = {"run_id": os.environ.get("GITHUB_RUN_ID"),
                          "artifact": f"reels-{os.environ.get('GITHUB_RUN_NUMBER', 'lokal')}",
                          "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        item.pop("sichtkontrolle", None)  # neues Video, neue Sichtkontrolle
        folder = "drafts" if tech["ok"] else "failed"
        dest = os.path.join(ROOT, folder, os.path.basename(f))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        json.dump(item, open(dest, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.remove(f)
        if tech["ok"]:
            remember(item, "entwurf")
            extra = (" Hinweise: " + "; ".join(tech["hinweise"])) if tech["hinweise"] else ""
            note(f"📝 {item['id']}: Entwurf fertig, technische Kontrolle bestanden "
                 f"({tech['werte'].get('dauer')} s).{extra} Als Nächstes: Sichtkontrolle durch Claude, "
                 f"dann Posten (automatisch nur mit AUTO_POST=true, sonst Actions > Posten > Freigeben).")
        else:
            failed += 1
            remember(item, "fehlgeschlagen")
            note(f"❌ {item['id']}: Technische Kontrolle nicht bestanden: " + "; ".join(tech["fehler"]))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
