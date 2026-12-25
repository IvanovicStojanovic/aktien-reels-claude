#!/usr/bin/env python3
"""Reel ueber die offizielle Instagram-Schnittstelle posten.

Umgebung (GitHub Secrets/Variablen):
  IG_USER_ID, IG_ACCESS_TOKEN    Pflicht
  IG_LOGIN_TYPE=facebook         Standard: Facebook Login, Video wird direkt hochgeladen
  IG_LOGIN_TYPE=instagram        ohne Facebook-Seite; braucht VIDEO_URL (oeffentliche Adresse des Videos)
  GRAPH_VERSION=v25.0            API-Version
  IG_AI_LABEL=1                  Reel als KI-erstellt kennzeichnen

  python3 engine/post_instagram.py out/<id>/reel.mp4 out/<id>/caption.txt [--dry-run]
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from graph import env  # noqa: E402


def _req(method, url, data=None, headers=None, body=None, timeout=120):
    h = dict(headers or {})
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {url.split('?')[0]} -> {e.code}: "
                           f"{e.read().decode(errors='replace')[:400]}") from None


def instagram_ton(video):
    """Instagram lehnt Ton ueber 48 kHz beim Upload ab ("Request processing failed").
    Bei Bedarf nur die Tonspur neu kodieren, das Bild bleibt unveraendert."""
    try:
        sr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                             "stream=sample_rate", "-of", "default=nw=1:nk=1", video],
                            capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        print("Hinweis: ffprobe fehlt, Tonspur ungeprueft")
        return video
    if not sr or int(sr) <= 48000:
        return video
    fixed = os.path.splitext(video)[0] + "_ig.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", fixed], check=True)
    print(f"Tonspur von {sr} Hz auf 48000 Hz umgewandelt")
    return fixed


def post_reel(video, caption, dry=False, thumb_ms=None, cover_url=None):
    """Postet das Reel. Lehnt Instagram das eigene Titelbild ab, geht es mit dem Standbild aus dem Video weiter."""
    if not cover_url:
        return _post_reel(video, caption, dry, thumb_ms)
    try:
        return _post_reel(video, caption, dry, thumb_ms, cover_url)
    except NochNichtGepostet as e:
        print(f"Mit eigenem Titelbild abgelehnt, zweiter Versuch ohne: {e}")
        return _post_reel(video, caption, dry, thumb_ms)


class NochNichtGepostet(RuntimeError):
    """Fehler vor dem Veröffentlichen: ein neuer Versuch kann nicht doppelt posten."""


def _post_reel(video, caption, dry=False, thumb_ms=None, cover_url=None):
    try:
        cid, veroeffentlichen = _vorbereiten(video, caption, dry, thumb_ms, cover_url)
    except Exception as e:  # noqa: BLE001 - auch Zeitüberschreitungen: Hier ist noch nichts veröffentlicht
        raise NochNichtGepostet(str(e)) from None
    return veroeffentlichen(cid)


def _vorbereiten(video, caption, dry, thumb_ms, cover_url):
    ig, tok = env("IG_USER_ID"), env("IG_ACCESS_TOKEN")
    mode = env("IG_LOGIN_TYPE", "facebook")
    ver = env("GRAPH_VERSION", "v25.0")
    host = "https://graph.facebook.com" if mode == "facebook" else "https://graph.instagram.com"
    params = {"media_type": "REELS", "caption": caption, "share_to_feed": "true"}
    if thumb_ms:  # Cover: Bild an dieser Stelle (Millisekunden)
        params["thumb_offset"] = str(int(thumb_ms))
    if cover_url:  # hat Vorrang vor thumb_offset; Instagram holt das Bild selbst ab
        params["cover_url"] = cover_url
    if os.environ.get("IG_AI_LABEL", "1") == "1":
        params["is_ai_generated"] = "true"
    if mode == "facebook":
        params["upload_type"] = "resumable"
    else:
        params["video_url"] = os.environ.get("VIDEO_URL", "")

    if dry:
        print(f"[Trockenlauf] POST {host}/{ver}/<IG_USER_ID>/media {sorted(params)}")
        print(f"[Trockenlauf] Upload {os.path.getsize(video)} Bytes, Status abfragen, media_publish")
        return None, lambda _: "trockenlauf"
    if not ig or not tok:
        raise RuntimeError("IG_USER_ID oder IG_ACCESS_TOKEN fehlt (GitHub Secrets)")
    if mode != "facebook" and not params["video_url"]:
        raise RuntimeError("IG_LOGIN_TYPE=instagram braucht VIDEO_URL")

    auth = {"Authorization": f"Bearer {tok}"}

    def container(p):
        try:
            return _req("POST", f"{host}/{ver}/{ig}/media", p, auth)
        except RuntimeError as e:
            if "is_ai_generated" not in str(e):
                raise
            p.pop("is_ai_generated")  # aeltere API ohne KI-Kennzeichnung
            return _req("POST", f"{host}/{ver}/{ig}/media", p, auth)

    if mode == "facebook":
        video = instagram_ton(video)
        with open(video, "rb") as f:
            data = f.read()
        fehler = []
        cid = None
        # Der Upload-Server von Meta lehnt manchmal ohne erkennbaren Grund ab ("Request processing failed").
        # Deshalb: zweimal mit neuem Container versuchen, danach ueber eine oeffentliche Adresse (VIDEO_URL).
        for versuch in range(2):
            c = container(dict(params))
            up = c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{ver}/{c['id']}"
            try:
                _req("POST", up, headers={"Authorization": f"OAuth {tok}", "offset": "0",
                                          "file_size": str(len(data))}, body=data, timeout=600)
                cid = c["id"]
                break
            except RuntimeError as e:
                fehler.append(str(e))
                print(f"Upload-Versuch {versuch + 1} abgelehnt: {e}")
                time.sleep(20)
        if cid is None:
            url = os.environ.get("VIDEO_URL", "")
            if not url:
                raise RuntimeError("Upload abgelehnt, keine VIDEO_URL als Ersatz: " + " | ".join(fehler))
            print("Ersatzweg: Instagram holt das Video selbst ab (VIDEO_URL)")
            p = {k: v for k, v in params.items() if k != "upload_type"}
            p["video_url"] = url
            cid = container(p)["id"]
    else:
        cid = container(params)["id"]

    for _ in range(60):  # bis zu 10 Minuten Verarbeitung
        st = _req("GET", f"{host}/{ver}/{cid}?fields=status_code,status", headers=auth)
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram-Verarbeitung fehlgeschlagen: {st}")
        time.sleep(10)
    else:
        raise RuntimeError("Instagram-Verarbeitung dauert zu lange")

    return cid, lambda c: _req("POST", f"{host}/{ver}/{ig}/media_publish", {"creation_id": c}, auth)["id"]


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    cap = open(args[1], encoding="utf-8").read()
    print(post_reel(args[0], cap, dry="--dry-run" in sys.argv))
