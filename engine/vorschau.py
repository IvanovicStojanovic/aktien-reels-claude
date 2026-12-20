"""Nur ansehen: baut aus proben/<datei>.json ein Video OHNE Faktencheck-Pflicht.
Nie posten, nie in queue/ oder drafts/ als freigabefähiger Entwurf. Dateiname trägt UNGEPRUEFT."""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import produce, tts  # noqa: E402

path = sys.argv[1]
item = json.load(open(path, encoding="utf-8"))
item["id"] = "UNGEPRUEFT-" + item["id"].replace("UNGEPRUEFT-", "")
engine = tts.make_engine(os.environ.get("TTS_ENGINE", "piper"),
                         voice=os.environ.get("PIPER_VOICE", "de_DE-thorsten-high"),
                         voices_dir=os.path.join(produce.ROOT, "voices"), ref=os.environ.get("VOICE_REF"))
produce.build(item, engine)
print("Vorschau fertig (UNGEPRUEFT, wird nicht gepostet):", item["id"])
