"""Kleiner Lese-Zugang zur offiziellen Instagram-Schnittstelle (nur Standardbibliothek).
Der Token steht nur im Kopf der Anfrage, nie in der Adresse oder im Log."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request


class GraphError(RuntimeError):
    def __init__(self, msg, code=None, subcode=None):
        super().__init__(msg)
        self.code = code
        self.subcode = subcode


def env(name, default=""):
    """Liest eine Einstellung ohne Leerzeichen, Zeilenumbrüche oder Anführungszeichen,
    die beim Einfügen in GitHub-Secrets leicht mitkommen."""
    return "".join((os.environ.get(name) or default).split()).strip("'\"")


def conf():
    mode = env("IG_LOGIN_TYPE", "facebook")
    host = "https://graph.facebook.com" if mode == "facebook" else "https://graph.instagram.com"
    return host, env("GRAPH_VERSION", "v25.0"), env("IG_USER_ID"), env("IG_ACCESS_TOKEN")


def ready():
    _, _, ig, tok = conf()
    return bool(ig and tok)


def user_id():
    return conf()[2]


def get(path, **params):
    host, ver, _, tok = conf()
    url = f"{host}/{ver}/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            err = json.loads(body).get("error", {})
            raise GraphError(f"{e.code}: {err.get('message', body[:200])}", err.get("code")) from None
        except json.JSONDecodeError:
            raise GraphError(f"{e.code}: {body[:200]}") from None


def post(path, **params):
    """Schreibender Zugriff (zum Beispiel Antwort auf einen Kommentar). Kein automatischer zweiter Versuch,
    damit nichts doppelt erscheint."""
    host, ver, _, tok = conf()
    req = urllib.request.Request(f"{host}/{ver}/{path}", data=urllib.parse.urlencode(params).encode(),
                                 headers={"Authorization": f"Bearer {tok}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            err = json.loads(body).get("error", {})
        except json.JSONDecodeError:
            err = {}
        # Der eigentliche Grund steht oft nur im Untercode und in error_user_msg, "message" ist dann irreführend.
        sub = err.get("error_subcode")
        mehr = "".join([f" (Code {err.get('code')}/{sub})" if sub else "",
                        f" {err['error_user_msg'][:200]}" if err.get("error_user_msg") else ""])
        raise GraphError(f"{e.code}: {err.get('message', body[:200])}{mehr}", err.get("code"), sub) from None


def rechte():
    """Erteilte Berechtigungen des Tokens, oder None, wenn sie sich nicht abfragen lassen (Instagram-Login)."""
    if conf()[0] != "https://graph.facebook.com":
        return None
    return {p["permission"] for p in get("me/permissions").get("data", []) if p.get("status") == "granted"}


def token_expired(err):
    return isinstance(err, GraphError) and err.code in (190, 102)


def limit_erreicht(err):
    """Aufruflimit oder Sperre der App ("API access blocked", 22.12.2026). Gilt auch für Posten und Lernen,
    deshalb dann sofort aufhören."""
    return isinstance(err, GraphError) and (err.code in (4, 17, 32, 613) or "access blocked" in str(err).lower())
