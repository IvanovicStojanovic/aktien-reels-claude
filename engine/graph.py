"""Kleiner Lese-Zugang zur offiziellen Instagram-Schnittstelle (nur Standardbibliothek).
Der Token steht nur im Kopf der Anfrage, nie in der Adresse oder im Log."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request


class GraphError(RuntimeError):
    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


def conf():
    mode = os.environ.get("IG_LOGIN_TYPE", "facebook")
    host = "https://graph.facebook.com" if mode == "facebook" else "https://graph.instagram.com"
    return host, os.environ.get("GRAPH_VERSION", "v25.0"), os.environ.get("IG_USER_ID"), os.environ.get("IG_ACCESS_TOKEN")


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


def token_expired(err):
    return isinstance(err, GraphError) and err.code in (190, 102)
