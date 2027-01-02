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

### Sendeplan
Zwei feste Plätze am Tag, eingestellt in `config.json` → `plan`: morgens "Kurz erklärt" oder "Was die Welt bewegt" (Geopolitik, Di, Do, Sa), nachmittags je Wochentag "Marken im Wandel", "Dein Geld", "Kurios, aber wahr" oder "Die Woche in 30 Sekunden". `python3 engine/plan.py` zeigt die Reihe des nächsten Platzes. Der Scout sortiert passende Themen nach oben, erzwingt aber nichts. Eilmeldungen: Die Wache prüft rund um die Uhr (`engine/wache.py`, `news.eil_wache`), sonst `eil_max_pro_woche` (null = keine Grenze), `eil_min_sources`, `news.eil_min_quellen`; dieselbe Firma oder dasselbe Thema frühestens nach `wiederholung_fruehestens_stunden`.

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
- **Standardstil** (`config.json` → `stil`): `geo` = Globus mit Animationen für alle Reihen (`engine/weltlage.py`, `engine/animation.py`, Anleitung
  `anleitungen/stil-geopolitik.md`). `check.py` verlangt genug Animationen und Belege für alles Militärische (`animationen`). Ausnahmen: `stil_je_reihe`.
- **Weitere Stile**: `blau` = Zeitungsseite in Blau, freie Videos laufen im Hintergrund und im Fotorahmen (`engine/ausgabe.py`,
  Feld `film` je Satz); klappt er nicht, folgt `v5`. `v5` = Regie mit kurzen Einstellungen, großen Fotos und Farbe je Reihe (`engine/regie.py`,
  optional `foto` je Satz), `v4` = Globus als Bühne (`engine/globus.py`, Karten und Flaggen in `assets/globus/`, 3D-Figuren in `assets/figuren/`),
  `v3` = Fotos bildfüllend, `v2` = Tafeln. Kann ein Stil eine Szene nicht zeigen, wird automatisch der nächstältere genommen.
  Töne und Musik bewusst ohne Rauschen (kein Wischen, Klicken, Zischen).
- **Titelbild** (`config.json` → `titelbild`, `engine/titelbild.py`): `K` = Kanal-Vorlage für jedes Reel
  (`engine/kanalbild.py`: Zeichen, Überschrift, Globus mit dem Land in Rot, kein Foto, Eilmeldungen dunkelblau), `A` bis `C` = mit Foto. Beschrieben im
  Auftrag unter `titelbild`. Instagram holt es beim Posten aus `drafts/`; lehnt es das Bild ab, gilt das Standbild. `aus` schaltet es ab.
- **Layout-Prüfung** läuft im Prüfer (`check.py`) und einzeln mit `python3 engine/render.py spec.json --lint`.
  Texte, die nicht passen, werden schon vor dem Rendern gemeldet (zum Beispiel mehr als etwa 18 Wörter pro Beat).
- **Stimme:** `engine/tts.py` bereitet Zahlen, Einheiten und Fachwörter für die Aussprache auf.
  Falsch gesprochene Wörter trägst du in `assets/aussprache.json` ein. Der Knopf **Stimmen testen**
  (Actions) erzeugt dieselbe Hörprobe mit sechs Stimmen in `proben/`.
- **Namen aus aller Welt** klingen wie in der Landessprache: `assets/aussprache_namen.json` enthält die Lautschrift je Land,
  `engine/aussprache.py` rechnet sie auf die Laute der Stimme um. Neue Namen: `python3 engine/aussprache.py suchen "Name"`.
  Anhören: Sätze in `proben/aussprache/auftrag.json` auf einem Zweig `claude/…` ändern, das Ergebnis kommt als mp3 zurück.
- **Vorschau:** Nach jeder Produktion liegen `drafts/<id>_vorschau.mp4` und `drafts/<id>_bogen.jpg` im Repo,
  zum Ansehen in der GitHub-App. Es werden nur die neuesten 8 aufbewahrt.


## Kontrolle und Lern-Kreislauf

**Ablauf eines Reels:** Auftrag in `queue/` → *Produzieren* (Prüfer, Stimme, Video, technische Kontrolle) → Entwurf in `drafts/` → Sichtkontrolle durch Claude (Bildbogen) → *Posten*.

- **Technische Kontrolle** (`engine/selfcheck.py`, automatisch): Format 1080x1920, Länge, Lautheit, lange Pausen im Ton, schwarze Bilder, Sprechtempo. Nicht bestanden → `failed/`.
- **Sichtkontrolle** (`engine/sicht.py`, Claude): Claude schaut den Bildbogen an (abgeschnittener Text, leere Szenen, Zahlen gleich Skript, Hinweis sichtbar) und trägt `sichtkontrolle` ein.
- **Posten** (Workflow *Posten*): postet genau das geprüfte Video aus dem Produktionslauf. Automatisch nur mit `AUTO_POST=true` und wenn Technik, Sichtkontrolle und Faktencheck ok sind, das Tageslimit, der Mindestabstand und die Ruhezeit passen (`config.json` → `posten`). Das gilt auch für heikle Themen wie Krieg, solange `posten.heikel_automatisch` true ist. Von Hand: Actions → Posten → Run workflow → *Freigeben*. Mit *Trockenlauf* wird nur getestet.
- **Schutz vor doppelten Uploads:** Jeder Lauf arbeitet mit dem neuesten Stand von `main`. Vor dem Veröffentlichen trägt *Posten* das Reel in `state/sperre.json` ein und speichert das sofort; klappt das nicht, wird nicht gepostet. Ein eingetragenes Reel postet kein Lauf ein zweites Mal, auch nicht per Freigabe. Bleibt unklar, ob ein Reel online ist, kommt der Entwurf nach `failed/`. Nur wenn es sicher nicht online ist: Eintrag löschen und Entwurf zurück nach `drafts/` legen.
- **Lernen** (Workflow *Lernen*, alle 6 Stunden): holt Aufrufe, Reichweite, Likes, Kommentare, Saves, Shares und Wiedergabezeit nach 24 Stunden und 7 Tagen (`state/tracker.json`, `state/tracker.csv`) und die Followerzahl (`state/follower.json`). Jeden Montag: `state/wochenbericht.md` und eine Zeile in `state/wachstum.md`. Optional Vergleich mit großen Seiten: Nutzernamen in `config.json` → `vergleich_konten`.
- **Virale Videos** (Workflow *Virale Videos*, sonntags): liest über die offizielle Schnittstelle die Reels der Konten aus `config.json` → `vergleich_konten`, sucht Ausreißer gegenüber dem Üblichen des Kontos und vergleicht starke mit schwachen Reels. Ergebnis: `state/viral.md`. Fremde Bilder und Videos werden nicht gespeichert. Ein Lauf braucht einen Aufruf je Konto; das Aufruflimit teilt er sich mit *Posten* und *Lernen*. Einstellungen optional in `config.json` → `viral`. Regeln fürs Skript: `anleitungen/virale-muster.md`.
- **Lern-Datei** (`state/lessons.md`): Claude pflegt sie einmal pro Woche aus dem Wochenbericht, der Gehirn-Lauf liest sie vor jedem Skript.

Für die Zahlen braucht der Token zusätzlich die Berechtigung `instagram_manage_insights`.


## Storys

Vor jedem Reel läuft eine Teaser-Story im Globus-Stil (`engine/teaser.py`, 7 Sekunden, "Kommt gleich"). *Produzieren* baut sie mit, das Standbild liegt als `drafts/<id>_story.jpg` im Repo. *Posten* veröffentlicht sie (`engine/story.py`), wartet `storys.vorlauf_minuten` und lädt dann das Reel hoch. Klappt die Story nicht, geht das Reel trotzdem raus. Text: Feld `story` im Auftrag, zum Beispiel `{"text": "Hast du noch ein *Rezept* zu Hause?", "land": "DE"}`, höchstens 90 Zeichen, nur anteasern. Ohne das Feld nimmt sie `erster_kommentar`. Ausschalten: `config.json` → `storys.aktiv`. Link- und Umfrage-Sticker kann die Schnittstelle nicht.

## Kommentare

- **Antworten auf eigene Kommentare** (Workflow *Kommentare*, `engine/kommentare.py`): `abruf` schreibt offene Kommentare unter den eigenen Reels ins Log (ohne Nutzernamen, das Repo ist öffentlich). Claude legt Antworten als `antworten/<datum>.json` ab, der Workflow postet sie. Ohne Einzelfreigabe nur mit `config.json` → `kommentare.automatisch: true`, heikle Kommentare immer nur per Freigabe (Run workflow → *antworten* + *freigeben*).
- **Erster Kommentar:** Etwa 4 Minuten nach dem Posten (`kommentare.erster_kommentar_warten_sekunden`) kommentiert der Kanal das eigene Reel mit der Frage aus dem Auftrag (`erster_kommentar`), sonst mit einer allgemeinen. Ein Fehler dabei stört das Posten nicht; der Grund steht im Log und als `erster_kommentar_fehler` im Auftrag in `done/`. Schalter: `config.json` → `kommentare.erster_kommentar`; Pause bis zu einem Datum: `kommentare.erster_kommentar_pause_bis`.
- Der Token braucht dafür zusätzlich `instagram_manage_comments`.
