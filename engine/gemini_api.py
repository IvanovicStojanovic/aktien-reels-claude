#!/usr/bin/env python3
# Lauf 3 (GEMINI_API_KEY)
"""Gemini-API-Sprachausgabe (AI-Studio-Schluessel GEMINI_API_KEY, generativelanguage.googleapis.com).
Probiert generateContent und die neuere Interactions-Schnittstelle, mehrere Modellnamen."""
import base64, json, os, urllib.error, urllib.request, wave

MODELLE = ["gemini-3.8-flash-tts", "gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"]
BASE = "https://generativelanguage.googleapis.com/v1beta"


def _post(url, body, key):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())


def _pcm_to_wav(pcm, path, sr=24000):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)


def sprich(text, stil, stimme, path, modelle=None):
    """Gibt das benutzte Modell und den Weg zurueck. Wirft RuntimeError mit allen Fehlern."""
    key = (os.environ.get("GEMINI_API_KEY", "") or os.environ.get("GOOGLE_TTS_KEY", "")).strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY fehlt")
    fehler = []
    for m in modelle or MODELLE:
        try:  # klassisch: generateContent, Stil als Anweisung vor dem Text
            r = _post(f"{BASE}/models/{m}:generateContent",
                      {"contents": [{"parts": [{"text": f"{stil}\n\n{text}"}]}],
                       "generationConfig": {"responseModalities": ["AUDIO"],
                                            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": stimme}}}}}, key)
            data = r["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
            _pcm_to_wav(base64.b64decode(data), path)
            return m, "generateContent"
        except urllib.error.HTTPError as e:
            fehler.append(f"{m} generateContent {e.code}: {e.read().decode(errors='replace')[:160]}")
        except (KeyError, IndexError) as e:
            fehler.append(f"{m} generateContent Antwort: {e}")
        try:  # neuer: Interactions
            r = _post(f"{BASE}/interactions",
                      {"model": m, "input": [{"type": "user_input", "content": [{"type": "text", "text": text,
                       "annotations": [{"type": "speech_metadata", "style": stil}]}]}],
                       "response_format": {"type": "audio"}, "generation_config": {"speech_config": [{"voice": stimme}]}}, key)
            for st in r.get("steps", []):
                for c in st.get("content", []):
                    if c.get("data"):
                        raw = base64.b64decode(c["data"])
                        if raw[:4] == b"RIFF":
                            open(path, "wb").write(raw)
                        else:
                            _pcm_to_wav(raw, path)
                        return m, "interactions"
            fehler.append(f"{m} interactions: keine Audiodaten")
        except urllib.error.HTTPError as e:
            fehler.append(f"{m} interactions {e.code}: {e.read().decode(errors='replace')[:160]}")
    raise RuntimeError(" | ".join(fehler))
