#!/usr/bin/env python3
"""Posten mit Kontrolle (Workflow "Posten").

Gepostet wird nur ein Entwurf, der die technische Kontrolle bestanden hat, und zwar genau das
Video, das dabei geprueft wurde (Artefakt des Produktionslaufs).

  waehlen [--freigeben] [--id ID]   Entwurf aussuchen; schreibt id, run_id, artifact nach $GITHUB_OUTPUT
  posten --id ID --video PFAD       Video posten, Entwurf nach done/

Automatisch (ohne --freigeben) nur mit AUTO_POST=true und wenn zusaetzlich Sichtkontrolle und
Faktencheck ok sind, das Tageslimit, der Mindestabstand und die Ruhezeit passen und der Entwurf
nicht veraltet ist. Mit --freigeben (Knopf in GitHub) entscheidet der Nutzer selbst.
"""
import argparse
import glob
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from historie import load_json, note, remember, save_json  # noqa: E402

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
    if item.get("heikel"):
        gr.append("heikles Thema: nur per Freigabe")
    rendered = _ts((item.get("render") or {}).get("ts", ""))
    limit = RULES["max_alter_stunden"].get(item.get("urgency", "WOCHE"), 48)
    if rendered and now - rendered > timedelta(hours=limit):
        gr.append(f"veraltet (älter als {limit} Stunden)")
    if not (item.get("render") or {}).get("run_id"):
        gr.append("kein Video aus einem Produktionslauf")
    return gr


def why_not_now(now):
    """Zeitregeln: Ruhezeit, Tageslimit, Mindestabstand (Berliner Zeit)."""
    local = now.astimezone(BERLIN)
    von, bis = RULES["ruhe_von"], RULES["ruhe_bis"]
    if (local.hour >= von or local.hour < bis) if von > bis else (von <= local.hour < bis):
        return f"Ruhezeit ({von} bis {bis} Uhr)"
    posted = [_ts(h["ts"]) for h in load_json(os.path.join(ROOT, "state", "history.json"), [])
              if h.get("status") == "gepostet" and _ts(h.get("ts", ""))]
    today = [t for t in posted if t.astimezone(BERLIN).date() == local.date()]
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
    if freigeben:
        ok = [i for i in items if (i.get("technik") or {}).get("ok") and (i.get("render") or {}).get("run_id")]
        if not ok:
            return None, ["Kein Entwurf mit bestandener technischer Kontrolle und Video"]
        return ok[0], []
    if not auto_an():
        return None, ["Automatisches Posten ist aus: Posten nur per Freigabe"]
    block = why_not_now(now)
    if block:
        return None, [block]
    reasons = []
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

    import post_instagram
    try:
        mid = post_instagram.post_reel(a.video, item["caption"], thumb_ms=item.get("cover_ms"),
                                       cover_url=titelbild_url(item))
    except Exception as e:  # noqa: BLE001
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
    try:  # erst nach dem Speichern: Ein Fehler hier darf den Post nie als gescheitert erscheinen lassen
        import kommentare
        kid = kommentare.erster_kommentar(item, mid)
        if kid:
            item["gepostet"]["erster_kommentar_id"] = kid
            save_json(os.path.join(ROOT, "done", a.id + ".json"), item)
            note("💬 Erster Kommentar steht unter dem Reel")
    except Exception as e:  # noqa: BLE001
        note(f"⚠️ {a.id}: Erster Kommentar nicht gepostet (Reel ist online): {e}")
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
