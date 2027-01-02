#!/usr/bin/env python3
"""Lern-Kreislauf, Teil 1: Zahlen der eigenen Reels holen (Workflow "Lernen", kostet keine Tokens).

Fuer jeden geposteten Auftrag (done/*.json) werden die Zahlen zweimal festgehalten:
nach 24 Stunden ("h24") und nach 7 Tagen ("d7"). Dazu einmal pro Tag die Followerzahl.
Ergebnis: state/tracker.json (vollstaendig) und state/tracker.csv (zum Anschauen).

Braucht die Berechtigung instagram_manage_insights.
"""
import csv
import glob
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import graph  # noqa: E402
from historie import load_json, note, save_json  # noqa: E402

BERLIN = ZoneInfo("Europe/Berlin")
TRACKER = os.path.join(ROOT, "state", "tracker.json")
FOLLOWER = os.path.join(ROOT, "state", "follower.json")
METRICS = ["views", "reach", "likes", "comments", "saved", "shares", "total_interactions",
           "ig_reels_avg_watch_time", "ig_reels_video_view_total_time"]
STAGES = (("h24", timedelta(hours=24)), ("d7", timedelta(days=7)))
MAX_VERSUCHE = 4  # je Stufe, danach gilt das Reel als nicht abrufbar (zum Beispiel gelöscht)
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00").replace("+0000", "+00:00"))
    except ValueError:
        return None


def meta(item):
    """Was wir ueber den Post wissen, um spaeter Muster zu finden."""
    scenes = item.get("spec", {}).get("scenes", [])
    hook = next((s for s in scenes if s.get("type") == "hook"), {})
    posted = _ts(item["gepostet"].get("timestamp") or item["gepostet"]["ts"])
    local = posted.astimezone(BERLIN)
    hook_text = re.sub(r"\*", "", hook.get("text", ""))
    return {
        "id": item["id"], "media_id": item["gepostet"]["media_id"],
        "permalink": item["gepostet"].get("permalink", ""),
        "gepostet": posted.isoformat(timespec="minutes"),
        "datum": local.strftime("%Y-%m-%d"), "uhrzeit": local.strftime("%H:%M"),
        "wochentag": WOCHENTAGE[local.weekday()],
        "firma": item.get("company", ""), "dringlichkeit": item.get("urgency", ""),
        "format": "reel", "kicker": hook.get("kicker", ""), "hook": hook_text,
        "hook_frage": "?" in hook_text, "szenen": len(scenes),
        "dauer": (item.get("technik") or {}).get("werte", {}).get("dauer"),
        "experiment": item.get("experiment"), "reihe": item.get("reihe"),
    }


def abbrechen(err):
    """Token abgelaufen, Aufruflimit oder Sperre: nichts speichern und den ganzen Lauf beenden."""
    return graph.token_expired(err) or graph.limit_erreicht(err)


def fetch_metrics(media_id):
    """Zahlen eines Reels. Lässt sich das Reel selbst nicht lesen (zum Beispiel gelöscht), kommt der Fehler
    direkt zurück, ohne jede Kennzahl einzeln zu probieren."""
    f = graph.get(media_id, fields="like_count,comments_count,permalink")
    vals, fehlend = {}, []

    def take(resp):
        for m in resp.get("data", []):
            v = m.get("values", [{}])[0].get("value") if m.get("values") else m.get("total_value", {}).get("value")
            vals[m["name"]] = v

    try:
        take(graph.get(f"{media_id}/insights", metric=",".join(METRICS)))
    except graph.GraphError as e:
        if abbrechen(e):
            raise
        for m in METRICS:  # einzeln, falls eine Kennzahl nicht (mehr) unterstuetzt wird
            try:
                take(graph.get(f"{media_id}/insights", metric=m))
            except graph.GraphError as e2:
                if abbrechen(e2):
                    raise
                fehlend.append(m)
    vals.setdefault("likes", f.get("like_count"))
    vals.setdefault("comments", f.get("comments_count"))
    vals["_permalink"] = f.get("permalink")
    if fehlend:
        vals["_fehlend"] = fehlend
    return vals


def brauchbar(m):
    return bool(m) and (m.get("views") is not None or m.get("reach") is not None)


def derived(m, dauer):
    """Abgeleitete Werte: Haltequote (Anteil der Laenge, der im Schnitt geschaut wird) und Saves+Shares je 1000 Reichweite."""
    out = {}
    avg = m.get("ig_reels_avg_watch_time")
    if avg and dauer:
        out["haltequote"] = round(avg / 1000 / dauer, 3)  # Kennzahl kommt in Millisekunden
    if m.get("reach"):
        out["teilen_speichern_pro_1000"] = round(1000 * ((m.get("saved") or 0) + (m.get("shares") or 0)) / m["reach"], 1)
    return out


def write_csv(tr):
    cols = ["datum", "uhrzeit", "wochentag", "firma", "dringlichkeit", "kicker", "hook", "dauer"]
    keys = ["views", "reach", "likes", "comments", "saved", "shares", "ig_reels_avg_watch_time", "haltequote",
            "teilen_speichern_pro_1000"]
    with open(os.path.join(ROOT, "state", "tracker.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols + [f"{k}_24h" for k in keys] + [f"{k}_7t" for k in keys] + ["link"])
        for p in sorted(tr["posts"].values(), key=lambda x: x["gepostet"]):
            row = [p.get(c, "") for c in cols]
            for st in ("h24", "d7"):
                row += [(p.get(st) or {}).get(k, "") for k in keys]
            w.writerow(row + [p.get("permalink", "")])


def main():
    if not graph.ready():
        note("ℹ️ Noch keine Instagram-Anbindung (IG_USER_ID/IG_ACCESS_TOKEN fehlen). Nichts zu tun.")
        return 0
    now = datetime.now(timezone.utc)
    tr = load_json(TRACKER, {"posts": {}})
    neu = 0
    try:
        for f in sorted(glob.glob(os.path.join(ROOT, "done", "*.json"))):
            item = load_json(f, {})
            if not (item.get("gepostet") or {}).get("media_id"):
                continue
            p = tr["posts"].get(item["id"]) or meta(item)
            p.setdefault("experiment", item.get("experiment"))
            p.setdefault("reihe", item.get("reihe"))
            tr["posts"][item["id"]] = p
            age = now - _ts(p["gepostet"])
            for stage, after in STAGES:
                if p.get(stage) and not brauchbar(p[stage]):
                    del p[stage]  # leeres Ergebnis aus einem früheren Lauf: erneut abfragen
                versuche = p.get("versuche", {}).get(stage, 0)
                if p.get(stage) or age < after or versuche >= MAX_VERSUCHE:
                    continue
                m, grund = None, "keine Aufrufe und keine Reichweite geliefert"
                try:
                    m = fetch_metrics(p["media_id"])
                except graph.GraphError as e:
                    if abbrechen(e):
                        raise
                    grund = str(e)[:200]
                if not brauchbar(m):
                    p.setdefault("versuche", {})[stage] = versuche + 1
                    p["nicht_abrufbar"] = grund
                    note(f"⚠️ {p['id']}: keine Zahlen, Versuch {versuche + 1} von {MAX_VERSUCHE}: {grund}")
                    continue
                p.pop("versuche", None)
                p.pop("nicht_abrufbar", None)
                if m.get("_permalink") and not p.get("permalink"):
                    p["permalink"] = m["_permalink"]
                m = {k: v for k, v in m.items() if k != "_permalink"}
                m.update(derived(m, p.get("dauer")))
                m["abgerufen"] = now.isoformat(timespec="minutes")
                p[stage] = m
                neu += 1
                note(f"📊 {p['id']} nach {'24 Stunden' if stage == 'h24' else '7 Tagen'}: "
                     f"{m.get('views')} Aufrufe, {m.get('reach')} erreicht, {m.get('saved')} gespeichert, "
                     f"{m.get('shares')} geteilt")

        today = now.astimezone(BERLIN).strftime("%Y-%m-%d")
        fol = load_json(FOLLOWER, [])
        if not fol or fol[-1]["datum"] != today:
            acc = graph.get(graph.user_id(), fields="followers_count,media_count")
            fol.append({"datum": today, "follower": acc.get("followers_count"), "beitraege": acc.get("media_count")})
            save_json(FOLLOWER, fol[-400:])
            note(f"👥 Follower heute: {acc.get('followers_count')}")
    except graph.GraphError as e:
        if graph.token_expired(e):
            note("❌ Instagram-Token abgelaufen oder ungültig. Neuen Token erzeugen und das Secret "
                 "IG_ACCESS_TOKEN in GitHub ersetzen.")
            save_json(TRACKER, tr)
            return 1
        note(f"⚠️ Instagram-Schnittstelle: {e}")

    tr["stand"] = now.isoformat(timespec="minutes")
    save_json(TRACKER, tr)
    write_csv(tr)
    if not neu:
        print("Keine neuen Zahlen fällig.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
