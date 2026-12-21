#!/usr/bin/env python3
"""Upload-Test fuer Instagram (Facebook Login): legt Container an und laedt das Video hoch,
in mehreren Varianten. Veroeffentlicht NICHTS (kein media_publish). Container verfallen nach 24 h.

  python3 engine/uploadtest.py <video.mp4> <bericht.txt>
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

IG, TOK = env("IG_USER_ID"), env("IG_ACCESS_TOKEN")
VER = env("GRAPH_VERSION", "v25.0")
HOST = "https://graph.facebook.com"
OUT = []


def log(s):
    s = str(s)
    for secret in (TOK, IG):
        if secret:
            s = s.replace(secret, "***")
    print(s, flush=True)
    OUT.append(s)


def req(method, url, data=None, headers=None, body=None, timeout=300):
    h = dict(headers or {})
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    r = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, (resp.read() or b"{}").decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:600]


def container():
    params = {"media_type": "REELS", "caption": "Upload-Test (wird nicht veroeffentlicht)",
              "upload_type": "resumable", "share_to_feed": "true"}
    code, txt = req("POST", f"{HOST}/{VER}/{IG}/media", params, {"Authorization": f"Bearer {TOK}"})
    log(f"  Container anlegen -> {code}")
    if code != 200:
        log(f"  {txt}")
        return None, None
    c = json.loads(txt)
    uri = c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{VER}/{c['id']}"
    log(f"  uri: {uri.replace(c['id'], '<container>')}")
    return c["id"], uri


def status(cid, wait=180):
    t0 = time.time()
    while True:
        code, txt = req("GET", f"{HOST}/{VER}/{cid}?fields=status_code,status,video_status",
                        headers={"Authorization": f"Bearer {TOK}"})
        try:
            st = json.loads(txt)
        except ValueError:
            st = {"raw": txt}
        sc = st.get("status_code")
        if sc in ("FINISHED", "ERROR", "EXPIRED") or time.time() - t0 > wait:
            log(f"  Status nach {int(time.time()-t0)} s: {json.dumps(st)[:500]}")
            return sc
        time.sleep(10)


def main():
    video, bericht = sys.argv[1], sys.argv[2]
    size = os.path.getsize(video)
    log(f"Video: {size} Bytes")
    log(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_name,profile,width,height,pix_fmt,r_frame_rate,sample_rate,channels,bit_rate"
                        ":format=duration,format_name", "-of", "compact", video],
                       capture_output=True, text=True).stdout.strip())
    code, txt = req("GET", f"{HOST}/{VER}/me/permissions", headers={"Authorization": f"Bearer {TOK}"})
    try:
        perms = [p["permission"] for p in json.loads(txt).get("data", []) if p.get("status") == "granted"]
        log(f"Rechte (granted): {', '.join(sorted(perms))}")
    except ValueError:
        log(f"Rechte: {code} {txt[:300]}")
    fixed = os.path.splitext(video)[0] + "_48k.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", fixed], check=True)
    full = os.path.splitext(video)[0] + "_neu.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "21", "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p", "-r", "30", "-g", "60",
                    "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", full], check=True)
    for path in (video, fixed, full):
        log(f"{os.path.basename(path)}: " + subprocess.run(["ffprobe", "-v", "error", "-show_entries",
            "stream=codec_name,profile,level,width,height,pix_fmt,r_frame_rate,sample_rate,channels,bit_rate,codec_tag_string"
            ":format=duration,bit_rate", "-of", "compact", path], capture_output=True, text=True).stdout.strip().replace("\n", " | "))
    with open(video, "rb") as f:
        data_orig = f.read()

    def v_urllib(path, uri):
        with open(path, "rb") as f:
            data = f.read()
        return req("POST", uri, headers={"Authorization": f"OAuth {TOK}", "offset": "0",
                                         "file_size": str(len(data))}, body=data)

    def v_curl(path, uri):
        size = os.path.getsize(path)
        p = subprocess.run(["curl", "-sS", "-X", "POST", uri, "-H", f"Authorization: OAuth {TOK}",
                            "-H", "offset: 0", "-H", f"file_size: {size}",
                            "--data-binary", f"@{path}", "-w", "\nHTTP %{http_code}"],
                           capture_output=True, text=True, timeout=600)
        out = (p.stdout + p.stderr).strip()
        last = out.rsplit("HTTP ", 1)
        return (int(last[1]) if len(last) == 2 and last[1].isdigit() else 0), last[0]

    ergebnis = {}
    for name, path, fn in (("A Original urllib", video, v_urllib), ("A2 Original urllib nochmal", video, v_urllib),
                           ("C Original curl", video, v_curl), ("D Ton neu kodiert curl", fixed, v_curl),
                           ("G komplett neu kodiert urllib", full, v_urllib)):
        log(f"\n== Variante {name}")
        cid, uri = container()
        if not cid:
            ergebnis[name] = "kein Container"
            continue
        code, txt = fn(path, uri)
        log(f"  Upload -> {code}: {txt[:300]}")
        ergebnis[name] = f"Upload {code}"
        if code == 200:
            ergebnis[name] += f", Verarbeitung {status(cid, wait=90)}"
    log("\nErgebnis: " + json.dumps(ergebnis, ensure_ascii=False))
    log("Nichts veroeffentlicht.")
    with open(bericht, "w", encoding="utf-8") as f:
        f.write("\n".join(OUT) + "\n")


if __name__ == "__main__":
    main()
