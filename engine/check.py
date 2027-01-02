#!/usr/bin/env python3
"""Pruefer ohne KI: prueft ein Queue-Element, bevor Stimme und Video entstehen.

  python3 engine/check.py queue/2026-12-18-bmw.json

Regeln: jede Zahl im Video und in der Caption muss in einem belegten Fakt stehen; jeder Fakt
braucht Quellen von mindestens 2 Domains, Zahlen-Fakten mindestens eine Primaerquelle (tier A);
keine Kauf-/Verkaufssprache; Laenge; Hinweise ("Keine Anlageberatung" bei Finanzen, immer
"Mit KI erstellt"). Bereich "news": Fakten der Art "ereignis" duerfen statt einer Primaerquelle
zwei verschiedene Agenturen/Leitmedien aus config "agenturen" haben; Social Media zaehlt nur als
Originalaussage eines offiziellen Kontos (konto_offiziell: true).
Exit 0 = bestanden, 1 = Fehler (Bericht als JSON).
"""
import json
import os
import re
import sys
from urllib.parse import urlparse

import animation_regeln
from media import filmvorrat

# Gilt immer: keine Anlageberatung, keine Versprechen
BLOCK_ALL = [r"kaufempfehlung", r"verkaufsempfehlung", r"jetzt (?:kaufen|verkaufen|einsteigen|zuschlagen)",
             r"kaufen oder verkaufen", r"kursziel", r"geheimtipp", r"nicht verpassen", r"garantiert",
             r"du wirst nicht glauben"]
# Nur im Bereich Finanzen (in allgemeinen Nachrichten sind "Rakete" oder "Crash" oft woertlich gemeint)
BLOCK_FIN = [r"unterbewertet", r"überbewertet", r"schnäppchen", r"rakete", r"\bchancen?\b", r"\bcrash",
             r"\bver(?:doppel|zehnfach)"]
WARN = [r"\bkaufen\b", r"\bverkaufen\b", r"\bwird (?:steigen|fallen)\b", r"\bkursprognose\b"]
# Reisserisch: Warnung, damit der Faktencheck genau hinsieht
WARN_NEWS = [r"\bschock", r"unfassbar", r"wahnsinn", r"\bkrass", r"\birre\b", r"skandal", r"bombe\b"]
SOCIAL = ("x.com", "twitter.com", "instagram.com", "tiktok.com", "facebook.com", "youtube.com", "t.me", "threads.net")
NUM = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?")
KEYS = ("label", "value", "sub", "title", "text", "big", "small", "say", "kicker")
TYPES = {"bignumber", "bars", "cards", "question", "hook", "media"}
MEDIA_KINDS = {"screenshot", "card", "photo", "chart", "map"}
WPS = 3.2
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def factcheck_required(item):
    """config.json "faktencheck": "alle" (Probephase) oder "eil" (nur Eilmeldungen) oder "aus"."""
    try:
        mode = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8")).get("faktencheck", "alle")
    except Exception:
        mode = "alle"
    return mode == "alle" or (mode == "eil" and item.get("urgency") == "EIL")


def numbers(text):
    out = []
    for m in NUM.finditer(text):
        s = m.group()
        if re.match(r"\.\s*(?:Quartal|Halbjahr|Mal|Platz)", text[m.end():]):
            continue  # Ordnungszahl wie "3. Quartal"
        n = float(s.replace(".", "").replace(",", "."))
        if s.isdigit() and 1990 <= n <= 2040:
            continue  # Jahreszahl
        out.append((s, round(n, 6)))
    return out


def domain(url):
    d = urlparse(url or "").netloc.lower()
    return d[4:] if d.startswith("www.") else d


def visible_texts(item):
    texts = [("Caption", ln) for ln in item.get("caption", "").splitlines()
             if not ln.strip().lower().startswith(("quellen", "titelbild: foto von"))]
    if isinstance(item.get("titelbild"), dict):
        tb = item["titelbild"]
        texts += [("Titelbild", str(x).replace("*", "")) for x in [tb.get("oben") or ""] + list(tb.get("zeilen") or []) if x]
    if item.get("erster_kommentar"):
        texts.append(("Erster Kommentar", str(item["erster_kommentar"])))
    for i, sc in enumerate(item["spec"]["scenes"], 1):
        where = f"Szene {i}"
        texts += [(where, sc[k]) for k in KEYS if isinstance(sc.get(k), str)]
        for lst in ("pills", "rows", "cards", "beats"):
            for el in sc.get(lst, []):
                texts += [(where, el[k]) for k in KEYS if isinstance(el.get(k), str)]
        for b in sc.get("beats") or []:
            schild = b.get("schild") if isinstance(b.get("schild"), dict) else {}
            texts += [(where, str(x)) for x in (schild.get("text"), schild.get("sub"), b.get("zahl")) if x]
            texts += [(where, str(x["text"])) for x in b.get("einschlaege") or [] if isinstance(x, dict) and x.get("text")]
            texts += [(where, t) for x in b.get("animation") or [] if isinstance(x, dict) for t in animation_regeln.texte(x)]
        texts += [(where, ln) for ln in sc.get("lines", []) if not ln.lower().startswith("quellen")]
        if isinstance(sc.get("media"), dict) and isinstance(sc["media"].get("label"), str):
            texts.append((where, sc["media"]["label"]))
    return texts


def media_lint(item):
    """Bilder: nur belegte Quellen zeigen, nur freie Fotos, Kurse nur bei Finanzthemen."""
    errs = []
    srcs = {s.get("url", "").rstrip("/") for f in item.get("facts", []) for s in f.get("sources", [])}
    for i, sc in enumerate(item["spec"].get("scenes", []), 1):
        for j, c in enumerate(sc.get("cards") or [], 1):
            ph = c.get("photo")
            if ph is not None and not (isinstance(ph, dict) and (ph.get("wiki") or ph.get("commons") or ph.get("query"))):
                errs.append(f"Szene {i}: Karte {j} photo braucht wiki, commons oder query")
        for j, b in enumerate(sc.get("beats") or [], 1):
            for feld in ("foto", "objekt"):
                ph = b.get(feld)
                if ph is not None and not (isinstance(ph, dict) and (ph.get("wiki") or ph.get("commons") or ph.get("query"))):
                    errs.append(f"Szene {i}: Satz {j} {feld} braucht wiki, commons oder query")
            fi = b.get("film")
            if fi is not None and not (isinstance(fi, dict) and (fi.get("vorrat") or fi.get("commons") or fi.get("query"))):
                errs.append(f"Szene {i}: Satz {j} film braucht vorrat, commons (Dateiname) oder query")
            elif fi and fi.get("vorrat") and fi["vorrat"] not in filmvorrat():
                errs.append(f"Szene {i}: Satz {j} film: '{fi['vorrat']}' gibt es nicht im Vorrat ({', '.join(filmvorrat())})")
            for x in b.get("einschlaege") or []:
                if not (isinstance(x, dict) and isinstance(x.get("lon"), (int, float)) and isinstance(x.get("lat"), (int, float))):
                    errs.append(f"Szene {i}: Satz {j} einschlaege brauchen lon und lat")
            if b.get("schild") is not None and not (isinstance(b["schild"], dict) and b["schild"].get("text")):
                errs.append(f"Szene {i}: Satz {j} schild braucht text")
        for key in ("media", "bg"):
            m = sc.get(key)
            if m is None:
                continue
            if not isinstance(m, dict) or m.get("kind") not in MEDIA_KINDS:
                errs.append(f"Szene {i}: {key} braucht kind ({', '.join(sorted(MEDIA_KINDS))})")
                continue
            k = m["kind"]
            if key == "bg" and k != "photo":
                errs.append(f"Szene {i}: Hintergrund (bg) nur als photo")
            if key == "media" and sc.get("type") != "media":
                errs.append(f"Szene {i}: media nur in Szenen vom Typ media (sonst bg verwenden)")
            if k in ("screenshot", "card"):
                if (m.get("url") or "").rstrip("/") not in srcs:
                    errs.append(f"Szene {i}: {k}-Adresse muss eine Quelle aus facts sein")
                if k == "screenshot" and not m.get("mark"):
                    errs.append(f"Szene {i}: screenshot braucht mark (wörtliche Textstelle der Seite)")
            if k == "photo" and not (m.get("commons") or m.get("query")):
                errs.append(f"Szene {i}: photo braucht commons (Dateiname) oder query")
            if k == "chart":
                if item.get("bereich", "finanzen") != "finanzen":
                    errs.append(f"Szene {i}: Kurschart nur bei Finanzthemen")
                if not m.get("symbol"):
                    errs.append(f"Szene {i}: chart braucht symbol (Yahoo-Kürzel, z. B. PUM.DE)")
            if k == "map" and not m.get("countries"):
                errs.append(f"Szene {i}: map braucht countries (ISO-3, z. B. UKR)")
    return errs


def _norm_tokens(text):
    t = text.lower().replace("*", "")
    t = re.sub(r"[\u2212\u2013-](?=\d)", " minus ", t)
    t = re.sub(r"\+(?=\d)", " plus ", t)
    t = t.replace("%", " prozent ").replace("mio.", " millionen ").replace("mrd.", " milliarden ")
    t = t.replace("\u20ac", " euro ").replace("$", " dollar ")
    return re.findall(r"\d+(?:,\d+)?|[a-zäöüß]+", t)


def _screen_texts(sc):
    out = []
    for k in ("label", "value", "sub", "text"):
        if isinstance(sc.get(k), str):
            out.append(sc[k])
    if isinstance(sc.get("media"), dict) and isinstance(sc["media"].get("label"), str):
        out.append(sc["media"]["label"])
    out += [p.get("text", "") for p in sc.get("pills", [])]
    out += [str(b["zahl"]) for b in sc.get("beats") or [] if b.get("zahl")]
    out += [str(x.get("text") or "") for b in sc.get("beats") or [] for x in b.get("einschlaege") or [] if isinstance(x, dict)]
    out += [t for b in sc.get("beats") or [] for x in b.get("animation") or [] if isinstance(x, dict) for t in animation_regeln.texte(x)]
    for c in sc.get("cards", []):
        out += [c.get("big", ""), c.get("small", "")]
    for r in sc.get("rows", []):
        out += [r.get("label", ""), r.get("value", ""), r.get("text", "")]
    return out


def match_lint(spec):
    """Alles, was auf dem Bildschirm steht, muss im Sprechtext derselben Szene vorkommen."""
    errs = []
    for i, sc in enumerate(spec.get("scenes", []), 1):
        spoken = _norm_tokens(" ".join(b.get("say", "") for b in sc.get("beats", [])))
        for txt in _screen_texts(sc):
            for tok in _norm_tokens(txt):
                if tok == "plus" or (len(tok) <= 3 and not tok.isdigit()):
                    continue
                if tok.isdigit() or "," in tok:
                    ok = tok in spoken
                else:
                    ok = any(tok[:5] == w[:5] for w in spoken)
                if not ok:
                    errs.append(f"Bild/Ton: Szene {i}: '{tok}' steht im Bild ('{txt}'), wird aber nicht gesprochen")
    return errs


def sprech_lint(spec):
    """Mechanische Sprechregeln (state/sprechregeln.md): was die KI-Stimme falsch betont."""
    errs = []
    for i, sc in enumerate(spec.get("scenes", []), 1):
        for j, b in enumerate(sc.get("beats", []), 1):
            say, wo = b.get("say", ""), f"Stimme Szene {i} Beat {j}"
            if re.search(r"(?:^|[.!?…]\s+)[\wÄÖÜäöüß-]+\?", say):
                errs.append(f"{wo}: Ein-Wort-Frage ('Warum?') klingt nicht fragend. 3 bis 6 Wörter: 'Und warum ist das so?'")
            if re.search(r":\s*[A-ZÄÖÜ„\"»]", say):
                errs.append(f"{wo}: kein Doppelpunkt im Sprechtext. Zitat als indirekte Rede "
                            "('Lang schreibt, das sei eine blöde Aktion gewesen.'), Aufzählung als ganzer Satz")
            for s in re.split(r"(?<=[.!?])\s+", say.replace("...", "…").strip()):
                w = [x for x in s.split() if re.search(r"\w", x)]
                if w and len(w) <= 2 and not s.endswith("?"):
                    errs.append(f"{wo}: Satzfetzen '{s}' ohne Verb klingt abgehackt. Ganzen Satz bilden")
    return errs


# Medien und Agenturen gehören in die Quellenzeile im Bild, nicht in den Sprechtext (Ivan, 28.12.2026)
MEDIEN = re.compile(r"\b(?:dpa(?:-AFX)?|AFP|AP|Reuters|Bloomberg|ZDF(?:heute)?|ARD|Tagesschau|n-tv|ntv|RTL|WDR|NDR|MDR|SWR|"
                    r"Deutschlandfunk|Deutsche Welle|Tagesspiegels?|Handelsblatts?|FAZ|Süddeutschen?|Rheinischen? Post|"
                    r"Stuttgarter Nachrichten|Berliner Zeitung|inFranken|CNN|CNBC|NBC|BBC|CNA|Al Jazeera|TechCrunch|"
                    r"New York Times|Washington Post|Wall Street Journal|Financial Times|Politico|Politbarometers?)\b")
# Namen, die auch normale Wörter sind, nur nach einer Zuschreibung
MEDIEN_NACH = re.compile(r"\b(?:laut|berichtet|meldet|schreibt|sagt|sagte)\s+(?:der|dem|die)?\s*"
                         r"(?:Spiegel|Welt|Bild|Zeit|Stern|Focus|Medien\w*|Berichten)\b", re.I)


def quellen_lint(item):
    """Keine Medien im Sprechtext, höchstens einmal "laut", dafür in jeder Szene eine Quellenzeile im Bild."""
    errs, laut = [], 0
    for i, sc in enumerate(item["spec"].get("scenes", []), 1):
        for j, b in enumerate(sc.get("beats") or [], 1):
            say = b.get("say", "")
            laut += len(re.findall(r"\blaut\b", say, re.I))
            for m in list(MEDIEN.finditer(say)) + list(MEDIEN_NACH.finditer(say)):
                if m.group().lower() not in str(item.get("company", "")).lower():  # das Medium ist selbst das Thema
                    errs.append(f"Quelle im Sprechtext: Szene {i} Beat {j}: '{m.group()}' nicht sprechen, "
                                "sondern in source der Szene schreiben. Unbestätigtes mit 'soll' oder 'offenbar'")
        if sc.get("type") != "question" and not str(sc.get("source") or "").strip():
            errs.append(f"Szene {i}: source fehlt. Die Quelle wird nicht gesprochen, also muss sie im Bild stehen")
    if laut > 1:
        errs.append(f"Quelle im Sprechtext: {laut}-mal 'laut'. Höchstens einmal, sonst 'sagt', 'schreibt' oder 'fordert' mit Namen")
    return errs


def muster_lint(item):
    """Erfolgsmuster (state/lessons.md): bekannte Person im ersten Bild und im ersten Satz. Ausnahme EIL.
    In der Reihe welt darf statt der Person das Land stehen (Feld ort), in dem es passiert."""
    if item.get("urgency") == "EIL":
        return []
    m = item.get("muster")
    if isinstance(m, dict) and item.get("reihe") == "welt" and not m.get("person") and str(m.get("ort") or "").strip():
        m, nur_ort = dict(m, person=m["ort"]), True
    else:
        nur_ort = False
    if not isinstance(m, dict) or not all(str(m.get(k) or "").strip() for k in ("person", "thema", "reaktion")):
        return ['Muster: Feld muster fehlt oder ist unvollständig: {"person": "Donald Trump", "thema": "worum es geht", '
                '"reaktion": "wer wie reagiert oder was kippt"}']
    errs = []
    hook = next((s for s in item["spec"].get("scenes", []) if s.get("type") == "hook"), {})
    satz = ((hook.get("beats") or [{}])[0]).get("say", "")
    name = str(m["person"]) if nur_ort else str(m["person"]).split()[-1]
    if not re.search(rf"\b{re.escape(name)}s?\b", satz):
        errs.append(f"Muster: '{name}' muss im ersten gesprochenen Satz vorkommen")
    bg = hook.get("bg") or {}
    if not nur_ort and (not bg.get("person") or name.lower() not in " ".join(str(bg.get(k) or "") for k in ("wiki", "query", "commons")).lower()):
        errs.append(f'Muster: Das erste Bild muss {m["person"]} zeigen (Hook bg mit "wiki" und "person": true)')
    return errs


def auflage_lint(item):
    """Zweite Auflage (Feld auflage_von): nur einmal je Original, neuer Einstieg, normales Reel (Ivan, 02.01.2027)."""
    von = item.get("auflage_von")
    if not von:
        return []
    from plan import auflagen
    try:
        with open(os.path.join(ROOT, "done", os.path.basename(str(von)) + ".json"), encoding="utf-8") as f:
            original = json.load(f)
    except (OSError, ValueError):
        return [f"Zweite Auflage: Original '{von}' gibt es nicht in done/"]
    errs = []
    if original.get("auflage_von"):
        errs.append("Zweite Auflage: Das Original ist selbst schon eine zweite Auflage")
    if von in auflagen(ohne=item["id"]):
        errs.append(f"Zweite Auflage: Zu '{von}' gibt es schon eine")
    if item.get("urgency") == "EIL":
        errs.append("Zweite Auflage: zählt als normales Reel, urgency HEUTE statt EIL")

    def einstieg(i):
        return ((i["spec"].get("scenes") or [{}])[0].get("beats") or [{}])[0].get("say", "").strip().lower()
    if einstieg(item) == einstieg(original):
        errs.append("Zweite Auflage: Der erste Satz muss anders sein als im Original")
    return errs


def folgen_lint(item):
    """Letzter gesprochener Satz lädt zum Folgen ein, davor steht die Schlussfrage (Ivan, 29.12.2026)."""
    beats = [b.get("say", "") for sc in item["spec"].get("scenes", [])[-1:] for b in sc.get("beats") or []]
    if not beats or not re.search(r"\bfolgt? uns\b", beats[-1], re.I):
        return ["Schluss: Der letzte Beat muss zum Folgen einladen, zum Beispiel 'Folg uns, dann erfährst du, wie es weitergeht.'"]
    if "?" not in " ".join(beats[:-1]):
        return ["Schluss: Vor dem Folgen-Hinweis fehlt die Schlussfrage als eigener Beat"]
    return []


def run(item):
    errors, warns = [], []
    for f in ("id", "company", "caption", "facts", "spec"):
        if f not in item:
            errors.append(f"Feld fehlt: {f}")
    if errors:
        return {"ok": False, "errors": errors, "warnings": warns}

    try:
        cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    except Exception:
        cfg = {}
    agenturen = set(cfg.get("agenturen", []))
    bereich = item.get("bereich", "finanzen")
    if bereich not in ("finanzen", "news"):
        errors.append(f"Unbekannter bereich '{bereich}' (finanzen oder news)")

    reihen = (cfg.get("plan") or {}).get("reihen") or {}
    if reihen:
        reihe = item.get("reihe")
        if reihe and reihe not in reihen:
            errors.append(f"Unbekannte Reihe '{reihe}' ({', '.join(reihen)})")
        elif reihe and item.get("urgency") != "EIL":
            hook = next((s for s in item["spec"].get("scenes", []) if s.get("type") == "hook"), {})
            if hook.get("kicker") != reihen[reihe]["name"]:
                errors.append(f"Hook: kicker muss der Name der Reihe sein ('{reihen[reihe]['name']}')")
        if reihe == "welt":
            for i, sc in enumerate(item["spec"].get("scenes", []), 1):
                if not sc.get("ort") and not any(b.get("ort") for b in sc.get("beats") or []):
                    warns.append(f"Szene {i}: ort fehlt, die Karte zeigt weiter das Land der Szene davor")
        if not reihe:
            warns.append("Feld reihe fehlt (siehe python3 engine/plan.py)")

    ll = cfg.get("leitlinie") or {}
    if ll and item["id"][:10] >= ll.get("ab", ""):
        if item["id"][:10] >= "2026-12-24" and not str(item.get("gespraech") or "").strip():
            errors.append("Leitlinie: Feld gespraech fehlt (ein Satz: Warum reden heute viele darüber, wer streitet, wer ist betroffen?)")
        folge = item.get("folge")  # nur, wenn ein Fakt sie trägt; große Nachrichten kommen ohne aus
        if folge is not None and not (isinstance(folge, dict) and str(folge.get("satz", "")).strip()
                                      and isinstance(folge.get("fakt"), int) and 1 <= folge["fakt"] <= len(item["facts"])):
            errors.append('Leitlinie: folge braucht {"satz": "...", "fakt": Nummer des Fakts, der sie belegt (ab 1)} oder null')

    pool = set()
    for i, fact in enumerate(item["facts"], 1):
        srcs = fact.get("sources", [])
        short = fact.get("text", "")[:70]
        doms = {domain(s.get("url")) for s in srcs} - {""}
        if len(doms) < 2:
            errors.append(f"Fakt {i}: Quellen von weniger als 2 Domains ({short})")
        kind = fact.get("kind", "fakt")
        for s_ in srcs:  # Social Media nur als Originalaussage eines offiziellen Kontos
            d = domain(s_.get("url"))
            if any(d == x or d.endswith("." + x) for x in SOCIAL) and s_.get("tier") == "A" \
                    and not s_.get("konto_offiziell"):
                errors.append(f"Fakt {i}: Social-Media-Quelle nur als tier A, wenn konto_offiziell: true ({d})")
        if kind == "ereignis":
            ag = {d for d in doms if any(d == a or d.endswith("." + a) for a in agenturen)}
            if len(ag) < 2:
                errors.append(f"Fakt {i}: Ereignis braucht 2 verschiedene Agenturen/Leitmedien aus config 'agenturen' ({short})")
        elif kind not in ("einordnung", "fakt"):
            errors.append(f"Fakt {i}: unbekannte Art '{kind}' (fakt, ereignis, einordnung)")
        elif kind == "fakt" and not any(s_.get("tier") == "A" for s_ in srcs):
            errors.append(f"Fakt {i}: keine Primärquelle (tier A) ({short})")
        if kind != "einordnung":  # nur Zahlen mit Primaer- oder Agenturbeleg zaehlen
            pool.update(n for _, n in numbers(fact.get("text", "")))

    for where, t in visible_texts(item):
        low = t.lower()
        for p in BLOCK_ALL + (BLOCK_FIN if bereich == "finanzen" else []):
            m = re.search(p, low)
            if m:
                errors.append(f"{where}: verbotene Formulierung '{m.group()}'")
        for p in WARN + (WARN_NEWS if bereich == "news" else []):
            m = re.search(p, low)
            if m:
                warns.append(f"{where}: bitte prüfen '{m.group()}'")
        if t in {r.get("name") for r in reihen.values()}:
            continue  # Name der Reihe ("Die Woche in 30 Sekunden") ist keine Faktenangabe
        for s, n in numbers(t):
            if n not in pool:
                errors.append(f"{where}: Zahl '{s}' steht in keinem belegten Fakt")

    try:
        import render
        errors += ["Layout: " + m for m in render.lint_spec(item["spec"])]
    except Exception as e:  # Layoutpruefung darf den Rest nicht verhindern
        warns.append(f"Layoutprüfung nicht möglich: {e}")

    errors += match_lint(item["spec"])
    errors += media_lint(item)
    if item["id"][:10] >= (cfg.get("animationen") or {}).get("ab", "9999"):
        e_, w_ = animation_regeln.lint(item, cfg["animationen"])
        errors += e_
        warns += w_

    scenes = item["spec"].get("scenes", [])
    for i, sc in enumerate(scenes, 1):
        if sc.get("type") not in TYPES:
            errors.append(f"Szene {i}: unbekannter Typ {sc.get('type')}")
        if not sc.get("beats"):
            errors.append(f"Szene {i}: keine Sprechtexte (beats)")
    # Sprechregeln: ab 26.12. Pflicht, davor nur Hinweis (laufende Aufträge nicht blockieren)
    if item["id"][:10] >= "2026-12-26":
        errors += sprech_lint(item["spec"])
    else:
        warns += sprech_lint(item["spec"])
    errors += auflage_lint(item)
    if item["id"][:10] >= (cfg.get("muster") or {}).get("ab", "9999"):
        errors += quellen_lint(item) + muster_lint(item)
    if item["id"][:10] >= (cfg.get("muster") or {}).get("folgen_ab", "9999"):
        errors += folgen_lint(item)
    import neugier
    if "experiment" in item and not item["experiment"] and item.get("urgency") != "EIL" and not item.get("experiment_aus") \
            and item["id"][:10] >= neugier.cfg()["ab"] and neugier.faellig(neugier.cfg(), item["id"]):
        warns.append("Neugier: Ein Experiment ist fällig, im Auftrag steht aber null (python3 engine/neugier.py vorschlag)")
    beats = [b for sc in scenes for b in sc.get("beats", [])]
    est = sum(len(b.get("say", "").split()) for b in beats) / WPS + 0.25 * len(beats)
    limit = item["spec"].get("max_seconds", 70)
    lg = cfg.get("laenge") or {}
    if item.get("ausfuehrlich") and lg.get("ausfuehrlich"):  # große Geopolitik-Themen dürfen länger sein
        if item.get("reihe") in lg["ausfuehrlich"].get("reihen", []):
            lg = {**lg, **lg["ausfuehrlich"]}
        else:
            errors.append("ausfuehrlich gilt nur für die Reihen " + ", ".join(lg["ausfuehrlich"].get("reihen", [])))
    if lg and item["id"][:10] >= lg.get("ab", ""):
        woerter = sum(len(b.get("say", "").split()) for b in beats)
        if limit > lg["max_sekunden"]:
            errors.append(f"spec.max_seconds höchstens {lg['max_sekunden']} (steht auf {limit})")
        if woerter > lg["max_woerter"]:
            errors.append(f"Zu lang: {woerter} gesprochene Wörter (Grenze {lg['max_woerter']}). "
                          "Nebensachen streichen, nicht schneller sprechen")
    if est > limit + 3:
        errors.append(f"Zu lang: ca. {est:.0f} s (Grenze {limit} s)")

    if factcheck_required(item) and not (item.get("faktencheck") or {}).get("ok"):
        errors.append("Unabhängiger Faktencheck fehlt oder nicht bestanden")

    cap = item["caption"]
    if bereich == "finanzen" and "keine anlageberatung" not in cap.lower():
        errors.append("Caption: Hinweis 'Keine Anlageberatung' fehlt")
    if "mit ki erstellt" not in cap.lower():
        errors.append("Caption: Hinweis 'Mit KI erstellt' fehlt")
    if bereich == "finanzen" and item["spec"].get("hinweis", "x") == "":
        errors.append("Finanzthema: Bildhinweis 'Keine Anlageberatung' darf nicht leer sein")
    if len(cap) > 2200:
        errors.append("Caption länger als 2200 Zeichen")
    if cap.count("#") > 10:
        warns.append("mehr als 10 Hashtags")
    if item.get("titelbild"):
        import titelbild
        variante = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8")).get("titelbild", "aus")
        warns += titelbild.pruefen(item["titelbild"], variante)
    if not item.get("erster_kommentar"):
        warns.append("Feld erster_kommentar fehlt: Unter dem Reel erscheint nur eine allgemeine Frage")

    return {"ok": not errors, "errors": list(dict.fromkeys(errors)),
            "warnings": list(dict.fromkeys(warns)), "sekunden_geschaetzt": round(est)}


def main():
    rep = run(json.load(open(sys.argv[1], encoding="utf-8")))
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
