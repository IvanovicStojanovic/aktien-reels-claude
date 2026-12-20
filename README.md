# aktien-reels

Vollautomatischer Instagram-Kanal für Unternehmens- und Aktiennews. Kostenlos, keine Anlageberatung.

## So läuft es
```
GitHub Actions (kostenlos)            Claude (dein Abo, stündlich 7-22 Uhr)        GitHub Actions (kostenlos)
Scout alle 30 Min.  ──candidates──▶   "aufgabe" = NICHTS? sofort Ende.  ──queue──▶  Prüfer → Stimme → Video
(RSS + Nachsuche, ohne KI)            Sonst: 1 Thema, Quellen, Aktualitäts-        → Entwurf oder Posten
                                      check, Auftrag (JSON)
```
Alles, was kein Denken braucht, läuft als Code ohne KI. Leere Claude-Läufe enden nach einem Blick auf eine kleine Datei. Gespart wird bei leeren Läufen, nicht bei der Recherche.
Von der Meldung bis zum fertigen Video vergeht typischerweise weniger als eine Stunde.

### Schalter in config.json
`faktencheck`: `alle` (Probephase: ein unabhängiger KI-Agent prüft jedes Reel gegen die Quellen), `eil` (nur Eilmeldungen) oder `aus`. Der Prüfer lässt ohne bestandenen Faktencheck kein Video durch. Jeder Prüflauf kostet spürbar Tokens.
`frische_stunden` (ab wann eine Meldung nicht mehr frisch ist), `max_pro_tag` (Reels pro Tag, EIL zählt nicht), `cooldown_days` (Sperre je Firma nach einem Reel, neue Entwicklungen kommen trotzdem durch), `skip_hours` (Sperre nach Verwerfen), `fueller_ab_stunde` (ab wann ein Lückenfüller erlaubt ist), `nachsuche` (gezielte Nachsuche für die heißesten Firmen).

## Ordner
- `engine/` Skripte: `scout.py`, `check.py` (Prüfer), `tts.py` (Stimme), `render.py`, `post_instagram.py`, `produce.py`
- `config.json` Firmenliste, Suchbegriffe, Schwellen (hier kannst du Firmen ergänzen)
- `examples/beispiel-bmw.json` Muster für einen Auftrag
- `queue/` neue Aufträge · `drafts/` Entwürfe · `done/` gepostet · `failed/` mit Prüfbericht
- `state/candidates.json` Scout-Ergebnis · `state/history.json` was schon lief (14 Tage Sperre je Firma, außer EIL)

## Einrichtung (einmalig)
1. **GitHub:** kostenloses Konto, privates Repository `aktien-reels`, diesen Inhalt hochladen. Danach in Claude GitHub verbinden.
2. **Instagram:** Konto auf Creator oder Business umstellen, mit einer Facebook-Seite verknüpfen, bei developers.facebook.com eine App anlegen und einen Zugangsschlüssel erzeugen (Anleitung bekommst du Schritt für Schritt von Claude).
3. **Secrets** (Settings > Secrets and variables > Actions): `IG_USER_ID`, `IG_ACCESS_TOKEN`.
4. **Variablen:** `AUTO_POST` = `false` zum Start (nur Entwürfe), später `true` für vollautomatisch.

## Bedienung
- Entwurf ansehen: Actions > letzter Lauf "Produzieren" > Artefakt `reels-…` (Video + Caption).
- Freigeben: Actions > Produzieren > Run workflow > Haken bei "Freigeben".
- Eigene Stimme (optional, experimentell): 15 Sekunden saubere Aufnahme als `assets/meine_stimme.wav`, Variable `TTS_ENGINE` = `chatterbox`.

## Kosten
GitHub Actions: privat 2.000 Minuten im Monat gratis. Der Scout alle 30 Minuten braucht grob 1.000 davon, die Videos einige Hundert. Wird es knapp: Scout auf stündlich stellen oder das Repo öffentlich machen (dann unbegrenzt, aber Aufträge und Entwürfe sind sichtbar). Stimme (Piper, Thorsten) und Schrift (Inter) sind frei. Instagram-Schnittstelle kostenlos.


## Qualität des Videos (Stand Dezember 2026)
- **Renderer v2** (`engine/render.py`): echte Animation (einfahrende Karten, hochzählende Zahlen, Zoom,
  Fortschrittsbalken), Untertitel mit Wort-für-Wort-Hervorhebung, Text passt sich automatisch an,
  leise Musik und Soundeffekte (`--no-music` schaltet sie ab).
- **Layout-Prüfung** läuft im Prüfer (`check.py`) und einzeln mit `python3 engine/render.py spec.json --lint`.
  Texte, die nicht passen, werden schon vor dem Rendern gemeldet (zum Beispiel mehr als etwa 18 Wörter pro Beat).
- **Stimme:** `engine/tts.py` bereitet Zahlen, Einheiten und Fachwörter für die Aussprache auf.
  Falsch gesprochene Wörter trägst du in `assets/aussprache.json` ein. Der Knopf **Stimmen testen**
  (Actions) erzeugt dieselbe Hörprobe mit sechs Stimmen in `proben/`.
- **Vorschau:** Nach jeder Produktion liegen `drafts/<id>_vorschau.mp4` und `drafts/<id>_bogen.jpg` im Repo,
  zum Ansehen in der GitHub-App. Es werden nur die neuesten 8 aufbewahrt.
