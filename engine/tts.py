#!/usr/bin/env python3
"""Stimme: spricht jeden Beat einzeln, misst die Laenge und fuegt alles zu voice.wav zusammen.
So passen Untertitel und Bilder exakt zur Stimme.

Engines (alle kostenlos):
  piper       Standard. Freie deutsche Stimme, schnell, laeuft auf jeder CPU.
  chatterbox  Experimentell. Klont deine Stimme aus VOICE_REF (10-20 s saubere Aufnahme).
  silence     Nur fuer Tests (Stille in Sprechlaenge).
"""
import json
import os
import re
import subprocess
import sys
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aussprache  # noqa: E402

SR = 24000
STIMME = ""  # welche Stimme das letzte Reel wirklich gesprochen hat (ElevenLabs, Google, Piper)
NAMEN_EXTRA = {}  # Aussprache nur fuer dieses Reel, aus spec["aussprache"] {"Name": "IPA"}
GAP = 0.18  # Pause nach jedem Satz in Sekunden


_ONES = None


def _de_number(token):
    """'1.776,2' -> 'eintausendsiebenhundertsechsundsiebzig Komma zwei'."""
    from num2words import num2words
    head, _, tail = token.partition(",")
    digits = head.replace(".", "")
    if not digits:
        return token
    n = int(digits)
    if not tail and not "." in head and len(digits) == 4 and 1900 <= n <= 2099:
        words = num2words(n, lang="de", to="year")
    else:
        words = num2words(n, lang="de")
    if tail:
        words += " Komma " + " ".join(num2words(int(c), lang="de") for c in tail)
    return words


_WAEHRUNG = r"(Euro|Dollar)(?!\w)"
_BETRAG = r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+|\d+),(\d\d)(?!\d)"


def _preise(text):
    """Preise wie im Alltag (Ivan, 22.12.2026): '7,50 Euro' -> 'sieben Euro fünfzig', '7,50 statt 5 Euro' ->
    'sieben fünfzig statt ...', '0,50 Euro' -> 'fünfzig Cent'. Andere Kommazahlen (Prozent, Millionen) bleiben."""
    from num2words import num2words

    def wort(n):
        return "ein" if n == 1 else num2words(n, lang="de")

    def mit_einheit(m):
        ganz, cent, einheit = int(m.group(1).replace(".", "")), int(m.group(2)), m.group(3)
        if not ganz and cent:
            return f"{wort(cent)} Cent"
        return f"{wort(ganz)} {einheit}" + (f" {num2words(cent, lang='de')}" if cent else "")

    def ohne_einheit(m):
        ganz, cent = int(m.group(1).replace(".", "")), int(m.group(2))
        if not ganz and cent:
            return f"{wort(cent)} Cent"
        return num2words(ganz, lang="de") + (f" {num2words(cent, lang='de')}" if cent else "")

    # Betrag ohne eigene Einheit, die Einheit folgt erst nach der zweiten Zahl
    text = re.sub(_BETRAG + r"(?=\s+(?:statt|auf|bis|und|oder|zu|nach)\s+(?:bisher\s+|zu\s+)?\d[\d.,]*\s+" + _WAEHRUNG + ")",
                  ohne_einheit, text)
    return re.sub(_BETRAG + r"\s+" + _WAEHRUNG, mit_einheit, text)


def sprechtext(text, dict_path=None):
    """Macht aus Anzeigetext Sprechtext: Fachwörter, Einheiten, Zahlen ausgeschrieben."""
    d = {}
    path = dict_path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                     "assets", "aussprache.json")
    if os.path.exists(path):
        d = {k: v for k, v in json.load(open(path, encoding="utf-8")).items() if not k.startswith("_")}
    for k in sorted(d, key=len, reverse=True):
        text = re.sub(r"(?<![\w])" + re.escape(k) + r"(?![\w])", d[k], text)
    text = text.replace("Mio.", "Millionen").replace("Mrd.", "Milliarden")
    text = text.replace("%", " Prozent").replace("€", " Euro").replace("$", " Dollar")
    text = re.sub(r"(?<![\w])[−–-](?=\d)", "minus ", text)
    text = re.sub(r"\+(?=\d)", "plus ", text)
    text = _preise(text)
    text = re.sub(r"\d[\d.]*(?:,\d+)?", lambda m: _de_number(m.group(0).rstrip(".")) + ("." if m.group(0).endswith(".") else ""), text)
    return re.sub(r"\s+", " ", text).strip()


class Piper:
    def __init__(self, voice, voices_dir, speed=1.05):
        from piper_tts import PiperVoice
        from piper_tts.config import SynthesisConfig
        model = os.path.join(voices_dir, voice + ".onnx")
        if not os.path.exists(model):
            os.makedirs(voices_dir, exist_ok=True)
            subprocess.check_call([sys.executable, "-m", "piper_tts.download_voices", voice,
                                   "--download-dir", voices_dir])
        self.voice = PiperVoice.load(model)
        # gleichmaessiger: weniger Zufall in Betonung und Sprechtempo
        self.cfg = SynthesisConfig(length_scale=1.0 / speed, noise_scale=0.45, noise_w_scale=0.55,
                                   sentence_silence=0.12)

    def say(self, text, path):
        with wave.open(path, "wb") as wf:
            t = aussprache.ersetzen(sprechtext(text), lambda ipa, stimme: f"[[{stimme}]]", NAMEN_EXTRA)
            self.voice.synthesize_wav(t, wf, syn_config=self.cfg)


class Chatterbox:
    def __init__(self, ref):
        if not ref or not os.path.exists(ref):
            raise RuntimeError("chatterbox braucht VOICE_REF (Pfad zu deiner Sprachprobe)")
        import torchaudio
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        self.ta, self.ref = torchaudio, ref
        self.model = ChatterboxMultilingualTTS.from_pretrained(device="cpu")

    def say(self, text, path):
        wav = self.model.generate(text, language_id="de", audio_prompt_path=self.ref)
        self.ta.save(path, wav, self.model.sr)


class Azure:
    """Microsoft-Neural-Stimme ueber Azure Speech (offiziell, Gratiskontingent 500.000 Zeichen/Monat).
    Braucht AZURE_SPEECH_KEY und AZURE_SPEECH_REGION (GitHub Secrets)."""

    def __init__(self, voice, rate):
        self.key = os.environ.get("AZURE_SPEECH_KEY", "").strip()
        self.region = os.environ.get("AZURE_SPEECH_REGION", "westeurope").strip()
        if not self.key:
            raise RuntimeError("TTS_ENGINE=azure braucht das Secret AZURE_SPEECH_KEY")
        self.voice, self.rate = voice, rate

    def say(self, text, path):
        import html
        import urllib.request
        ssml = ("<speak version='1.0' xml:lang='de-DE' xmlns:mstts='https://www.w3.org/2001/mstts'>"
                f"<voice name='{self.voice}'><mstts:silence type='Sentenceboundary' value='150ms'/>"
                f"<prosody rate='{self.rate}'>{html.escape(sprechtext(text))}</prosody></voice></speak>")
        req = urllib.request.Request(
            f"https://{self.region}.tts.speech.microsoft.com/cognitiveservices/v1", data=ssml.encode(),
            headers={"Ocp-Apim-Subscription-Key": self.key, "Content-Type": "application/ssml+xml",
                     "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm", "User-Agent": "aktien-reels"})
        with urllib.request.urlopen(req, timeout=60) as r, open(path, "wb") as f:
            f.write(r.read())


def chirp_input(text, ipa=None):
    """Eingabe fuer Chirp 3 HD: kurze Pause nach einer Frage, wenn danach noch etwas kommt (die Frage klingt dann
    fragender), dazu eigene Aussprache: Namen wie in der Landessprache (engine/aussprache.py) und
    assets/aussprache_ipa.json. ipa {Wort: IPA} ersetzt beides (nur fuer Proben)."""
    markup = re.sub(r"\?\s+(?=\S)", "? [pause short] ", text) if os.environ.get("GOOGLE_FRAGEPAUSE", "1") == "1" else text
    inp = {"markup": markup} if "[pause" in markup else {"text": markup}
    d = ipa
    if d is None:
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "aussprache_ipa.json")
        d = {wort: stimme for _, _, wort, _, stimme in aussprache.treffer(markup, NAMEN_EXTRA)}
        if os.path.exists(path):
            d.update((k, v) for k, v in json.load(open(path, encoding="utf-8")).items() if not k.startswith("_"))
    hits = [{"phrase": k, "phonetic_encoding": "PHONETIC_ENCODING_IPA", "pronunciation": v}
            for k, v in d.items() if re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", markup)]
    if hits:
        inp["custom_pronunciations"] = {"pronunciations": hits}
    return inp


def ohne_abgelehnte(inp, meldung):
    """Google lehnt den ganzen Satz ab, wenn es eine Lautschrift nicht versteht. Nimmt die genannten Namen heraus
    (sonst alle), damit das Reel mit derselben Stimme weiterlaeuft. False, wenn es nicht daran lag."""
    m = re.search(r"pronunciation phrases are invalid: (.*?)\. Please", meldung, re.S)
    liste = (inp.get("custom_pronunciations") or {}).get("pronunciations")
    if not m or not liste:
        return False
    namen = {n.strip() for n in m.group(1).split(",")}
    rest = [h for h in liste if h["phrase"] not in namen]
    print(f"Warnung: Lautschrift abgelehnt, spreche ohne sie: {m.group(1)}", flush=True)
    if rest and len(rest) < len(liste):
        inp["custom_pronunciations"]["pronunciations"] = rest
    else:
        inp.pop("custom_pronunciations")
    return True


class Google:
    """Google Cloud Text-to-Speech, Chirp-3-HD-Stimmen (Gratiskontingent 1 Mio. Zeichen/Monat).
    Braucht GOOGLE_TTS_KEY (GitHub Secret)."""

    def __init__(self, voice, rate=1.1, model="", prompt=""):
        self.key = os.environ.get("GOOGLE_TTS_KEY", "").strip()
        if not self.key:
            raise RuntimeError("TTS_ENGINE=google braucht das Secret GOOGLE_TTS_KEY")
        # model leer = Chirp 3 HD (voice z. B. de-DE-Chirp3-HD-Charon).
        # model z. B. gemini-2.5-flash-tts = Gemini-TTS (voice z. B. Charon, prompt = Sprechanweisung).
        self.voice, self.rate, self.model, self.prompt = voice, float(rate), model, prompt
        self.ipa = None  # feste Aussprache {Wort: IPA} statt der Wörterbücher (nur für Proben)

    def say(self, text, path):
        import base64
        import urllib.error
        import urllib.request
        if self.model:
            lang = os.environ.get("GOOGLE_LANG", "de-DE")
            body = {"input": {"text": sprechtext(text)},
                    "voice": {"languageCode": lang, "name": self.voice, "model_name": self.model},
                    "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": SR}}
            if self.prompt:
                body["input"]["prompt"] = self.prompt
            if self.rate != 1.0:
                body["audioConfig"]["speakingRate"] = self.rate
        else:
            body = {"input": chirp_input(sprechtext(text), self.ipa),
                    "voice": {"languageCode": "-".join(self.voice.split("-")[:2]), "name": self.voice},
                    "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": SR, "speakingRate": self.rate}}
        import time
        versuch = 0
        while True:
            req = urllib.request.Request("https://texttospeech.googleapis.com/v1/text:synthesize",
                                         data=json.dumps(body).encode(),
                                         headers={"X-Goog-Api-Key": self.key, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    audio = base64.b64decode(json.loads(r.read())["audioContent"])
                break
            except urllib.error.HTTPError as e:
                meldung = e.read().decode(errors="replace")
                if e.code == 400 and self.ipa is None and ohne_abgelehnte(body["input"], meldung):
                    continue
                if e.code < 500 and e.code != 429 or versuch == 2:
                    raise RuntimeError(f"Google TTS {e.code}: {meldung[:300]}") from None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                if versuch == 2:
                    raise RuntimeError(f"Google TTS nicht erreichbar: {e}") from None
            versuch += 1
            time.sleep(3 * versuch)
        # Kein De-Esser: damit lispelte die Stimme (Ivan 22.12.). Optionaler Filter nur per GOOGLE_FILTER.
        filt = os.environ.get("GOOGLE_FILTER", "")
        if not filt:
            with open(path, "wb") as f:
                f.write(audio)
            return
        raw = path + ".roh.wav"
        with open(raw, "wb") as f:
            f.write(audio)
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af", filt, path])
        os.remove(raw)


class ElevenLabs:
    """ElevenLabs (Ivans Wahl 28.12.: Stimme Jessica, Modell eleven_v4). Braucht das Secret ELEVENLABS_API_KEY.
    Spricht das ganze Skript in einem Aufruf (Text to Dialogue, ein Eintrag pro Beat, gleiche Stimme):
    natuerlicher Spannungsbogen, und die Zeitmarken je Beat kommen exakt von ElevenLabs."""
    API = "https://api.elevenlabs.io"

    def __init__(self, voice, model="eleven_v4", stability=0.4):
        self.key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        if not self.key:
            raise RuntimeError("ElevenLabs braucht das Secret ELEVENLABS_API_KEY")
        self.voice, self.model, self.stability = voice, model, float(stability)
        self.voice_id = None

    def _req(self, method, path, body=None):
        import urllib.error
        import urllib.request
        req = urllib.request.Request(self.API + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"xi-api-key": self.key, "Content-Type": "application/json"})
        import time
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    return json.loads(r.read())
            except urllib.error.HTTPError as e:
                msg = f"ElevenLabs {e.code}: {e.read().decode(errors='replace')[:300]}"
                if e.code < 500 and e.code != 429 or attempt == 2:
                    raise RuntimeError(msg) from None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                if attempt == 2:
                    raise RuntimeError(f"ElevenLabs nicht erreichbar: {e}") from None
            time.sleep(4 * (attempt + 1))

    def _id(self):
        """voice ist eine ID (20 Zeichen) oder ein Name wie 'Jessica'."""
        if self.voice_id:
            return self.voice_id
        if re.fullmatch(r"[A-Za-z0-9]{20}", self.voice):
            self.voice_id = self.voice
        else:
            import urllib.parse
            r = self._req("GET", "/v2/voices?page_size=50&search=" + urllib.parse.quote(self.voice))
            treffer = [v for v in r.get("voices", []) if v.get("name", "").lower().startswith(self.voice.lower())]
            if not treffer:
                raise RuntimeError(f"ElevenLabs-Stimme '{self.voice}' nicht gefunden")
            self.voice_id = treffer[0]["voice_id"]
        return self.voice_id

    def _dialog(self, texts, mp3):
        import base64
        # v4 liest Lautschrift zwischen Schraegstrichen direkt, hier in den Lauten der Landessprache
        texts = [aussprache.ersetzen(t, lambda ipa, stimme: f"/{ipa}/", NAMEN_EXTRA) for t in texts]
        body = {"inputs": [{"text": t, "voice_id": self._id()} for t in texts], "model_id": self.model,
                "language_code": "de", "settings": {"stability": self.stability}}
        r = self._req("POST", "/v1/text-to-dialogue/with-timestamps?output_format=mp3_44100_128", body)
        with open(mp3, "wb") as f:
            f.write(base64.b64decode(r["audio_base64"]))
        return r.get("voice_segments") or []

    def say(self, text, path):
        mp3 = path + ".mp3"
        self._dialog([sprechtext(text)], mp3)
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, path])
        os.remove(mp3)

    def synth_skript(self, spec, out_dir):
        """Ganzes Skript am Stueck; Beat-Grenzen aus voice_segments (dialogue_input_index)."""
        import numpy as np
        os.makedirs(out_dir, exist_ok=True)
        texts = [sprechtext(b["say"]) for sc in spec["scenes"] for b in sc["beats"]]
        if sum(len(t) for t in texts) > 1900:
            raise RuntimeError("Skript zu lang fuer einen ElevenLabs-Aufruf")
        mp3 = os.path.join(out_dir, "eleven.mp3")
        segs = self._dialog(texts, mp3)
        norm = os.path.join(out_dir, "eleven.wav")
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3,
                               "-ar", str(SR), "-ac", "1", "-sample_fmt", "s16", norm])
        with wave.open(norm) as r:
            x = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16)
        os.remove(mp3)
        os.remove(norm)
        start, ende = {}, {}
        for s in segs:
            i = s.get("dialogue_input_index")
            if i is None:
                continue
            start[i] = min(start.get(i, 1e9), s["start_time_seconds"])
            ende[i] = max(ende.get(i, 0), s["end_time_seconds"])
        if sorted(start) != list(range(len(texts))):
            raise RuntimeError(f"ElevenLabs: Zeitmarken fehlen ({len(start)} von {len(texts)} Beats)")
        total = len(x) / SR
        cuts = [0.0] + [(ende[i] + start[i + 1]) / 2 for i in range(len(texts) - 1)] + [total]
        if any(b <= a for a, b in zip(cuts, cuts[1:])):
            raise RuntimeError("ElevenLabs: Zeitmarken nicht aufsteigend")
        voice_wav = os.path.join(out_dir, "voice.wav")
        with wave.open(voice_wav, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(SR)
            out.writeframes(x.tobytes())
        durs = [b - a for a, b in zip(cuts, cuts[1:])]
        dur_path = os.path.join(out_dir, "durations.json")
        json.dump([round(d, 4) for d in durs], open(dur_path, "w"))
        return voice_wav, dur_path


class Silence:
    def say(self, text, path):
        n = int(SR * (len(text.split()) / 2.9 + 0.2))
        with wave.open(path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SR)
            wf.writeframes(b"\0\0" * n)


def make_engine(name, voice="de_DE-thorsten-high", voices_dir="voices", ref=None):
    if name == "piper":
        eng = Piper(voice, voices_dir, speed=float(os.environ.get("PIPER_SPEED", "1.18")))
        # Betonung: hoeher = lebendiger (Piper-Standard 0.667 / 0.8)
        eng.cfg.noise_scale = float(os.environ.get("PIPER_NOISE", "0.45"))
        eng.cfg.noise_w_scale = float(os.environ.get("PIPER_NOISE_W", "0.55"))
        return eng
    if name == "google":
        try:
            eng = Google(os.environ.get("GOOGLE_VOICE", "de-DE-Chirp3-HD-Charon"), os.environ.get("GOOGLE_RATE", "1.15"),
                         os.environ.get("GOOGLE_MODEL", ""), os.environ.get("GOOGLE_PROMPT", ""))
        except RuntimeError as e:
            print(f"Warnung: {e}. Ersatzstimme Piper.", flush=True)
            return make_engine("piper", voice, voices_dir)
        # Faellt Google aus, wird das ganze Reel mit Piper gesprochen (nie gemischte Stimmen).
        eng.fallback = lambda: make_engine("piper", voice, voices_dir)
        return eng
    if name == "elevenlabs":
        try:
            eng = ElevenLabs(os.environ.get("ELEVEN_VOICE", "Jessica"), os.environ.get("ELEVEN_MODEL", "eleven_v4"),
                             os.environ.get("ELEVEN_STABILITY", "0.4"))
        except RuntimeError as e:
            print(f"Warnung: {e}. Ersatzstimme Google.", flush=True)
            return make_engine("google", voice, voices_dir)
        # Faellt ElevenLabs aus (Guthaben leer, Stoerung), spricht Google Charon das ganze Reel.
        eng.fallback = lambda: make_engine("google", voice, voices_dir)
        return eng
    if name == "azure":
        return Azure(os.environ.get("AZURE_VOICE", "de-DE-ConradNeural"), os.environ.get("AZURE_RATE", "+15%"))
    if name == "chatterbox":
        return Chatterbox(ref)
    if name == "silence":
        return Silence()
    raise ValueError(f"unbekannte Stimme: {name}")


def synth(spec, out_dir, engine):
    """Gibt (Pfad zu voice.wav, Pfad zu durations.json) zurueck.
    Hat die Stimme einen Ersatz (fallback) und schlaegt sie fehl, wird alles mit dem Ersatz neu gesprochen."""
    global STIMME, NAMEN_EXTRA
    NAMEN_EXTRA = spec.get("aussprache") or {}
    fallback = getattr(engine, "fallback", None)
    STIMME = type(engine).__name__
    if fallback is None:
        return _synth(spec, out_dir, engine)
    try:
        return _synth(spec, out_dir, engine)
    except Exception as e:  # noqa: BLE001
        print(f"Warnung: Stimme fehlgeschlagen ({str(e)[:200]}). Ganzes Reel mit Ersatzstimme.", flush=True)
        return synth(spec, out_dir, fallback())


def _pausen(x, sr):
    """Stille Stellen in einem Mono-Signal (int16-Array): Liste (Mitte s, Laenge s)."""
    import numpy as np
    hop = int(sr * 0.01)
    n = len(x) // hop
    rms = np.sqrt((x[:n * hop].astype(np.float32).reshape(n, hop) ** 2).mean(1))
    still = rms < max(rms.max() * 0.04, 1.0)
    out, start = [], None
    for i, s in enumerate(list(still) + [False]):
        if s and start is None:
            start = i
        elif not s and start is not None:
            if i - start >= 8:  # mindestens 80 ms
                out.append(((start + i) / 2 * 0.01, (i - start) * 0.01))
            start = None
    return out


def _schnitte(texts, pausen, total):
    """Ordnet jeder Grenze zwischen zwei Beats eine Pause zu (monoton, nah an der erwarteten Stelle
    nach Textanteil, lange Pausen bevorzugt). Gibt Schnittzeiten zurueck."""
    # Alle Satzenden ausrichten (nicht nur Beat-Grenzen): mehr Ankerpunkte, genauer.
    saetze, grenze = [], []
    for bi, t in enumerate(texts):
        teile = [s for s in re.split(r"(?<=[.!?])\s+", t) if s]
        for si, s in enumerate(teile):
            saetze.append(len(sprechtext(s)))
            grenze.append(si == len(teile) - 1 and bi < len(texts) - 1)
    cum, s = [], 0
    for L in saetze[:-1]:
        s += L
        cum.append(total * s / sum(saetze))
    k, m = len(cum), len(pausen)
    if k == 0:
        return []
    if m < k:
        raise RuntimeError("zu wenige Pausen zum Schneiden")
    INF = float("inf")
    cost = [[INF] * (m + 1) for _ in range(k + 1)]
    back = [[0] * (m + 1) for _ in range(k + 1)]
    for j in range(m + 1):
        cost[0][j] = 0.0
    for i in range(1, k + 1):
        for j in range(i, m + 1):
            # Grenze i auf Pause j-1, oder Pause j-1 nicht benutzt
            take = cost[i - 1][j - 1] + abs(pausen[j - 1][0] - cum[i - 1]) - 1.0 * pausen[j - 1][1]
            skip = cost[i][j - 1]
            if take <= skip:
                cost[i][j], back[i][j] = take, 1
            else:
                cost[i][j], back[i][j] = skip, 0
    res, i, j = [], k, m
    while i > 0:
        if back[i][j]:
            res.append(pausen[j - 1][0])
            i -= 1
        j -= 1
    res = res[::-1]
    return [t for t, g in zip(res, grenze) if g]


def _takt():
    """GOOGLE_TAKT (z. B. 1.18): Stimme spricht im natuerlichen Tempo, danach lange Pausen kuerzen
    und gleichmaessig beschleunigen (Ivan 25.12.: Takt). Leer = aus."""
    try:
        return float(os.environ.get("GOOGLE_TAKT", "") or 0)
    except ValueError:
        return 0


def _takt_filter():
    return ["-af", f"atempo={_takt()}"] if _takt() else []


def _pausen_kuerzen(x, max_s):
    """Kuerzt stille Stellen laenger als max_s auf max_s."""
    import numpy as np
    hop = int(SR * 0.01)
    n = len(x) // hop
    if n == 0:
        return x
    rms = np.sqrt((x[:n * hop].astype(np.float32).reshape(n, hop) ** 2).mean(1))
    still = rms < max(rms.max() * 0.03, 1.0)
    keep, run = np.ones(n, bool), 0
    for i, s in enumerate(still):
        run = run + 1 if s else 0
        if run > max_s * 100:
            keep[i] = False
    return np.concatenate([x[:n * hop].reshape(n, hop)[keep].ravel(), x[n * hop:]])


def _synth_am_stueck(spec, out_dir, engine, modus):
    """Spricht den ganzen Text (modus "skript") oder jede Szene (modus "szene") in einem Aufruf,
    fuer natuerlichen Rhythmus, und schneidet danach an den Pausen in Beats."""
    import numpy as np
    os.makedirs(out_dir, exist_ok=True)
    scenes = [[b["say"] for b in sc["beats"]] for sc in spec["scenes"]]
    gruppen = [sum(scenes, [])] if modus == "skript" else scenes
    voice_wav = os.path.join(out_dir, "voice.wav")
    gap = np.zeros(int(SR * GAP), dtype=np.int16)
    teile, durs = [], []
    for gi, texts in enumerate(gruppen):
        raw = os.path.join(out_dir, f"g{gi:03d}_raw.wav")
        norm = os.path.join(out_dir, f"g{gi:03d}.wav")
        engine.say(" ".join(texts), raw)
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", raw] + _takt_filter() +
                              ["-ar", str(SR), "-ac", "1", "-sample_fmt", "s16", norm])
        with wave.open(norm) as r:
            x = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16)
        if _takt():
            x = _pausen_kuerzen(x, 0.25 / _takt())
        os.remove(raw)
        os.remove(norm)
        cuts = [0] + [int(t * SR) for t in _schnitte(texts, _pausen(x, SR), len(x) / SR)] + [len(x)]
        anteil = [len(sprechtext(t)) / max(1, sum(len(sprechtext(u)) for u in texts)) for t in texts]
        for (a, b), p in zip(zip(cuts, cuts[1:]), anteil):
            ist = (b - a) / len(x)
            if len(texts) > 1 and not (0.5 * p - 0.03 <= ist <= 1.6 * p + 0.05):
                raise RuntimeError("Pausen passen nicht zum Text")
        for a, b in zip(cuts, cuts[1:]):
            teile.append(x[a:b])
            durs.append((b - a) / SR)
        if modus == "szene":
            teile.append(gap)
            durs[-1] += GAP
    with wave.open(voice_wav, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SR)
        out.writeframes(np.concatenate(teile).tobytes())
    dur_path = os.path.join(out_dir, "durations.json")
    json.dump([round(d, 4) for d in durs], open(dur_path, "w"))
    return voice_wav, dur_path


def _synth(spec, out_dir, engine):
    if isinstance(engine, ElevenLabs):
        return engine.synth_skript(spec, out_dir)
    modus = os.environ.get("GOOGLE_AM_STUECK", "") if isinstance(engine, Google) else ""
    if modus in ("skript", "szene"):
        try:
            return _synth_am_stueck(spec, out_dir, engine, modus)
        except RuntimeError as e:
            if "Pausen" not in str(e):
                raise
            print(f"Warnung: {e}, spreche Satz fuer Satz.", flush=True)
    os.makedirs(out_dir, exist_ok=True)
    texts = [b["say"] for sc in spec["scenes"] for b in sc["beats"]]
    voice_wav = os.path.join(out_dir, "voice.wav")
    gap = b"\0\0" * int(SR * GAP)
    durs = []
    with wave.open(voice_wav, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SR)
        for i, t in enumerate(texts):
            raw = os.path.join(out_dir, f"b{i:03d}_raw.wav")
            norm = os.path.join(out_dir, f"b{i:03d}.wav")
            engine.say(t, raw)
            subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", raw] +
                                  (_takt_filter() if isinstance(engine, Google) else []) +
                                  ["-ar", str(SR), "-ac", "1", "-sample_fmt", "s16", norm])
            with wave.open(norm) as r:
                n = r.getnframes()
                out.writeframes(r.readframes(n) + gap)
            durs.append(n / SR + GAP)
            os.remove(raw)
            os.remove(norm)
    dur_path = os.path.join(out_dir, "durations.json")
    json.dump([round(d, 4) for d in durs], open(dur_path, "w"))
    return voice_wav, dur_path
