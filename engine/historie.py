"""Gemeinsame Status-Helfer (nur Standardbibliothek, damit Posten und Lernen ohne Installation laufen)."""
import json
import os
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY = os.path.join(ROOT, "state", "history.json")


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def remember(item, status, media_id=None):
    hist = load_json(HISTORY, [])
    hist = [h for h in hist if h.get("id") != item.get("id")]
    now = datetime.now(timezone.utc)
    hist.append({"company": item.get("company", "?"), "date": now.strftime("%Y-%m-%d"),
                 "ts": now.isoformat(timespec="seconds"), "id": item.get("id", "?"),
                 "status": status, "urgency": item.get("urgency"), "media_id": media_id, "bereich": item.get("bereich", "finanzen"),
                 **({"tokens": item["themen_tokens"]} if item.get("themen_tokens") else {})})
    save_json(HISTORY, hist[-500:])


def note(line):
    print(line)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n\n")
