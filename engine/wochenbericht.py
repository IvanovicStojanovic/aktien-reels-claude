#!/usr/bin/env python3
"""Lern-Kreislauf, Teil 2: Wochenbericht aus den Zahlen (Code, keine Tokens).

Vergleicht jeden Post mit dem Median der letzten 4 Wochen, sucht Muster (Uhrzeit, Laenge,
Hook-Art, Dringlichkeit), zeigt die Followerentwicklung und, falls in config.json eingetragen,
was bei grossen Vergleichsseiten gerade gut laeuft. Ergebnis: state/wochenbericht.md und eine
Zeile in state/wachstum.md. Claude liest den Bericht einmal pro Woche und pflegt daraus
state/lessons.md.
"""
import os
import statistics
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import graph  # noqa: E402
from historie import load_json, note  # noqa: E402

BERLIN = ZoneInfo("Europe/Berlin")


def _ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def fmt(v, pct=False):
    if v is None:
        return "–"
    if pct:
        return f"{v * 100:.0f} %"
    if isinstance(v, float) and v < 100:
        return f"{v:.1f}".replace(".", ",")
    v = int(v)
    if v >= 10000:
        return f"{v / 1000:.1f}".replace(".", ",") + " Tsd."
    return f"{v:,}".replace(",", ".")


def med(rows, key):
    vals = [r["h24"][key] for r in rows if r.get("h24", {}).get(key) is not None]
    return statistics.median(vals) if vals else None


def zeitfenster(uhr):
    h = int(uhr[:2])
    return "Morgen (6-11)" if h < 11 else "Mittag (11-15)" if h < 15 else "Nachmittag (15-18)" if h < 18 else "Abend (18-23)"


def laenge(d):
    if not d:
        return "unbekannt"
    return "unter 20 s" if d < 20 else "20-30 s" if d <= 31 else "31-40 s" if d <= 40 else "über 40 s"


def gruppen(rows, name, keyfn):
    groups = {}
    for r in rows:
        groups.setdefault(keyfn(r), []).append(r)
    if len(groups) < 2 or all(len(g) < 2 for g in groups.values()):
        return []
    out = [f"**{name}**", ""]
    for k, g in sorted(groups.items(), key=lambda kv: -(med(kv[1], "reach") or 0)):
        out.append(f"- {k}: {len(g)} Posts, Median erreicht {fmt(med(g, 'reach'))}, "
                   f"Haltequote {fmt(med(g, 'haltequote'), True)}, Saves+Shares je 1000 {fmt(med(g, 'teilen_speichern_pro_1000'))}")
    return out + [""]


def vergleich(cfg):
    konten = [k.strip().lstrip("@") for k in cfg.get("vergleich_konten", []) if k.strip()]
    if not konten or not graph.ready():
        return []
    out = ["## Große Seiten (Vergleich)", ""]
    for name in konten[:8]:
        try:
            r = graph.get(graph.user_id(), fields=(
                f"business_discovery.username({name}){{followers_count,media_count,"
                "media.limit(12){caption,like_count,comments_count,timestamp,permalink,media_product_type}}"))
            bd = r.get("business_discovery", {})
            media = bd.get("media", {}).get("data", [])
            if not media:
                out.append(f"- {name}: keine Beiträge abrufbar")
                continue
            likes = [m.get("like_count") or 0 for m in media]
            top = max(media, key=lambda m: (m.get("like_count") or 0) + 3 * (m.get("comments_count") or 0))
            erste = (top.get("caption") or "").strip().split("\n")[0][:90]
            reels = sum(1 for m in media if m.get("media_product_type") == "REELS")
            out.append(f"- **{name}**: {fmt(bd.get('followers_count'))} Follower, Ø {fmt(statistics.mean(likes))} Likes "
                       f"in den letzten {len(media)} Beiträgen ({reels} Reels). Stärkster: „{erste}“ "
                       f"({fmt(top.get('like_count'))} Likes, {fmt(top.get('comments_count'))} Kommentare) {top.get('permalink', '')}")
        except graph.GraphError as e:
            out.append(f"- {name}: nicht abrufbar ({e})")
            if graph.limit_erreicht(e):
                break
    return out + [""]


def faellig(now):
    """Einmal pro Kalenderwoche (erster Lauf ab Montag)."""
    kw = now.astimezone(BERLIN).isocalendar()
    path = os.path.join(ROOT, "state", "wochenbericht.md")
    if not os.path.exists(path):
        return True
    return not open(path, encoding="utf-8").readline().startswith(f"# Wochenbericht KW {kw.week}/{kw.year}")


def main():
    now = datetime.now(timezone.utc)
    if "--wenn-faellig" in sys.argv and not faellig(now):
        print("Wochenbericht dieser Woche gibt es schon.")
        return 0
    cfg = load_json(os.path.join(ROOT, "config.json"), {})
    tr = load_json(os.path.join(ROOT, "state", "tracker.json"), {"posts": {}})
    rows = [p for p in tr["posts"].values() if p.get("h24")]
    for r in rows:
        r["h24"].setdefault("haltequote", None)
    basis = [r for r in rows if now - _ts(r["gepostet"]) <= timedelta(days=28)]
    woche = [r for r in basis if now - _ts(r["gepostet"]) <= timedelta(days=7)]
    kw = now.astimezone(BERLIN).isocalendar()

    L = [f"# Wochenbericht KW {kw.week}/{kw.year}", "",
         f"Stand: {now.astimezone(BERLIN):%d.%m.%Y %H:%M} Uhr. Zahlen jeweils 24 Stunden nach dem Posten. "
         f"Vergleichsbasis: Median der letzten 4 Wochen ({len(basis)} Posts).", ""]

    fol = load_json(os.path.join(ROOT, "state", "follower.json"), [])
    f_now = fol[-1]["follower"] if fol else None
    f_prev = next((f["follower"] for f in reversed(fol)
                   if _ts(f["datum"] + "T12:00:00+00:00") <= now - timedelta(days=7)), None)
    diff = (f_now - f_prev) if (f_now is not None and f_prev is not None) else None
    L += ["## Überblick", "",
          f"- Posts diese Woche: {len(woche)}",
          f"- Follower: {fmt(f_now)}" + (f" ({'+' if diff >= 0 else ''}{diff} zur Vorwoche)" if diff is not None else ""),
          f"- Median erreicht: {fmt(med(basis, 'reach'))}, Aufrufe: {fmt(med(basis, 'views'))}, "
          f"Haltequote: {fmt(med(basis, 'haltequote'), True)}, Saves+Shares je 1000: {fmt(med(basis, 'teilen_speichern_pro_1000'))}",
          ""]

    if len(basis) < 3:
        L += ["**Noch zu wenig Daten** für Muster (mindestens 3 Posts mit 24-Stunden-Zahlen). "
              "Bis dahin keine Regeln aus Einzelfällen ableiten.", ""]
    if woche:
        m_reach = med(basis, "reach") or 0
        L += ["## Posts dieser Woche", ""]
        for r in sorted(woche, key=lambda x: -(x["h24"].get("reach") or 0)):
            h = r["h24"]
            mark = "▲ über Median" if (h.get("reach") or 0) > m_reach else "▼ unter Median"
            L.append(f"- {mark}: **{r['firma']}** ({r['dringlichkeit']}, {r['wochentag']} {r['uhrzeit']}, {fmt(r.get('dauer'))} s) "
                     f"„{r['hook']}“: erreicht {fmt(h.get('reach'))}, Aufrufe {fmt(h.get('views'))}, "
                     f"Haltequote {fmt(h.get('haltequote'), True)}, gespeichert {fmt(h.get('saved'))}, "
                     f"geteilt {fmt(h.get('shares'))}, Kommentare {fmt(h.get('comments'))}"
                     + (f", nach 7 Tagen erreicht {fmt(r['d7'].get('reach'))}" if r.get("d7") else "")
                     + (f" {r['permalink']}" if r.get("permalink") else ""))
        L.append("")

    if len(basis) >= 4:
        L += ["## Muster (letzte 4 Wochen, nur Gruppen mit mindestens 2 Posts aussagekräftig)", ""]
        L += gruppen(basis, "Hook-Art", lambda r: "Hook als Frage" if r.get("hook_frage") else "Hook als Aussage")
        L += gruppen(basis, "Uhrzeit", lambda r: zeitfenster(r["uhrzeit"]))
        L += gruppen(basis, "Länge", lambda r: laenge(r.get("dauer")))
        L += gruppen(basis, "Dringlichkeit", lambda r: r.get("dringlichkeit") or "?")
        L += gruppen(basis, "Reihe", lambda r: r.get("reihe") or "ohne")
        L += gruppen(basis, "Kicker", lambda r: r.get("kicker") or "ohne")

    L += vergleich(cfg)
    L += ["## Für Claude", "",
          "Lies diesen Bericht zusammen mit state/lessons.md. Übernimm nur Muster, die auf mehreren Posts beruhen. "
          "Halte fest, was nächste Woche getestet wird (immer nur eine Sache gleichzeitig ändern).", ""]

    path = os.path.join(ROOT, "state", "wochenbericht.md")
    open(path, "w", encoding="utf-8").write("\n".join(L))
    wl = os.path.join(ROOT, "state", "wachstum.md")
    line = (f"- KW {kw.week}/{kw.year}: {len(woche)} Posts, Follower {fmt(f_now)}"
            + (f" ({'+' if diff >= 0 else ''}{diff})" if diff is not None else "")
            + f", Median erreicht {fmt(med(woche, 'reach'))}, Haltequote {fmt(med(woche, 'haltequote'), True)}")
    old = open(wl, encoding="utf-8").read() if os.path.exists(wl) else "# Wachstum pro Woche\n\n"
    if f"KW {kw.week}/{kw.year}:" not in old:
        open(wl, "w", encoding="utf-8").write(old + line + "\n")
    note(f"🗒️ Wochenbericht KW {kw.week} geschrieben ({len(woche)} Posts diese Woche)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
