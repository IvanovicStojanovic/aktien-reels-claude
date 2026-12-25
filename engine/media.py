#!/usr/bin/env python3
"""Bildmaterial für Reels besorgen, bevor gerendert wird (braucht Internet, läuft in GitHub Actions).

  python3 engine/media.py spec.json ordner/      löst alle "media"-Angaben auf und schreibt
                                                  spec_media.json (Spec mit lokalen Dateien)

Arten (Feld "kind" in scene["media"]):
  screenshot  echte Seite der Quelle mit Markierung   {"url": ..., "mark": "Textstelle auf der Seite"}
  card        Schlagzeilen-Karte der Quelle            {"url": ..., "mark": optional}
  photo       freies Foto von Wikimedia Commons        {"commons": "File:....jpg"} oder {"query": "..."}
  film        freies Video von Commons, nur je Satz    beats[].film = {"vorrat": "berlin-mitte"} oder {"commons": "File:....webm", "ab": 90}
  chart       Kursverlauf (Yahoo Finance, Stooq)       {"symbol": "PUM.DE", "range": "1y", "label": "Puma-Aktie"}
  map         Karte mit hervorgehobenen Ländern        {"countries": ["UKR"], "focus": "UKR", "label": "Ukraine"}

Klappt ein Screenshot nicht (Cookie-Wand, Bezahlschranke, Bot-Sperre), wird eine Schlagzeilen-Karte
daraus. Klappt gar nichts, fällt "media" weg und die Szene wird als Textszene gerendert.
Fremde Bilder nur mit freier Lizenz (Commons: CC0, Public Domain, CC BY, CC BY-SA) und mit Bildnachweis.
"""
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (reels-renderer; +https://github.com) Python-urllib"
BROWSER_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
              "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1")
FREE = ("cc0", "public domain", "pd", "cc by", "cc-by", "cc by-sa", "cc-by-sa")
BLOCKED_WORDS = ("captcha", "access denied", "are you a robot", "bist du ein roboter", "unusual traffic",
                 "jetzt abonnieren", "nur für abonnenten", "subscribe to continue", "enable javascript")


LOG = []


def log(msg):
    LOG.append(msg)
    print(f"[media] {msg}", file=sys.stderr)


def fetch(url, timeout=25, ua=UA):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Language": "de-DE,de;q=0.9,en;q=0.5"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def domain(url):
    d = urllib.parse.urlparse(url).netloc.lower()
    return d[4:] if d.startswith("www.") else d


def favicon(url, out):
    """Seiten-Logo über Googles Favicon-Dienst (128 px)."""
    try:
        data = fetch(f"https://www.google.com/s2/favicons?domain={domain(url)}&sz=128")
        if len(data) > 200:
            open(out, "wb").write(data)
            return out
    except Exception as e:
        log(f"Favicon {domain(url)}: {e}")
    return None


# ----------------------------------------------------------------- Schlagzeilen-Karte
def _meta(page, *names):
    for n in names:
        m = re.search(r'<meta[^>]+(?:property|name)=["\']%s["\'][^>]*content=["\']([^"\']+)' % re.escape(n), page, re.I) \
            or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']%s["\']' % re.escape(n), page, re.I)
        if m:
            return html.unescape(m.group(1)).strip()
    return ""


def card(m, outdir, idx):
    url = m["url"]
    title = m.get("title", "")
    site = m.get("site", "")
    date = m.get("date", "")
    if not title:
        try:
            page = fetch(url, ua=BROWSER_UA).decode("utf-8", "replace")
            title = _meta(page, "og:title", "twitter:title")
            if not title:
                t = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
                title = html.unescape(re.sub(r"\s+", " ", t.group(1))).strip() if t else ""
            site = site or _meta(page, "og:site_name")
            date = date or _meta(page, "article:published_time", "og:updated_time")[:10]
        except Exception as e:
            log(f"Karte {url}: {e}")
    if not title:
        return None
    title = re.sub(r"\s*[|\-–]\s*[^|\-–]{2,40}$", "", title) if len(title) > 60 else title
    if re.match(r"\d{4}-\d{2}-\d{2}", date or ""):
        y, mo, d = date[:10].split("-")
        date = f"{d}.{mo}.{y}"
    return {"kind": "card", "url": url, "title": title[:180], "site": site or domain(url), "domain": domain(url),
            "date": date, "mark": m.get("mark", ""), "icon": favicon(url, os.path.join(outdir, f"m{idx}_icon.png"))}


# ----------------------------------------------------------------- Screenshot
CONSENT_JS = r"""
() => {
  const rx = /^(alle\s+)?(akzeptieren|zustimmen|annehmen|einverstanden|zulassen|erlauben)(\s+und\s+(weiter|schließen))?$|^(accept|agree|allow)(\s+all)?(\s+cookies)?$|^(ich\s+)?stimme\s+zu$|^ok(ay)?$|^verstanden$|^alles\s+akzeptieren$|^alle\s+cookies\s+akzeptieren$/i;
  let hit = 0;
  for (const b of document.querySelectorAll('button, a, [role=button], input[type=button], input[type=submit]')) {
    const t = (b.innerText || b.value || '').trim().replace(/\s+/g, ' ');
    if (t.length < 40 && rx.test(t)) { try { b.click(); hit++; } catch (e) {} }
  }
  return hit;
}
"""
CLEAN_JS = r"""
() => {
  const vw = innerWidth, vh = innerHeight;
  for (const el of document.querySelectorAll('body *')) {
    const s = getComputedStyle(el);
    if (s.position === 'fixed' || s.position === 'sticky') {
      const r = el.getBoundingClientRect();
      if (r.width * r.height > vw * vh * 0.12 || r.top > vh * 0.6 || /cookie|consent|banner|newsletter|paywall|overlay|modal/i.test(el.className + ' ' + el.id)) el.remove();
      else if (r.top < 5) el.style.position = 'absolute';
    }
  }
  for (const el of [document.documentElement, document.body]) { el.style.overflow = 'auto'; el.style.position = 'static'; }
  document.querySelectorAll('[class*=cookie],[id*=cookie],[class*=consent],[id*=consent],[id^=sp_message],[class*=cmp-]').forEach(e => e.remove());
}
"""
FIND_JS = r"""
(mark) => {
  const norm = s => (s || '').replace(/\s+/g, ' ').replace(/[\u2212\u2013]/g, '-').trim().toLowerCase();
  const want = norm(mark);
  let best = null;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const n = walker.currentNode;
    let el = n.parentElement;
    for (let k = 0; k < 4 && el; k++, el = el.parentElement) {
      if (norm(el.innerText).includes(want)) { if (!best || el.innerText.length < best.innerText.length) best = el; break; }
    }
  }
  if (!best) return null;
  best.scrollIntoView({block: 'center'});
  const vv = window.visualViewport, sc = vv ? vv.scale : 1, ol = vv ? vv.offsetLeft : 0, ot = vv ? vv.offsetTop : 0;
  const vis = r => [(r.left - ol) * sc, (r.top - ot) * sc, (r.right - ol) * sc, (r.bottom - ot) * sc];
  const rng = document.createRange();
  let rect = best.getBoundingClientRect();
  // genaue Textstelle, wenn sie in einem einzelnen Textknoten steht
  const w2 = document.createTreeWalker(best, NodeFilter.SHOW_TEXT);
  while (w2.nextNode()) {
    const t = w2.currentNode.textContent, i = norm(t).indexOf(want);
    if (i >= 0 && t.replace(/\s+/g, ' ').length === t.length) {
      rng.setStart(w2.currentNode, i); rng.setEnd(w2.currentNode, Math.min(t.length, i + mark.length));
      const rs = Array.from(rng.getClientRects()).map(vis);
      if (rs.length) return rs;
    }
  }
  return [vis(rect)];
}
"""


def screenshot(m, outdir, idx, browser):
    url, mark = m["url"], m.get("mark", "")
    ctx = browser.new_context(viewport={"width": 430, "height": 760}, device_scale_factor=2.5,
                              user_agent=BROWSER_UA, locale="de-DE", is_mobile=True, has_touch=True)
    page = ctx.new_page()
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2500)
        for fr in page.frames:
            try:
                fr.evaluate(CONSENT_JS)
            except Exception:
                pass
        page.wait_for_timeout(1200)
        page.evaluate(CLEAN_JS)
        page.wait_for_timeout(400)
        body = (page.evaluate("() => document.body.innerText") or "").lower()
        if len(body) < 300 or any(w in body[:3000] for w in BLOCKED_WORDS):
            log(f"Screenshot {domain(url)}: Seite gesperrt oder leer")
            return None
        rects = page.evaluate(FIND_JS, mark) if mark else None
        if mark and not rects:
            log(f"Screenshot {domain(url)}: Textstelle nicht gefunden: {mark[:60]}")
            return None
        if not mark:
            page.evaluate("() => scrollTo(0, 0)")
        page.wait_for_timeout(700)
        if mark:  # nach dem Nachladen nochmal messen
            rects = page.evaluate(FIND_JS, mark) or rects
        path = os.path.join(outdir, f"m{idx}_shot.png")
        page.screenshot(path=path)
        s = 2.5
        rects = [[round(v * s) for v in r] for r in (rects or [])]
        return {"kind": "screenshot", "url": url, "file": path, "marks": rects, "domain": domain(url),
                "icon": favicon(url, os.path.join(outdir, f"m{idx}_icon.png"))}
    except Exception as e:
        log(f"Screenshot {domain(url)}: {e}")
        return None
    finally:
        ctx.close()


# ----------------------------------------------------------------- Foto (Wikimedia Commons)
def _strip(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s or ""))).strip()


def photo(m, outdir, idx):
    api = "https://commons.wikimedia.org/w/api.php?"
    common = {"action": "query", "format": "json", "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime",
              "iiurlwidth": "3840"}  # volle Schärfe; bildfüllend braucht ein Querformat rund 2900 Pixel Breite
    import time
    queries = []
    if m.get("commons"):
        queries.append(dict(common, titles=m["commons"] if m["commons"].startswith("File:") else "File:" + m["commons"]))
    if m.get("wiki"):  # Hauptbild des Wikipedia-Artikels (Person, Firma, Ort); braucht keine Commons-Suche
        for lang in ("de", "en"):
            try:
                q = {"action": "query", "format": "json", "prop": "pageimages", "piprop": "name",
                     "titles": m["wiki"], "redirects": "1"}
                data = json.loads(fetch(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(q)))
                name = next((pg.get("pageimage") for pg in data.get("query", {}).get("pages", {}).values()
                             if pg.get("pageimage")), None)
                if name:
                    queries.append(dict(common, titles="File:" + name))
                    break
            except Exception as e:
                log(f"Wikipedia-Bild {lang} {m['wiki']}: {e}")
    if m.get("query"):
        words = m["query"].split()
        variants = [" ".join(words), " ".join(words[:2])] if len(words) > 2 else [" ".join(words)]
        queries += [dict(common, generator="search", gsrnamespace="6", gsrsearch=v + " filetype:bitmap", gsrlimit="15")
                    for v in variants]
    checked = 0
    for q in queries:
        pages = []
        for attempt in range(3):
            try:
                data = json.loads(fetch(api + urllib.parse.urlencode(q)))
                if data.get("error"):
                    raise RuntimeError(str(data["error"])[:160])
                pages = sorted((data.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
                pages = [p for p in pages if p.get("imageinfo")]
                break
            except Exception as e:
                log(f"Commons Versuch {attempt + 1}: {e}")
                time.sleep(3 * (attempt + 1))
        for p in pages:
            checked += 1
            ii = p["imageinfo"][0]
            meta = ii.get("extmetadata") or {}
            lic = _strip((meta.get("LicenseShortName") or {}).get("value", "")).lower()
            if ii.get("mime") not in ("image/jpeg", "image/png") or ii.get("width", 0) < (300 if m.get("portrait") else 900):
                continue
            if not any(lic.startswith(f) for f in FREE):
                continue
            try:
                path = os.path.join(outdir, f"m{idx}_photo.jpg")
                open(path, "wb").write(fetch(ii.get("thumburl") or ii["url"], timeout=40))
            except Exception as e:
                log(f"Commons-Download: {e}")
                continue
            artist = _strip((meta.get("Artist") or {}).get("value", ""))[:60] or "Unbekannt"
            lic_s = _strip((meta.get("LicenseShortName") or {}).get("value", ""))
            return {"kind": "photo", "file": path, "credit": f"Foto: {artist} · {lic_s} · Wikimedia Commons",
                    "page": ii.get("descriptionurl", ""), "focus": m.get("focus")}
    log(f"Commons: kein freies Foto für {m.get('commons') or m.get('wiki') or m.get('query')} ({checked} Treffer geprüft)")
    return None


# ----------------------------------------------------------------- Film (Vorrat im Repo oder Wikimedia Commons)
FILME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "filme")


def filmvorrat():
    with open(os.path.join(FILME, "vorrat.json"), encoding="utf-8") as f:
        return json.load(f)


def film(m, outdir, idx):
    """Kurzer stummer Ausschnitt aus einem freien Video: {"vorrat": "berlin-mitte"} aus assets/filme,
    {"commons": "File:….webm", "ab": 90} oder {"query": "…"}."""
    import subprocess
    import time
    if m.get("vorrat"):
        eintrag = filmvorrat()[m["vorrat"]]
        return {"kind": "film", "file": os.path.join(FILME, m["vorrat"] + ".mp4"), "credit": eintrag["credit"], "page": eintrag["page"]}
    q = {"action": "query", "format": "json", "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime"}
    if m.get("commons"):
        q["titles"] = m["commons"] if m["commons"].startswith("File:") else "File:" + m["commons"]
    else:
        q.update(generator="search", gsrnamespace="6", gsrsearch=m["query"] + " filetype:video", gsrlimit="10")
    pages = []
    for attempt in range(3):
        try:
            data = json.loads(fetch("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(q)))
            if data.get("error"):
                raise RuntimeError(str(data["error"])[:160])
            pages = sorted((data.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
            break
        except Exception as e:
            log(f"Commons Versuch {attempt + 1}: {e}")
            time.sleep(3 * (attempt + 1))
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        lic = _strip((meta.get("LicenseShortName") or {}).get("value", ""))
        if not any(lic.lower().startswith(f) for f in FREE) or min(ii.get("width", 0), ii.get("height", 0)) < 700:
            continue
        ab = float(m.get("ab") or 0)
        if ab >= float(ii.get("duration") or 0) - 2:
            ab = 0
        path = os.path.join(outdir, f"m{idx}_film.mp4")
        # ffmpeg springt direkt an die Stelle, das ganze Video wird nicht geladen
        for pause in (6, 25, 45):  # Wikimedia bremst viele Abrufe hintereinander
            time.sleep(pause)
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-user_agent", UA, "-ss", str(ab), "-i", ii["url"].split("?")[0], "-t", "9",
                                "-an", "-vf", "scale=-2:1080:flags=lanczos,fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "17",
                                "-preset", "veryfast", "-g", "10", "-bf", "0", path], capture_output=True, text=True, timeout=80)
            if "429" not in r.stderr:
                break
        if r.returncode or not os.path.exists(path) or os.path.getsize(path) < 50000:
            log(f"Film {p.get('title')}: {r.stderr.strip()[-160:]}")
            continue
        artist = _strip((meta.get("Artist") or {}).get("value", ""))[:60] or "Unbekannt"
        return {"kind": "film", "file": path, "credit": f"Video: {artist} · {lic} · Wikimedia Commons",
                "page": ii.get("descriptionurl", "")}
    log(f"Commons: kein freies Video für {m.get('commons') or m.get('query')}")
    return None


# ----------------------------------------------------------------- Kurs
def chart(m, outdir, idx):
    sym, rng = m["symbol"], m.get("range", "1y")
    pts, src = [], ""
    for host in ("query1", "query2"):
        try:
            url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}"
                   f"?range={rng}&interval={'1d' if rng in ('1mo', '3mo', '6mo', '1y') else '1wk'}")
            r = json.loads(fetch(url, ua="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                          "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"))["chart"]["result"][0]
            closes = r["indicators"]["quote"][0]["close"]
            pts = [(t, c) for t, c in zip(r["timestamp"], closes) if c is not None]
            cur = r["meta"].get("currency", "")
            src = "Yahoo Finance"
            break
        except Exception as e:
            log(f"Yahoo {host} {sym}: {e}")
    if len(pts) < 10:
        try:
            s2 = m.get("stooq") or sym.lower().replace(".de", ".de")
            csv = fetch(f"https://stooq.com/q/d/l/?s={urllib.parse.quote(s2)}&i=d").decode()
            if not csv.startswith("Date"):
                raise ValueError(csv[:120].replace("\n", " "))
            from datetime import datetime
            rows = [ln.split(",") for ln in csv.strip().splitlines()[1:]]
            days = {"1mo": 31, "3mo": 92, "6mo": 183, "1y": 366, "2y": 731, "5y": 1827}.get(rng, 366)
            pts = [(int(datetime.strptime(r_[0], "%Y-%m-%d").timestamp()), float(r_[4])) for r_ in rows if len(r_) > 4]
            pts = [p for p in pts if p[0] >= pts[-1][0] - days * 86400]
            cur, src = m.get("currency", ""), "Stooq"
        except Exception as e:
            log(f"Stooq {sym}: {e}")
    if len(pts) < 10:
        return None
    return {"kind": "chart", "points": pts, "currency": cur, "label": m.get("label", sym), "range": rng,
            "source": src, "symbol": sym}


# ----------------------------------------------------------------- Karte
def mapdata(m):
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "karten", "laender.json")
    want = [c.upper() for c in m.get("countries", [])]
    feats = json.load(open(path, encoding="utf-8"))
    if not any(f["iso"] in want for f in feats):
        log(f"Karte: unbekannte Länder {want}")
        return None
    return {"kind": "map", "countries": want, "focus": (m.get("focus") or want[0]).upper(), "label": m.get("label", ""),
            "points": m.get("points", [])}


# ----------------------------------------------------------------- Ablauf
def resolve(spec, outdir):
    os.makedirs(outdir, exist_ok=True)
    jobs = [(i, sc["media"]) for i, sc in enumerate(spec["scenes"]) if isinstance(sc.get("media"), dict)]
    jobs += [(i, sc["bg"]) for i, sc in enumerate(spec["scenes"]) if isinstance(sc.get("bg"), dict)]
    jobs += [(i, dict(c["photo"], kind="photo", portrait=True, _card=j)) for i, sc in enumerate(spec["scenes"])
             for j, c in enumerate(sc.get("cards") or []) if isinstance(c.get("photo"), dict)]
    jobs += [(i, dict(b[feld], kind="photo", _beat=j, _feld=feld)) for i, sc in enumerate(spec["scenes"])
             for j, b in enumerate(sc.get("beats") or []) for feld in ("foto", "objekt") if isinstance(b.get(feld), dict)]
    jobs += [(i, dict(b["film"], kind="film", _beat=j, _feld="film")) for i, sc in enumerate(spec["scenes"])
             for j, b in enumerate(sc.get("beats") or []) if isinstance(b.get("film"), dict)]
    browser = pw = None
    if any(m.get("kind") == "screenshot" for _, m in jobs):
        try:
            from playwright.sync_api import sync_playwright
            pw = sync_playwright().start()
            exe = os.environ.get("CHROME_PATH")
            browser = pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch()
        except Exception as e:
            log(f"Browser nicht verfügbar: {e}")
    report = []
    import signal

    def _zu_lange(*_):
        raise TimeoutError("dauert zu lange")
    signal.signal(signal.SIGALRM, _zu_lange)
    for n, (i, m) in enumerate(jobs):
        kind, res = m.get("kind"), None
        signal.alarm(180 if kind == "film" else 90)  # ein haengender Abruf darf die Produktion nicht blockieren
        try:
            if kind == "screenshot":
                res = screenshot(m, outdir, n, browser) if browser else None
                if res is None:
                    res = card(m, outdir, n)
            elif kind == "card":
                res = card(m, outdir, n)
            elif kind == "photo":
                res = photo(m, outdir, n)
            elif kind == "film":
                res = film(m, outdir, n)
            elif kind == "chart":
                res = chart(m, outdir, n)
            elif kind == "map":
                res = mapdata(m)
        except Exception as e:
            log(f"Szene {i + 1} {kind}: {e}")
        finally:
            signal.alarm(0)
        if "_card" in m:  # Portraet auf einer Karte
            c = spec["scenes"][i]["cards"][m["_card"]]
            if res:
                c["photo"] = dict(c["photo"], **res, resolved=True)
                report.append(f"Szene {i + 1}: Karte {m['_card'] + 1} Foto -> ok")
            else:
                c.pop("photo", None)
                report.append(f"Szene {i + 1}: Karte {m['_card'] + 1} Foto fehlgeschlagen, ohne Bild")
            continue
        if "_beat" in m:  # eigenes Foto zu einem Satz
            b, feld = spec["scenes"][i]["beats"][m["_beat"]], m["_feld"]
            if res:
                b[feld] = dict(b[feld], **res, resolved=True)
                report.append(f"Szene {i + 1}: Satz {m['_beat'] + 1} {m['_feld'].capitalize()} -> ok")
            else:
                b.pop(feld, None)
                report.append(f"Szene {i + 1}: Satz {m['_beat'] + 1} {m['_feld'].capitalize()} fehlgeschlagen, Bild der Szene bleibt")
            continue
        key = "media" if spec["scenes"][i].get("media") is m else "bg"
        if res:
            spec["scenes"][i][key] = dict(m, **res, resolved=True)
            report.append(f"Szene {i + 1}: {kind} -> {res['kind']}")
        else:
            spec["scenes"][i].pop(key, None)
            report.append(f"Szene {i + 1}: {kind} fehlgeschlagen, ohne Bild")
    report += ["  " + x for x in LOG]
    if browser:
        browser.close()
    if pw:
        pw.stop()
    return spec, report


def main():
    spec = json.load(open(sys.argv[1], encoding="utf-8"))
    outdir = sys.argv[2]
    spec, report = resolve(spec, outdir)
    json.dump(spec, open(os.path.join(outdir, "spec_media.json"), "w", encoding="utf-8"), ensure_ascii=False)
    print("\n".join(report) or "Keine Bilder angefordert.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
