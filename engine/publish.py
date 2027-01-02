#!/usr/bin/env python3
"""Posten mit Kontrolle (Workflow "Posten").

Gepostet wird nur ein Entwurf, der die technische Kontrolle bestanden hat, und zwar genau das
Video, das dabei geprueft wurde (Artefakt des Produktionslaufs).

  waehlen [--freigeben] [--id ID]   Entwurf aussuchen; schreibt id, run_id, artifact nach $GITHUB_OUTPUT
  posten --id ID --video PFAD       Video posten, Entwurf nach done/

Automatisch (ohne --freigeben) nur mit AUTO_POST=true und wenn zusaetzlich Sichtkontrolle und
Faktencheck ok sind, das Tageslimit, der Mindestabstand und die Ruhezeit passen und der Entwurf
nicht veraltet ist. Eilmeldungen (urgency EIL) dürfen immer raus: Für sie gelten Tageslimit,
Mindestabstand und Ruhezeit nicht (Ivan, 02.01.2027), die Kontrollen schon. Mit --freigeben (Knopf in GitHub) entscheidet der Nutzer selbst.
"""
import argparse
import glob
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from historie import HISTORY, load_json, note, remember, save_json  # noqa: E402

# Reels, deren Veröffentlichung begonnen hat. Steht vor dem Posten auf main, damit kein Lauf dasselbe Reel zweimal postet.
SPERRE = os.path.join(ROOT, "state", "sperre.json")
BERLIN = ZoneInfo("Europe/Berlin")
CONFIG = load_json(os.path.join(ROOT, "config.json"), {})
RULES = {"max_pro_tag": 1, "min_abstand_stunden": 4, "ruhe_von": 22, "ruhe_bis": 7,
         "max_alter_stunden": {"EIL": 12, "HEUTE": 36, "WOCHE": 120}}
RULES.update({k: v for k, v in CONFIG.get("posten", {}).items() if not k.startswith("_")})


def _ts(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def drafts():
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "drafts", "*.json"))):
        try:
            item = json.load(open(f, encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        item["_file"] = f
        out.append(item)
    return out


def gesperrt(rid):
    return rid in load_json(SPERRE, {}) or os.path.exists(os.path.join(ROOT, "done", rid + ".json"))


def speichern(text):
    subprocess.run(["bash", os.path.join(HERE, "commit_state.sh"), text], cwd=ROOT, check=True)


def sperren(rid):
    """Trägt das Reel auf main als begonnen ein. Fehler = nicht posten: lieber ein Reel zu wenig als doppelt."""
    subprocess.run(["git", "pull", "-q", "--rebase", "--autostash"], cwd=ROOT, check=True)
    if gesperrt(rid):
        raise RuntimeError("wurde schon gepostet oder das Posten hat schon begonnen")
    save_json(SPERRE, {**load_json(SPERRE, {}), rid: datetime.now(timezone.utc).isoformat(timespec="seconds")})
    speichern(f"Posten beginnt: {rid}")


def entsperren(rid):
    save_json(SPERRE, {k: v for k, v in load_json(SPERRE, {}).items() if k != rid})


def faktencheck_ok(item):
    mode = CONFIG.get("faktencheck", "alle")
    needed = mode == "alle" or (mode == "eil" and item.get("urgency") == "EIL")
    return (not needed) or bool((item.get("faktencheck") or {}).get("ok"))


def why_not_auto(item, now):
    """Leere Liste = darf automatisch gepostet werden."""
    gr = []
    if not (item.get("technik") or {}).get("ok"):
        gr.append("technische Kontrolle fehlt oder nicht bestanden")
    if not (item.get("sichtkontrolle") or {}).get("ok"):
        gr.append("Sichtkontrolle fehlt oder nicht bestanden")
    if not faktencheck_ok(item):
        gr.append("Faktencheck fehlt oder nicht bestanden")
    if item.get("heikel") and RULES.get("heikel_automatisch") is not True:
        gr.append("heikles Thema: nur per Freigabe")
    rendered = _ts((item.get("render") or {}).get("ts", ""))
    limit = RULES["max_alter_stunden"].get(item.get("urgency", "WOCHE"), 48)
    if rendered and now - rendered > timedelta(hours=limit):
        gr.append(f"veraltet (älter als {limit} Stunden)")
    if not (item.get("render") or {}).get("run_id"):
        gr.append("kein Video aus einem Produktionslauf")
    return gr


def why_not_now(now):
    """Zeitregeln für alles außer Eilmeldungen: Ruhezeit, Tageslimit, Mindestabstand (Berliner Zeit).

    Gepostete Eilmeldungen zählen nicht zum Tageslimit, der Mindestabstand gilt aber auch nach ihnen."""
    local = now.astimezone(BERLIN)
    von, bis = RULES["ruhe_von"], RULES["ruhe_bis"]
    if (local.hour >= von or local.hour < bis) if von > bis else (von <= local.hour < bis):
        return f"Ruhezeit ({von} bis {bis} Uhr)"
    posted = [_ts(h["ts"]) for h in load_json(HISTORY, [])
              if h.get("status") == "gepostet" and _ts(h.get("ts", ""))]
    today = [h for h in load_json(HISTORY, []) if h.get("status") == "gepostet" and h.get("urgency") != "EIL"
             and _ts(h.get("ts", "")) and _ts(h["ts"]).astimezone(BERLIN).date() == local.date()]
    if len(today) >= RULES["max_pro_tag"]:
        return f"Tageslimit erreicht ({RULES['max_pro_tag']} pro Tag)"
    if posted and now - max(posted) < timedelta(hours=RULES["min_abstand_stunden"]):
        return f"letzter Post vor weniger als {RULES['min_abstand_stunden']} Stunden"
    return None


def auto_an():
    """An, wenn config.json posten.automatisch true ist oder die GitHub-Variable AUTO_POST=true."""
    return CONFIG.get("posten", {}).get("automatisch") is True or os.environ.get("AUTO_POST", "false") == "true"


def choose(freigeben=False, want_id=None, now=None):
    now = now or datetime.now(timezone.utc)
    items = drafts()
    if want_id:
        items = [i for i in items if i.get("id") == want_id]
        if not items:
            return None, [f"Kein Entwurf mit der ID {want_id}"]
    schon = [i["id"] for i in items if gesperrt(i["id"])]
    if schon:
        note("🔒 Übersprungen, schon gepostet oder begonnen (state/sperre.json): " + ", ".join(schon))
        items = [i for i in items if i["id"] not in schon]
    if freigeben:
        ok = [i for i in items if (i.get("technik") or {}).get("ok") and (i.get("render") or {}).get("run_id")]
        if not ok:
            return None, ["Kein Entwurf mit bestandener technischer Kontrolle und Video"]
        return ok[0], []
    if not auto_an():
        return None, ["Automatisches Posten ist aus: Posten nur per Freigabe"]
    block = why_not_now(now)
    reasons = []
    if block:
        items = [i for i in items if i.get("urgency") == "EIL"]
        if not items:
            return None, [block]
        reasons.append(f"Nur Eilmeldungen: {block}")
    prio = {"EIL": 0, "HEUTE": 1, "WOCHE": 2}
    for item in sorted(items, key=lambda i: (prio.get(i.get("urgency"), 3), (i.get("render") or {}).get("ts", ""))):
        gr = why_not_auto(item, now)
        if not gr:
            return item, []
        reasons.append(f"{item.get('id')}: " + ", ".join(gr))
    return None, reasons or ["Keine Entwürfe"]


def cmd_waehlen(a):
    item, reasons = choose(a.freigeben, a.id)
    out = {"id": "", "run_id": "", "artifact": ""}
    if item:
        out = {"id": item["id"], "run_id": item["render"]["run_id"], "artifact": item["render"]["artifact"]}
        note(f"➡️ Ausgewählt: {item['id']} ({item.get('urgency')}, {item.get('company')})")
    else:
        note("Nichts zu posten: " + " | ".join(reasons))
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            for k, v in out.items():
                f.write(f"{k}={v}\n")
    print(json.dumps(out))
    return 0


def titelbild_url(item):
    """Öffentliche Adresse des eigenen Titelbilds im Repo, sonst None (dann gilt das Standbild aus dem Video)."""
    datei, repo = item.get("titelbild_datei"), os.environ.get("GITHUB_REPOSITORY")
    if not datei or not repo or not os.path.exists(os.path.join(ROOT, datei)):
        return None
    tag = item.get("titelbild_tag")
    if tag:  # Steht ein Datum im Bild und wird später gepostet, die Fassung ohne Datum nehmen.
        if tag != datetime.now(BERLIN).date().isoformat():
            datei = datei.replace("_titelbild.jpg", "_titelbild_ohne.jpg")
            if not os.path.exists(os.path.join(ROOT, datei)):
                return None
    return f"https://raw.githubusercontent.com/{repo}/main/{datei}"


def cmd_posten(a):
    path = os.path.join(ROOT, "drafts", a.id + ".json")
    item = load_json(path, None)
    if item is None:
        note(f"❌ Entwurf {a.id} nicht gefunden")
        return 1
    if not os.path.exists(a.video or ""):
        note(f"❌ {a.id}: Geprüftes Video nicht gefunden (Artefakt abgelaufen?). Auftrag neu produzieren lassen.")
        return 1
    if not (item.get("technik") or {}).get("ok"):
        note(f"❌ {a.id}: technische Kontrolle nicht bestanden, wird nicht gepostet")
        return 1

    if os.environ.get("POST_DRY_RUN") == "true":
        note(f"🧪 Trockenlauf: {a.id} würde jetzt gepostet ({os.path.getsize(a.video)} Bytes). Nichts verändert.")
        return 0

    try:
        sperren(a.id)
    except (RuntimeError, OSError, subprocess.CalledProcessError) as e:
        note(f"🔒 {a.id}: nicht gepostet, Schutz vor doppeltem Upload: {e}")
        return 1

    import post_instagram
    try:
        mid = post_instagram.post_reel(a.video, item["caption"], thumb_ms=item.get("cover_ms"),
                                       cover_url=titelbild_url(item))
    except post_instagram.NochNichtGepostet as e:
        entsperren(a.id)  # sicher nicht online, ein neuer Versuch ist erlaubt
        item["post_fehler"] = item.get("post_fehler", []) + [f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M} {e}"]
        if len(item["post_fehler"]) >= 3:
            save_json(os.path.join(ROOT, "failed", a.id + ".json"), item)
            os.remove(path)
            remember(item, "fehlgeschlagen")
            note(f"❌ {a.id}: Posten 3-mal fehlgeschlagen, nach failed/ verschoben: {e}")
        else:
            save_json(path, item)
            note(f"⚠️ {a.id}: Posten fehlgeschlagen, Entwurf bleibt: {e}")
        return 1
    except Exception as e:  # noqa: BLE001
        # Fehler beim Veröffentlichen selbst: Das Reel kann trotzdem online sein, deshalb nie automatisch wiederholen
        item["post_unklar"] = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M} {e}"
        save_json(os.path.join(ROOT, "failed", a.id + ".json"), item)
        os.remove(path)
        remember(item, "gepostet")  # vorsichtshalber: zählt für Tageslimit und Themenpause
        note(f"❌ {a.id}: Unklar, ob das Reel online ist. Bitte auf Instagram nachsehen, es wird nicht erneut gepostet: {e}")
        return 1

    info = {"media_id": mid, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    try:
        import graph
        info.update({k: v for k, v in graph.get(mid, fields="permalink,timestamp").items() if k != "id"})
    except Exception as e:  # noqa: BLE001
        print("Permalink nicht abrufbar:", e)
    item["gepostet"] = info
    item.pop("post_fehler", None)
    save_json(os.path.join(ROOT, "done", a.id + ".json"), item)
    os.remove(path)
    remember(item, "gepostet", mid)
    note(f"✅ {a.id} gepostet: {info.get('permalink', mid)}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("waehlen")
    w.add_argument("--freigeben", action="store_true")
    w.add_argument("--id")
    p = sub.add_parser("posten")
    p.add_argument("--id", required=True)
    p.add_argument("--video")
    a = ap.parse_args()
    sys.exit(cmd_waehlen(a) if a.cmd == "waehlen" else cmd_posten(a))
