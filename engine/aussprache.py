#!/usr/bin/env python3
"""Namen aus aller Welt so sprechen wie in der Landessprache (Ivan, 02.01.2027).

assets/aussprache_namen.json enthält je Name die Lautschrift (IPA) der Landessprache. Die deutsche Google-Stimme kennt
aber nur einen Teil aller Laute und lehnt den ganzen Satz ab, wenn ein unbekannter dabei ist. stimm_laute() ersetzt
darum jeden fremden Laut durch den nächstliegenden, den die Stimme kann (geprüft mit der Ausspracheprobe, 02.01.2027).

  python engine/aussprache.py suchen Mykolajiw     Lautschrift in der deutschen Wikipedia nachschlagen
  python engine/aussprache.py zeigen "Satz"        welche Namen erkannt und wie sie gesprochen werden
Ein Name, der noch fehlt, kommt in die Datei oder nur für ein Reel in den Auftrag: spec.aussprache {"Name": "IPA"}.
"""
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATEI = os.path.join(ROOT, "assets", "aussprache_namen.json")

# Laute, die Chirp 3 HD auf Deutsch annimmt, längste zuerst
ERLAUBT = sorted("iː ɪ u ʊ ɔ o e ɛ y ʏ œ a aː ə aɪ aʊ ɔɪ eɪ ɛɪ oʊ uɪ "
                 "p b t d k ɡ g r ʁ χ x h ʤ ʧ ts pf ʒ z s ʃ θ ð w v j ŋ n m l ç f".split(), key=len, reverse=True)
CHINESISCH = [("ʈʂʰ", "ʧ"), ("ʈʂ", "ʤ"), ("tɕʰ", "ʧ"), ("tɕ", "ʤ"), ("pʰ", "P"), ("tʰ", "T"), ("kʰ", "K"),
              ("p", "b"), ("t", "d"), ("k", "ɡ"), ("P", "p"), ("T", "t"), ("K", "k"), ("x", "h")]
ERSATZ = [("tɕ", "ʧ"), ("dʑ", "ʤ"), ("tʂ", "ʧ"), ("dʐ", "ʤ"), ("tʃ", "ʧ"), ("dʒ", "ʤ"), ("ʨ", "ʧ"), ("ʥ", "ʤ"), ("ʦ", "ts"),
          ("ɒ", "ɔ"), ("æ", "a"), ("ɑ", "a"), ("ɐ", "a"), ("ʌ", "a"), ("ɨ", "ɪ"), ("ɯ", "ʊ"), ("ɤ", "ɛ"),
          ("ø", "œ"), ("ɵ", "ʏ"), ("ɜ", "œ"), ("ɹ", "ʁ"), ("ɾ", "r"), ("ʀ", "ʁ"), ("ɣ", "ʁ"), ("ɢ", "ɡ"), ("q", "k"), ("ɦ", "h"),
          ("ʂ", "ʃ"), ("ɕ", "ʃ"), ("ʐ", "ʒ"), ("ʑ", "ʒ"), ("ɲ", "nj"), ("ʎ", "lj"), ("ɟ", "dj"), ("c", "tj"), ("ʋ", "v"),
          ("β", "b"), ("ɫ", "l"), ("ʔ", ""), ("ʕ", ""), ("g", "ɡ")]


def stimm_laute(ipa, land=""):
    """Lautschrift der Landessprache -> nächstliegende Laute der deutschen Stimme. ValueError, wenn etwas übrig bleibt."""
    t = unicodedata.normalize("NFD", ipa.strip().strip("[]/"))
    t = re.sub(r"([aɐɑɛɔoeuɪiœ])\u0303", lambda m: {"ɐ": "a", "ɑ": "a", "o": "ɔ", "e": "ɛ"}.get(m.group(1), m.group(1)) + "ŋ", t)
    t = re.sub(r"[iɪ]\u032f", "j", re.sub(r"[uʊ]\u032f", "U", t))  # Halbvokale
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"(?<![ʒʃ])ʲ(?=[aɑoɔuɛe])", "j", t)  # weicher Mitlaut vor Vokal
    t = re.sub(r"[⁽⁾()ʲˤˁˀˑ‿͡'’]", "", t)
    if land in ("China", "Taiwan"):
        for a, b in CHINESISCH:
            t = t.replace(a, b)
    t = t.replace("ʰ", "")
    t = re.sub(r"(?<=[aɑɒeɛiouː])h(?=\s|$)", "", t)  # stummes h am Wortende (Hisbollah)
    t = re.sub(r"[ħɦ](?=\s|$)", "x", t).replace("ħ", "h")
    for a, b in ERSATZ:
        t = t.replace(a, b)
    t = re.sub(r"([aeɛɔo])(ː?)([jiI])(?![ːaeɛɔouʊ])", lambda m: {"a": "aɪ", "e": "eɪ", "ɛ": "ɛɪ"}.get(m.group(1), "ɔɪ"), t)
    t = re.sub(r"aː?[wU](?![aeɛiɪɔouʊ])|au", "aʊ", t)
    t = re.sub(r"[ɔo]U", "oʊ", t)
    t = re.sub(r"(?<=[iɪ])U", "ʊ", t).replace("U", "v")
    k = "[bdfɡhklmnŋprʁsʃtvwxzʒʤʧjχθð]"
    t = re.sub(r"i(?=ŋ)", "ɪ", t)
    t = re.sub(rf"(^|[^ˈbdfɡhklmnŋprʁsʃtvwxzʒʤʧjχθðaeɛɔou])({k}*)i(?={k}{k}|{k}(?:\s|$|ˈ{k}))", r"\1\2ɪ", t)
    t = re.sub(r"(?<![aɛeɔu])i(?!ː)", "iː", t)
    t = re.sub(rf"iːj(?={k})", "iː", t)
    t = re.sub(r"([uoeɛɔyœʊɪbdfɡklmnprsʃtvzʒ])ː", r"\1", t)
    t = re.sub(r"([bdfɡklmnprstvz])(ˈ?)\1", r"\2\1", t)
    t = re.sub(r"ɪ[jiː]+(?=\s|$)", "ɪj", t)
    t = re.sub(r"(ˈ[^aeɛiɪɔouʊyʏœə\s]*)ə", r"\1ɛ", t)
    t = re.sub(rf"e(?=r{k})|e(?=rˈ)", "ɛ", t)
    rest = re.sub("|".join(map(re.escape, ERLAUBT)) + r"|[ˈˌ.\s]", "", t)
    if rest:
        raise ValueError(f"Laute '{rest}' in [{ipa}] kann die Stimme nicht")
    return re.sub(r"\s+", " ", t)


def namen(extra=None):
    """{Name: (Lautschrift der Landessprache, Laute für die Stimme)}; extra: {"Name": "IPA"} aus dem Auftrag."""
    d = json.load(open(DATEI, encoding="utf-8")) if os.path.exists(DATEI) else {}
    eintraege = {n: dict(e, land=land) for land, liste in d.get("namen", {}).items() for n, e in liste.items()}
    for n, ipa in (extra or {}).items():
        eintraege[n] = ipa if isinstance(ipa, dict) else {"ipa": ipa}
    out = {}
    for n, e in eintraege.items():
        try:
            out[n] = (e["ipa"], e.get("stimme") or stimm_laute(e["ipa"], e.get("land", "")))
        except (ValueError, KeyError) as f:  # ein kaputter Eintrag darf kein Reel aufhalten
            print(f"Warnung: Aussprache von {n} übersprungen: {f}", flush=True)
    return out


def treffer(text, extra=None):
    """Namen im Text, auch im Genitiv (Chameneis): [(Anfang, Ende, Wort, IPA, Stimme)], lange Namen zuerst, ohne Überlappung."""
    belegt, out = [], []
    alle = namen(extra)
    for n in sorted(alle, key=len, reverse=True):
        for m in re.finditer(r"(?<!\w)" + re.escape(n) + r"(s?)(?!\w)", text):
            if any(m.start() < b and a < m.end() for a, b in belegt):
                continue
            belegt.append(m.span())
            ipa, stimme = alle[n]
            out.append((m.start(), m.end(), m.group(0), ipa + m.group(1), stimme + m.group(1)))
    return sorted(out)


def ersetzen(text, form, extra=None):
    """Ersetzt jeden Namen im Text durch form(IPA, Stimme), z. B. für ElevenLabs oder Piper."""
    for a, b, _, ipa, stimme in reversed(treffer(text, extra)):
        text = text[:a] + form(ipa, stimme) + text[b:]
    return text


def pruefen(item):
    """Für check.py: (Fehler, Hinweise). Fehler: Lautschrift im Auftrag unbrauchbar. Hinweis: Ort auf der Karte wird
    gesprochen, steht aber weder in der Liste noch bei den festen deutschen Namen."""
    spec, fehler, hinweise = item.get("spec") or {}, [], []
    extra = spec.get("aussprache") or {}
    if not isinstance(extra, dict):
        return ['spec.aussprache muss {"Name": "IPA"} sein'], []
    for n, ipa in extra.items():
        try:
            stimm_laute(ipa)
        except (ValueError, AttributeError) as e:
            fehler.append(f"Aussprache {n}: {e}")
    d = json.load(open(DATEI, encoding="utf-8"))
    bekannt = set(d["deutsch"]) | set(extra) | {n for liste in d["namen"].values() for n in liste}
    text = " ".join(b.get("say", "") for sc in spec.get("scenes", []) for b in sc.get("beats") or [])

    def orte(x):
        if isinstance(x, dict):
            if isinstance(x.get("text"), str) and "lat" in x:  # Beschriftung auf der Karte
                yield x["text"]
            x = x.values()
        elif not isinstance(x, list):
            return
        for y in x:
            yield from orte(y)
    for n in sorted(set(orte(spec.get("scenes")))):
        if n not in bekannt and not any(b in n for b in bekannt) and re.search(r"(?<!\w)" + re.escape(n) + r"s?(?!\w)", text):
            hinweise.append(f"Aussprache: '{n}' ist nicht in assets/aussprache_namen.json. Lautschrift nachschlagen "
                            f"(python3 engine/aussprache.py suchen \"{n}\") und als spec.aussprache angeben")
    return fehler, hinweise


def suchen(name):
    import urllib.parse
    import urllib.request
    url = "https://de.wikipedia.org/w/index.php?" + urllib.parse.urlencode({"action": "raw", "title": name.replace(" ", "_")})
    for _ in range(3):
        req = urllib.request.Request(url, headers={"User-Agent": "aktien-reels"})
        r = urllib.request.urlopen(req, timeout=20).read().decode()
        ziel = re.match(r"#(?:REDIRECT|WEITERLEITUNG)\s*\[\[([^\]|#]+)", r, re.I)
        if not ziel:
            break
        url = "https://de.wikipedia.org/w/index.php?" + urllib.parse.urlencode({"action": "raw", "title": ziel.group(1)})
    return [a or b for a, b in re.findall(r"IPA\d?\s*=\s*([^|}\n]+)|\{\{IPA\|([^|}]+)", r[:8000])]


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("suchen", "zeigen"):
        sys.exit(__doc__)
    if sys.argv[1] == "zeigen":
        for _, _, wort, ipa, stimme in treffer(" ".join(sys.argv[2:])):
            print(f"{wort}: [{ipa}] -> Stimme [{stimme}]")
    else:
        for ipa in suchen(" ".join(sys.argv[2:])) or ["nichts gefunden"]:
            try:
                print(f"[{ipa}] -> Stimme [{stimm_laute(ipa)}]")
            except ValueError as e:
                print(e)
