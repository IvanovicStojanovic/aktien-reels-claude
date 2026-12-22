#!/usr/bin/env python3
"""Prüft den Instagram-Token: gültig, alle Rechte dabei, wie lange noch. Der Token selbst wird nie ausgegeben."""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import graph  # noqa: E402
from historie import note  # noqa: E402

NOETIG = {"instagram_basic", "instagram_content_publish", "instagram_manage_insights", "instagram_manage_comments",
          "pages_show_list", "pages_read_engagement", "business_management"}


def main():
    if not graph.ready():
        note("❌ IG_USER_ID oder IG_ACCESS_TOKEN fehlt")
        return 1
    try:
        graph.get(graph.user_id(), fields="username")
        rechte = graph.rechte()
    except graph.GraphError as e:
        note(f"❌ Token-Prüfung fehlgeschlagen: {e}")
        return 1
    fehlt = sorted(NOETIG - rechte) if rechte is not None else []
    note(f"❌ Rechte fehlen: {', '.join(fehlt)}" if fehlt else "✅ Token gültig, alle Rechte dabei")
    try:
        d = graph.get("debug_token", input_token=graph.conf()[3]).get("data", {})
        bis = d.get("expires_at")
        if bis == 0:
            note("Token läuft nicht ab")
        elif bis:
            tage = (datetime.fromtimestamp(bis, timezone.utc) - datetime.now(timezone.utc)).total_seconds() / 86400
            note(f"{'⚠️ ' if tage < 10 else ''}Token läuft ab am {datetime.fromtimestamp(bis, timezone.utc):%d.%m.%Y %H:%M} UTC"
                 f" (noch {tage:.1f} Tage)")
        else:
            note("Ablaufdatum nicht ermittelbar")
    except graph.GraphError as e:
        note(f"Ablaufdatum nicht ermittelbar: {e}")
    return 1 if fehlt else 0


if __name__ == "__main__":
    sys.exit(main())
