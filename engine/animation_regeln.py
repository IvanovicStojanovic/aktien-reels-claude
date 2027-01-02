"""Prüfung der Felder "animation" und "einschlaege" (ohne Bildbibliotheken, damit check.py überall läuft)."""
import functools
import json
import os
import re

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")
# Figuren, die es in assets/figuren/ gibt. Drehbare fahren oder fliegen, feste stehen auf der Karte.
DREHBAR = set("schiff tanker lng kriegsschiff traeger uboot boot flugzeug transporter jet bomber hubschrauber drohne aufklaerer rakete ballistisch "
              "abfangrakete panzer haubitze lkw militaerlkw raketenwerfer bus zug soldaten menschen kiste container".split())
FEST = set("hilfe geld fass goldbarren getreide chip parlament akw raffinerie fabrik hafen staudamm strommast radar bunker zelte wahlurne hammer dokument "
           "megafon protest podium server schloss virus satellit luftabwehr vulkan gebaeude sperre taube".split())
WAREN = {"container", "geld", "fass", "goldbarren", "getreide", "chip", "hilfe", "kiste"}   # fliegen im Bogen von Land zu Land
SEE = {"schiff", "tanker", "lng", "kriegsschiff", "traeger", "uboot", "boot"}
MILITAER = {"kriegsschiff", "traeger", "uboot", "panzer", "haubitze", "raketenwerfer", "militaerlkw", "soldaten", "transporter", "jet", "bomber",
            "aufklaerer", "drohne", "hubschrauber", "waffen", "kiste"}
FAHRZEUGE = (DREHBAR - {"rakete", "ballistisch", "abfangrakete"}) | WAREN | {"waffen"}
# Zeigen ein Ereignis: nur mit Beleg ("fakt") und als Grafik gekennzeichnet
EREIGNIS = {"vormarsch", "front", "aufmarsch", "luftabwehr", "blockade", "start", "aufklaerung", "gebiet", "cyber", "stromausfall", "protest", "putsch",
            "atom", "katastrophe", "waffenruhe"}
ARTEN = EREIGNIS | {"route", "mauer", "sperre", "gipfel", "saeulen", "welle", "grenze", "wahl", "abkommen", "buendnis", "pipeline", "ausbreitung",
                    "abwurf", "kurs", "figur"}
EINSCHLAG = {"rakete", "ballistisch", "drohne", "abfang", "explosion"}
_SUEZ = [[52, 12.8], [45, 12.2], [43.3, 12.6], [38, 20], [34.2, 27], [32.6, 29.9], [32.3, 31.4], [24, 34], [15, 35.8], [11, 37.6], [-2, 36.3], [-5.6, 35.95]]
_KANAL = [[-9.6, 36.8], [-10, 43.5], [-5.5, 48.8], [1.4, 50.9], [3.8, 52]]
_MALAKKA = [[121.9, 31], [122.3, 28.5], [118.8, 22.5], [110.5, 10], [104.6, 1.3], [100, 3.6], [95, 6], [80, 5.3]]
# Fertige Seewege von Hafen zu Hafen, Richtung egal. "ueber": "asien-europa" statt eigener Wegpunkte.
SEEWEGE = {
    "asien-europa": _MALAKKA + _SUEZ + _KANAL,
    "asien-europa-kap": _MALAKKA + [[60, -12], [40, -33], [18, -36], [5, -22], [-18, 8], [-18.5, 21]] + _KANAL[1:],
    "asien-usa": [[121.9, 31], [131, 30.3], [150, 38], [180, 44], [-150, 42], [-120, 33.6]],
    "golf-asien": [[50.4, 28.9], [52.3, 26.9], [54.8, 26], [56.4, 26.5], [57, 25.4], [60.5, 22.5], [72, 10]] + _MALAKKA[::-1],
    "golf-europa": [[50.4, 28.9], [52.3, 26.9], [54.8, 26], [56.4, 26.5], [57, 25.4], [60.5, 22.5], [57, 16.5]] + _SUEZ + _KANAL,
    "hormus": [[50.4, 28.9], [52.3, 26.9], [54.8, 26], [56.4, 26.5], [57, 25.4], [60.5, 24]],
    "usa-europa": [[-73.8, 40.4], [-60, 42.5], [-30, 48.5], [-6, 49.2]] + _KANAL[3:],
    "schwarzes-meer": [[31, 46.3], [30.4, 43.5], [29.2, 41.4], [29, 41], [27.8, 40.7], [26.1, 40], [25, 38.5], [22.8, 36], [15, 35.8]],
    "ostsee": [[28.8, 60], [23, 59.3], [19, 56], [14, 54.9], [11.2, 54.7], [10.8, 56.5], [10.6, 57.9], [7, 57.6], [4, 53.5]],
}
# Wird so etwas gesagt, will Ivan es auch sehen
SICHTBAR = re.compile(r"rakete|drohne|\bschiff|tanker|frachter|waffenlieferung|liefer[nt]|panzer|kampfjet|\bzölle|\bzoll|gipfel|truppen|soldaten|luftabwehr|blockade|hacker|cyber|protest|demonstr|putsch|\bwahl(?!kampf)|flüchtling|flucht|evaku|waffenruhe|waffenstillstand|abkommen|pipeline|atomkraftwerk|atomwaffe|erdbeben|hurrikan|taifun|überschwemm|hochwasser|waldbrand|vulkan|stromausfall|satellit|u-boot|hubschrauber|hilfsgüter", re.I)


@functools.lru_cache(None)
def laender():
    iso = json.load(open(os.path.join(ASSETS, "globus", "iso.json"), encoding="utf-8"))
    alle = {f["iso"] for f in json.load(open(os.path.join(ASSETS, "karten", "laender.json"), encoding="utf-8"))}
    return {k for k, v in iso.items() if v in alle}


def pruefen(x):
    """Fehlertexte für eine Animation aus dem Auftrag."""
    if not isinstance(x, dict) or x.get("art") not in ARTEN:
        return [f"animation: art fehlt oder ist unbekannt ({', '.join(sorted(ARTEN))})"]
    art, errs = x["art"], []

    def gut(o):
        if isinstance(o, str):
            return o == "EU" or o in laender()
        return isinstance(o, (list, tuple)) and len(o) == 2 and all(isinstance(q, (int, float)) for q in o) and abs(o[0]) <= 180 and abs(o[1]) <= 90

    def punkte(p, n):
        return isinstance(p, list) and len(p) >= n and all(isinstance(q, (list, tuple)) and gut(q) for q in p)

    def braucht(feld, ok):
        if not ok:
            errs.append(f"animation {art}: {feld}")
    if art == "route":
        braucht("von und nach als Länderkürzel oder [lon, lat]", gut(x.get("von")) and gut(x.get("nach")))
        braucht(f"ueber nur mit [lon, lat] oder als Seeweg ({', '.join(SEEWEGE)})", x["ueber"] in SEEWEGE if isinstance(x.get("ueber"), str)
                else all(gut(p) for p in x.get("ueber") or []))
        fz = x.get("fahrzeug", "schiff")
        braucht(f"fahrzeug unbekannt ({', '.join(sorted(FAHRZEUGE))})", fz in FAHRZEUGE)
        braucht("anzahl von 1 bis 6", isinstance(x.get("anzahl", 3), int) and 1 <= x.get("anzahl", 3) <= 6)
        braucht("Schiffe brauchen ueber mit Wegpunkten auf dem Meer", fz not in SEE or "ueber" in x)
    elif art == "sperre":
        braucht("ort als [lon, lat]", gut(x.get("ort")))
        braucht(f"figur unbekannt ({', '.join(sorted(DREHBAR | FEST))})", x.get("figur") is None or x["figur"] in DREHBAR | FEST)
    elif art in ("vormarsch", "pipeline"):
        braucht("von und nach als Länderkürzel oder [lon, lat], ueber als Liste von [lon, lat]", gut(x.get("von")) and gut(x.get("nach")) and punkte(x.get("ueber") or [], 0))
        braucht("fahrzeug ist ein Landfahrzeug oder soldaten", x.get("fahrzeug", "panzer") in DREHBAR - SEE)
        braucht("inhalt gas oder oel", x.get("inhalt", "gas") in ("gas", "oel"))
    elif art in ("front", "blockade") or (art == "gebiet" and "punkte" in x) or (art == "waffenruhe" and "linie" in x):
        n = 3 if art == "gebiet" else 2
        braucht(f"{'punkte' if art == 'gebiet' else 'linie'} als Liste mit mindestens {n} Punkten [lon, lat]", punkte(x.get("punkte" if art == "gebiet" else "linie"), n))
    elif art in ("abkommen", "buendnis", "waffenruhe"):
        braucht("laender mit 2 bis 8 Kürzeln", isinstance(x.get("laender"), list) and 2 <= len(x["laender"]) <= 8 and all(isinstance(c, str) and gut(c) for c in x["laender"]))
        braucht("ort als [lon, lat]", x.get("ort") is None or gut(x["ort"]))
    elif art in ("gebiet", "cyber", "stromausfall", "putsch", "wahl"):
        braucht("land als Kürzel", isinstance(x.get("land"), str) and gut(x["land"]))
        braucht("ort und von als [lon, lat] oder Kürzel", all(x.get(k) is None or gut(x[k]) for k in ("ort", "von")))
    elif art in ("aufmarsch", "luftabwehr", "start", "aufklaerung", "protest", "atom", "katastrophe", "abwurf", "kurs", "figur"):
        braucht("ort als [lon, lat] oder Kürzel", gut(x.get("ort")))
        braucht("nach und gegen als [lon, lat] oder Kürzel", all(x.get(k) is None or gut(x[k]) for k in ("nach", "gegen")))
        braucht("anzahl von 1 bis 9", isinstance(x.get("anzahl", 1), int) and 1 <= x.get("anzahl", 1) <= 9)
        braucht("fahrzeug unbekannt", x.get("fahrzeug", "panzer") in DREHBAR | {"satellit"})
        braucht(f"figur unbekannt ({', '.join(sorted(DREHBAR | FEST))})", x.get("figur", None if art == "figur" else "fass") in DREHBAR | FEST)
        braucht("modus anlage, bunker oder test", x.get("modus", "anlage") in ("anlage", "bunker", "test"))
        braucht("typ erdbeben, sturm, flut, brand oder vulkan", art != "katastrophe" or x.get("typ") in ("erdbeben", "sturm", "flut", "brand", "vulkan"))
        braucht("richtung hoch oder runter", x.get("richtung", "hoch") in ("hoch", "runter"))
    elif art == "gipfel":
        braucht("ort als [lon, lat]", gut(x.get("ort")))
        braucht("laender mit 2 bis 7 Kürzeln", isinstance(x.get("laender"), list) and 2 <= len(x["laender"]) <= 7
                and all(isinstance(c, str) and gut(c) for c in x["laender"]))
    elif art == "saeulen":
        w = x.get("werte")
        braucht('werte als [{"land": "CN", "wert": "98 %", "hoehe": 98}], höchstens 4', isinstance(w, list) and 1 <= len(w) <= 4 and all(
            isinstance(q, dict) and gut(q.get("ort") or q.get("land")) and q.get("wert") and isinstance(q.get("hoehe"), (int, float)) and q["hoehe"] >= 0 for q in w))
    elif art in ("welle", "ausbreitung"):
        braucht("figur unbekannt", x.get("figur", "virus") in DREHBAR | FEST)
        braucht("von als Land oder [lon, lat], nach als Liste von Kürzeln", gut(x.get("von")) and isinstance(x.get("nach"), list)
                and bool(x["nach"]) and all(isinstance(c, str) and gut(c) for c in x["nach"]))
    else:
        braucht("land als Kürzel", isinstance(x.get("land"), str) and gut(x["land"]))
    return errs


def texte(x):
    """Schrift, die die Animation ins Bild bringt (muss gesprochen werden)."""
    return ([str(x["text"])] if x.get("text") else []) + [str(w.get("wert")) for w in x.get("werte") or [] if isinstance(w, dict)]


def lint(item, cfg):
    """Fehler und Hinweise für den ganzen Auftrag. Pflicht sind genug Animationen und ein Beleg für alles Militärische."""
    errs, warns, arten, bewegt, saetze = [], [], set(), 0, 0
    fakten = item.get("facts") or []

    def beleg(wo, x):
        n = x.get("fakt")
        if not (isinstance(n, int) and 1 <= n <= len(fakten)):
            errs.append(f"{wo}: fakt fehlt (Nummer des Fakts, der Ort und Ereignis belegt, ab 1)")
            return None
        return str(fakten[n - 1].get("text", "")).lower()
    for i, sc in enumerate(item["spec"].get("scenes", []), 1):
        grafik = "grafik" in (str(sc.get("source") or "") + " ".join(map(str, sc.get("lines") or []))).lower()
        for j, b in enumerate(sc.get("beats") or [], 1):
            wo, kriegerisch = f"Szene {i} Satz {j}", False
            saetze += 1
            liste = b.get("animation") or []
            if not isinstance(liste, list) or len(liste) > 2:
                errs.append(f"{wo}: animation ist eine Liste mit höchstens zwei Einträgen")
                liste = []
            for x in liste:
                f = pruefen(x)
                errs += [f"{wo}: {q}" for q in f]
                if f:
                    continue
                if x["art"] != "grenze":
                    arten.add(x["art"] + str(x.get("fahrzeug") or x.get("figur") or x.get("typ") or ""))
                if x["art"] in EREIGNIS or x["art"] == "sperre" or x.get("stopp") or x.get("leck") or (x["art"] == "route" and x.get("fahrzeug") in MILITAER):
                    kriegerisch = True
                    beleg(f"{wo} animation {x['art']}", x)
            for x in b.get("einschlaege") or []:
                if not isinstance(x, dict):
                    continue
                kriegerisch = True
                arten.add("einschlag")
                if x.get("art", "rakete") not in EINSCHLAG:
                    errs.append(f"{wo} einschlaege: art unbekannt ({', '.join(sorted(EINSCHLAG))})")
                text, ort = beleg(f"{wo} einschlaege", x), str(x.get("text") or "").lower()
                if text and ort and ort[:5] not in text:
                    errs.append(f"{wo}: Einschlag '{x['text']}', aber Fakt {x['fakt']} nennt den Ort nicht")
            if kriegerisch and not grafik:
                errs.append(f"{wo}: Flugbahnen und Bewegungen als Grafik kennzeichnen, 'Karte: Grafik' in source der Szene")
            gezeigt = bool(b.get("einschlaege")) or any(isinstance(x, dict) and x.get("art") != "grenze" for x in liste)
            bewegt += gezeigt
            if gezeigt and len(str(b.get("say", "")).split()) < 6:
                warns.append(f"{wo}: nur {len(b['say'].split())} Wörter, die Animation ist kaum zu sehen; mindestens 6, besser 8")
            if not gezeigt and SICHTBAR.search(b.get("say", "")):
                warns.append(f"{wo}: '{SICHTBAR.search(b['say']).group()}' wird gesagt, aber nicht gezeigt (animation oder einschlaege)")
    anteil = float(cfg.get("min_anteil", .5))
    zu_wenig = []
    if saetze and bewegt < anteil * saetze:
        zu_wenig.append(f"Animation: nur {bewegt} von {saetze} Sätzen haben animation oder einschlaege, mindestens {anteil:.0%}")
    if len(arten) < int(cfg.get("min_arten", 2)):
        zu_wenig.append(f"Animation: {len(arten)} verschiedene, mindestens {cfg.get('min_arten', 2)}")
    (warns if item.get("urgency") == "EIL" else errs).extend(zu_wenig)   # eine Eilmeldung hält das nicht auf
    return errs, warns
