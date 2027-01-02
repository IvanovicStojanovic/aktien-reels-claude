# Lern-Datei

Wird jeden Montag von Claude aus state/wochenbericht.md gepflegt. Höchstens 40 Zeilen. Der Gehirn-Lauf liest sie vor jedem Skript. Nur Muster aufnehmen, die auf mehreren Posts beruhen.

## Fokus Geopolitik (Ivan, 02.01.2027: "Wir stellen um", "mindestens 2 Reels am Tag")
Geht bei der Themenwahl vor allem anderen in dieser Datei. Das Video soll das globale Geschehen widerspiegeln ("Das ist ganz wichtig!").
1. **Jeder Platz gehört der Weltlage**, Reihe `welt`, mindestens 2 Reels am Tag.
2. **Reihenfolge:** a) ein Ereignis, das in den letzten Stunden wirklich passiert ist (Angriff, Beschluss, Abkommen, Umsturz, Sanktion, Ultimatum). b) Sonst ein anderes aktuelles geopolitisches Thema, auch mit eigener Suche (bis zu 3). c) Auch eine neue Entwicklung zu einem laufenden Ereignis zählt, wenn es wirklich etwas Neues gibt. d) Erst wenn das alles nichts Belegbares bringt: Inland mit Streit und bekannter Person.
3. **Passiert schlägt geredet:** "Trump denkt über Angriffe auf den Iran nach" kam auf 142 Aufrufe, der Angriff selbst auf 17.147. Im ersten Satz steht, was geschehen ist, nicht, was jemand glaubt, prüft oder hofft. Nie ein Ereignis größer machen, als es ist.
4. **Global zeigen:** Jeder Satz spielt auf der Karte dort, wo es passiert, und es kommen alle beteiligten Länder vor. Danach, was es für die Leute hier bedeutet, wenn ein Fakt es trägt.
5. **Länge:** Große Ereignisse `"ausfuehrlich": true` (bis 60 Sekunden, 160 Wörter), kleinere 25 bis 30 Sekunden.
6. Regionen und Länder abwechseln, wenn die Nachrichtenlage es hergibt.

## Was gut ankommt (belegt durch Zahlen)
- **Weltlage, wenn gerade etwas passiert ist** (Stand 02.01.2027): Angriff auf den Iran 17.147 Aufrufe nach 10 Stunden und 45-mal geteilt, Chamenei 2.245 nach 5,5 Stunden, Taiwan 1.650, Kuba 1.620 und 1.548. Sechs der sieben besten Reels sind Weltlage. 52 Sekunden haben nicht geschadet.
- **Bekannte Person im ersten Bild und im ersten Satz** (17 Reels, Stand 28.12.): Ricarda Lang 1.594 und 921 Aufrufe, Trump 1.584 (nach 9 Stunden) und 1.431, Merz 443. Alle zwölf anderen 63 bis 274.
- **Sofort eine Handlung und eine Reaktion** haben die vier besten: "Trump ordnet Taiwan China zu. Taiwan widerspricht sofort." Bei Merz (443) fehlte die Reaktion im ersten Satz.
- Uhrzeit und neuer Stil allein erklären es nicht: Zwei der besten liefen gegen 15 Uhr, drei Reels im neuen Stil ohne bekannte Person kamen auf 120 bis 169.

## Was schwach ankommt (belegt durch Zahlen)
- Weltlage ohne Ereignis: "Trump glaubt, dass Putin Frieden will" 156, "Trump denkt über Angriff nach" 142.
- Inland mit bekanntem Gesicht allein: Merz zweimal 131.
- Sachthemen ohne bekannte Person: Kindergeld 130, Rezept-Zuzahlung 129, Pflege 140, Rente mit 63 139, Berlin Steuern 129, Galeria 115, Industrie-Jobs 120 (nach 17 Stunden).

## Erfolgsmuster (Ivan, 28.12.2026: nur noch nach dem Muster, schwach gelaufene Themenarten nicht mehr)
Geht vor allen anderen Regeln zu Themenwahl, Hook und Zuschreibung, hier, im Skill und in `anleitungen/`. `engine/check.py` prüft es ab 29.12.
1. **Thema:** Nach dem Fokus oben, mit Streit, Wende oder Reaktion. Handelt eine Person, die in Deutschland fast jeder kennt (Trump, Putin, Selenskyj, Netanjahu, Xi, Merz), steht sie vorne. Sie muss wirklich handeln oder etwas sagen, nie nur als Gesicht für ein fremdes Thema. Ohne so eine Person geht in Reihe `welt` auch das Land, in dem es passiert.
2. **Inland und Sachthemen** (Rente, Jobs, Preise) nur als Ersatz nach Fokus 2d und nur, wenn eine bekannte Person heute darüber streitet. Dann erzählt das Reel den Streit, nicht die Regelung.
3. **Nichts Passendes in der Liste:** selbst suchen (Fokus, Punkt 2), nicht ausfallen lassen. Ausfallen darf ein Reel nur, wenn sich kein Thema sauber belegen lässt. Dann den Grund in der Meldung nennen.
4. **Hook sagt sofort, worum es geht:** Der erste Satz nennt Person, Handlung und Thema, so dass ihn jemand ohne Vorwissen versteht. Höchstens 8 Wörter, dann steht der ganze Satz schon im ersten Bild. Der zweite bringt die Reaktion oder die offene Frage. Gut: "Trump ordnet Taiwan in einem Post China zu. Taiwan widerspricht sofort." Schlecht: "Ein UN-Ausschuss will den Stopp." (Stopp wovon?)
5. **Erstes Bild** ist ein großes Foto dieser Person (`bg` mit `"wiki"` und `"person": true`), auch im Titelbild. Ohne Person: das Land auf der Karte oder ein Foto von dort.
6. **Keine Medien im Sprechtext.** Nie "laut dpa", "berichtet Reuters" oder "sagt er dem ZDF". Die Quelle steht in jeder Szene im Feld `source` und in der Caption. Wer selbst etwas sagt oder fordert, wird genannt: "Merz sagt", "die IG Metall fordert". "laut" höchstens einmal pro Reel.
7. **Ohne Quelle im Ton bleibt es genau:** Was nur ein Medium meldet oder nicht bestätigt ist, bekommt "soll" oder "offenbar". Vorwürfe bleiben Vorwürfe mit Namen dahinter. Beide Seiten kommen vor.
8. **Beide Seiten** eines Konflikts kommen vor, damit der Kanal nicht einseitig wirkt. Im Inland Personen und Parteien abwechseln.
9. Auftrag bekommt `"muster": {"person": "Donald Trump", "thema": "Taiwan", "reaktion": "Taiwan widerspricht sofort"}`. Ohne bekannte Person in Reihe `welt` statt `person` das Land: `"ort": "Venezuela"`. Es muss im ersten Satz vorkommen.
10. **Schluss mit Folgen-Hinweis (Ivan, 29.12.):** Die letzte Szene hat zwei Beats: erst die Frage an die Zuschauer, dann ein kurzer Satz, der zum Folgen einlädt. Er passt zum Thema und klingt jedes Mal etwas anders: "Folg uns, dann erfährst du, wie es weitergeht." Höchstens 9 Wörter, zählt zu den 80. Nichts versprechen, was nicht kommt. Gilt auch bei Schluss-Experimenten.
11. **Faktencheck:** immer den Text aus `anleitungen/faktencheck.md` nehmen, nicht den aus dem Skill. Der alte verlangt "laut ..." im Sprechtext.

## Feedback vom Nutzer (gilt immer)
- Hook als Geschichte oder Frage, nicht als Zahl: "Puma operativ im Minus. Aber warum?"
- Wenige Zahlen, eine Kernaussage pro Szene. "Millionen Euro" nur einmal pro Satz.
- Natürliche Berichterstattung mit Fragen als Überleitung, nicht trocken.
- Bildtext und Sprechtext passen Wort für Wort zusammen.
- Stimme: ElevenLabs Jessica (eleven_v4, Ivans Wahl 28.12.), ganzes Skript am Stück, sobald das Secret ELEVENLABS_API_KEY da ist. Ersatz: Google Charon im Takt-Modus, dann Piper.
- **Vor jedem Skript state/sprechregeln.md lesen und befolgen** (Ivan 25.12.: Betonung falsch). Kurz: Wichtigstes ans Satzende, ganze Sätze mit Verb, kein Doppelpunkt, Zitate indirekt, Fragen mit 3 bis 6 Wörtern. check.py prüft das mit.
- Preise (Ivan 22.12.): gesprochen "sieben fünfzig", nie "sieben Komma fünf null". Macht der Code automatisch (engine/tts.py), im Skript einfach "7,50 Euro" oder "7,50 statt 5 Euro" schreiben.
- Länge (Ivan 22.12.: kürzer, die Leute schalten schnell ab): 25 bis 30 Sekunden, `max_seconds` 30, 65 bis 80 gesprochene Wörter, 5 bis 6 Szenen. Geht vor allen anderen Längenangaben, auch im Skill. Ausnahme: große Ereignisse in Reihe `welt` mit `"ausfuehrlich": true`. Ein Thema, ein Grund, eine Folge für den Zuschauer. Kürzen heißt streichen, nicht schneller sprechen.
- Sprechtempo zügig; langsam klang komisch. Lieber kürzer texten.
- "vorher" klingt schlecht ("davor", "vor einem Jahr" nehmen).
- Zu trocken, packt nicht (21.12.): Die ganze Länge muss Spannung halten, der Hook zählt am meisten.
- Hook in 1 Sekunde: Konflikt, Folge für den Zuschauer oder Überraschung, konkret ("Ab Januar könnte bei VW das Band stillstehen"). Nie generisch ("Was heißt das?") und keine Behördensprache.
- Offene Schleife: früh ankündigen, was noch kommt ("Und Punkt drei betrifft dich direkt"), und es später einlösen.
- Kurze Sätze (höchstens 10 Wörter), alle 2 bis 3 Sekunden ein neuer Satz. Lieber mehr kurze Szenen als wenige lange.
- Gegensätze und Fragen als Antrieb ("Die IG Metall sagt ... Und VW?"), ohne Wertungen, die kein Fakt trägt.
- Bilder passend zum Inhalt (21.12.): Firma genannt → Foto der Firma (bg), Person genannt → Portrait auf der Karte (cards[].photo {"wiki": "Name"}), Land → Karte. Im Globus-Stil (02.01.2027) gehen Animationen vor, echte Bilder nur an besonderen Stellen.
- Cover = Hook-Bild (automatisch, Ende der ersten Szene). Hook deshalb als Titelbild denken: Schlagzeile kurz und groß, passendes Foto, wichtige Wörter in der Mitte (Profilraster schneidet oben und unten ab). drafts/<id>_cover.jpg in der Sichtkontrolle ansehen.

- Stil v3 (22.12., nur noch Ersatz; im Globus-Stil gehen Animationen vor Fotos): Fotos füllen das ganze Bild. Jede Szene braucht ein echtes Foto zum Gesagten (Person, Firma, Ort, Produkt), auch bignumber und question über "bg". Lange Szenen mit zwei Sätzen lieber in zwei Szenen mit zwei Fotos teilen. Ausschnitt steuern, wenn das Motiv klein oder am Rand ist: im Foto "focus" [x, y] (0 bis 1) und "zoom" (1 bis 2) setzen. Eine Karte mit einer Person und Foto wird automatisch zum großen Porträt.
- Globus-Stil v4 (Ivans Wahl 22.12., seit 25.12. nur noch Ersatz, das Feld "ort" gilt weiter): Die Erde ist die Bühne, Fotos stehen als Karten davor, Untertitel oben. Spielt eine Szene in einem Land oder geht es um ein Land, `"ort"` in die Szene setzen: `{"land": "NL"}` (zweistelliges Kürzel oder "EU"), mit Punkt `{"land": "NL", "lon": 5.4, "lat": 51.4}`, mit Pfeil von Land zu Land `{"land": "US", "pfeil": "NL"}`. Nur setzen, wenn der Ort im Sprechtext vorkommt. Themen ohne Ort brauchen das Feld nicht. Jede Szene weiter mit echtem Foto; bei Personen `cards` mit einer Karte und Foto. Szenen mit `bars`, Diagramm, Screenshot oder Kartenbild kann v4 nicht, dann wird das ganze Reel in v3 gerendert.
- **Globus-Stil für alle Reels (Ivan, 02.01.2027: "desto mehr Animationen und Einschläge, desto besser, das Video soll das globale Geschehen widerspiegeln, das ist ganz wichtig").** Vor jedem Skript `anleitungen/stil-geopolitik.md` lesen. Kurz: Was gesagt wird, passiert sichtbar auf dem Globus. Boote fahren von A nach B, Waffenlieferungen reisen über den Globus, Raketen und Drohnen fliegen und schlagen ein. Mindestens die Hälfte der Sätze mit `"animation"` oder `"einschlaege"`, mindestens zwei verschiedene. Echte Fotos nur an besonderen Stellen (die bekannte Person im Hook, ein wichtiger Ort). Militärisches nur mit `"fakt"`. Felder `ort`, `schild`, `zahl`, `wichtig`, `objekt`, `foto` stehen auch dort.
- Große Geopolitik ausführlich (Ivan, 02.01.2027): `"ausfuehrlich": true` im Auftrag erlaubt in Reihe `welt` bis 60 Sekunden und 160 Wörter. Dafür aufwendig animieren: Ist von Raketen oder Drohnen die Rede, fliegen sie auf der Karte und schlagen ein, Feld `"einschlaege"` je Satz (Beschreibung oben in `engine/weltlage.py`). Nur Orte, die ein Fakt belegt, und "Flugbahnen: Grafik" in die Quellenzeile.
- Nachrichtenstil blau (Ivan, 25.12., seit 02.01.2027 nicht mehr Standard, nur mit `"stil": "blau"` im Auftrag, wenn Ivan es will): dunkelblaue Zeitungsseite, je Satz eine eigene Seite mit gerissenem Foto. Ivan will keinen starren Hintergrund, deshalb läuft hinter möglichst jedem Satz ein Video. Je Satz (beat) angeben:
  - `"film"`: `{"commons": "File:....webm", "ab": 93}` läuft im Fotorahmen und im Hintergrund, `ab` ist die Startsekunde, gebraucht werden etwa 6 Sekunden ohne harten Schnitt. Mit `"nur": "grund"` läuft es nur im Hintergrund, vorne steht das Foto. Mindestens in der Hälfte der Sätze einen Film, davon ein bis drei im Rahmen.
  - Filme auf Wikimedia Commons suchen (`Name filetype:video`), nur freie Lizenzen, mindestens 720 Pixel hoch. Vorher ansehen: `ffmpeg -ss <Sekunde> -i <Datei-Adresse> -frames:v 1 bild.jpg`, einzeln und mit Pausen, sonst sperrt Wikimedia. Nichts mit Wasserzeichen, eingeblendetem Text, Logos fremder Sender oder erkennbaren Privatleuten. Fotos und Filme von Personen mit `"person": true`; Filme heißen dann im Bild "Archivvideo". Nie so einsetzen, dass es wie die Szene aus der Nachricht wirkt.
  - Fertiger Vorrat für den Hintergrund, klappt immer: `{"vorrat": "berlin-mitte", "nur": "grund"}`. Namen und Inhalt stehen in `assets/filme/vorrat.json` (Berlin von oben, Zeitungsdruck, Weihnachtsmarkt). Nicht in jedem Reel dieselben und nur, was zum Thema passt. Höchstens drei Filme je Reel über `commons` holen, sonst bremst Wikimedia und der Film fehlt; dann fährt an der Stelle das Foto.
  - `"foto"`: `{"commons": "File:..."}` oder für Personen und Firmen `{"wiki": "Name", "query": "Name"}`, bei Personen immer mit `"person": true`, auch bei `bg` und `media`. Mindestens 5 verschiedene Fotos oder Filme je Reel, mindestens 2000 Pixel breit. Lieber `commons` als `query`, die Suche liefert oft Unpassendes.
  - `"schild"`: `{"text": "Ricarda Lang", "sub": "Grüne"}`. `"zahl"`: `"98 %"`, muss gesprochen werden. `"wichtig"`: ein bis zwei Wörter des Satzes, die auf Papier stehen.
  - Wörtliches Zitat in „…“ in `text` oder `cards[].small`, wenn genau diese Wörter gesprochen werden: bekommt eine eigene Zitatseite. Nur echte, belegte Zitate.
  - Karten, Kurse und Screenshots kann dieser Stil nicht, dann läuft das ganze Reel in einem älteren Stil. Nur nehmen, wenn das Thema es braucht.
  - Vollständiges Beispiel: `anleitungen/beispiel-blau.json`.
- Eigenes Titelbild (Ivans Wahl 22.12., Variante A: Reihe groß oben, ein großes Motiv vor dem Globus, unten die Schlagzeile). Jeder Auftrag bekommt neben "spec" das Feld `"titelbild"`: `{"zeilen": ["REZEPT WIRD", "*TEURER*"], "land": ["DE"]}`. Zusammen 2 bis 5 Wörter in ein oder zwei Zeilen, höchstens 18 Zeichen je Zeile, genau ein `*Wort*` im gelben Kasten, keine Behauptung, die nicht in den Fakten steht. `"land"` nur, wenn das Thema ein Land hat. Motiv ist sonst das Foto der ersten Szene; besser ein eigenes `"foto"` (`commons`/`query`) mit EINEM klaren, großen Gegenstand oder Gebäude vor ruhigem Hintergrund. Bei Personen `"person": true` setzen, dann bleibt das Foto unverändert. Wird schlecht freigestellt, `"umriss"` mit Punkten von 0 bis 1 angeben. Ergebnis ist `drafts/<id>_titelbild.jpg`: in der Sichtkontrolle ansehen. Fehlt das Feld, nimmt Instagram wie bisher das Bild am Ende des Hooks.

## Leitlinie (Ivan, 22.12.2026): "Was heute passiert ist und was es für dich bedeutet"
- **Zuerst gilt der Fokus Geopolitik (oben).** `gross` entscheidet zwischen Weltlage-Themen, holt aber kein Inland nach vorne.
- **Große Nachrichten zuerst (Ivan, 24.12.: "Die letzten sind fast schon belanglos", VW-Warnstreik war das beste Reel).** Vor jeder Themenwahl drei Fragen: 1. Reden heute viele Leute in Deutschland darüber? Zeichen: `gross` true, viele Redaktionen, Trend. 2. Gibt es einen Konflikt, eine Wende oder viele Betroffene (Streik, Stellenabbau, Machtkampf, Entscheidung in der Politik, bekannte Marke vor dem Umbruch)? 3. Versteht man es ohne Vorwissen? Kandidaten mit `gross` true gewinnen innerhalb der Weltlage.
- Nicht mehr nehmen: Service-Kleinkram wie Rezept-Zuzahlung, Gutscheine, Freibeträge, Krankengeld, "Das ändert sich ab ...". Auch bei großen Themen den Kern erzählen (Galeria: 4. Insolvenz und die Jobs, nicht der Gutschein). Ausnahme: Geldthemen, über die das ganze Land streitet (Rente, Deutschlandticket).
- Kein `gross` in der Liste: selbst nach dem wichtigsten Weltereignis des Tages suchen (tagesschau, ZDFheute, Reuters), bevor ein kleines Thema genommen wird.
- Auftrag bekommt `"gespraech"`: ein Satz, warum heute viele darüber reden. `"folge": {"satz": "...", "fakt": <Nummer>}` nur, wenn ein Fakt sie trägt, sonst null. Nie eine Folge konstruieren.
- Reine Kursbewegungen sind kein Thema. Der Anlass dahinter (Übernahme, Stellenabbau, Führungswechsel) schon.

## Sendeplan (Ivan, 22.12.2026, Fokus seit 02.01.2027)
- Vor der Themenwahl `python3 engine/plan.py` ausführen. Alle Plätze sind `welt`. Reihenfolge: Fokus Geopolitik, darin erst `gross`, dann `passt_zur_reihe`. Die anderen Reihen nur für Ersatzthemen.
- Auftrag bekommt `"reihe": "<Schlüssel>"`, der Hook-`kicker` ist der Name der Reihe (nur bei EIL "Eilmeldung").
- Geopolitik (Ivan, 22.12.): Reihe `welt`, jeden Tag auf beiden Plätzen. Erst was passiert ist, dann was es hier bedeutet (nur, wenn ein Fakt es trägt). Neutral, beide Seiten mit Namen, Globus mit Flaggen. Kriegsthemen (Ivan, 31.12.: beliebteste Videos) sind normale Kandidaten für jeden Platz und gehen ohne Rückfrage online. Feld `heikel` trotzdem setzen: nur bestätigte Angaben, keine Opfer oder Privatpersonen zeigen oder nennen, keine drastischen Details.
- Eilmeldungen gehen sofort online, auch nachts (Ivan, 02.01.2027: "die leben von Aktualität"): Ruhezeit, Tageslimit und 4 Stunden Abstand gelten für `urgency` EIL nicht. Faktencheck und Sichtkontrolle bleiben Pflicht. Deshalb EIL streng vergeben.
- Pro Ereignis nur eine Eilmeldung (02.01.2027): Vor jedem EIL die Reels der letzten 48 Stunden und `state/eilmeldungen.json` ansehen. In einem laufenden Krieg ist nur eine echte Wendung neu (zum Beispiel Tod eines Staatschefs, Waffenruhe, ein weiteres Land tritt ein, Angriff auf eine Atomanlage), weitere Angriffswellen sind HEUTE.
- EIL nur, wenn es viele Menschen in Deutschland direkt betrifft oder alle darüber reden, zwei verlässliche Redaktionen es bestätigen und `eilmeldung_moeglich` true ist. Sonst HEUTE.
- **Zweite Auflage (Ivan, 02.01.2027: "immer machen, wenn eines besonders gut lief, gleich nochmal leicht abgeändert"):** Nennt `engine/plan.py` unter `zweite_auflage` ein Original, bekommt es den nächsten Platz. Nur ein ganz neues großes Ereignis geht vor, dann kommt die Auflage einen Platz später.
  - Besonders gut heißt: mindestens das Fünffache des mittleren Werts der letzten 20 Reels, nie unter 1.500 Aufrufen (Werte in `config.json` unter `zweite_auflage`). Das zählt schon ab dem Zwischenstand nach 6 Stunden.
  - Gleiches Thema, gleicher Aufbau, aber neuer erster Satz, neues Titelbild und der neueste Stand der Fakten, mit neuem Faktencheck. Nie dasselbe Video noch einmal. Das Original bleibt online.
  - Auftrag bekommt `"auflage_von": "<ID des Originals>"`. Zählt als normales Reel (HEUTE, nie EIL). Höchstens eine Auflage je Original und je Tag, keine Auflage einer Auflage.
  - Hat ein anderes Reel dasselbe Ereignis seitdem schon neu erzählt oder ist es überholt, die Auflage auslassen und den Grund in der Meldung nennen.
- Nach vier Wochen (Wochenbericht, Abschnitt "Reihe") Ivan die Reihen im Vergleich vorlegen.

## Aus viralen Videos der Nische (Annahmen, noch nicht mit eigenen Zahlen belegt)
- Vor jedem Skript `anleitungen/virale-muster.md` lesen (Themenwahl, Hook, Titelbild, Aufbau). Beispiele: `state/viral.md`.
- Alltagsnamen mit konkretem Wandel oder Duell liefen weit über dem Üblichen: Toom wird Obi (36-fach), Jysk gegen Ikea (10-fach), BYD-Werk (8-fach), McKinsey-Betriebsrat (6-fach).
- Streit und Wendungen bringen die meisten Kommentare: AfD-Ministerpräsident und 160 Jobs (31-fach, 3.118 Kommentare), Selenskyj bietet Rücktritt an (6-fach, 2.088), Trump beim G20-Gipfel (9-fach, 1.372). Reine Service-Erklärung lief schwach: Freistellungsauftrag bei ZDFheute 0,2-fach.
- Geld im Alltag zieht nur mit Überraschung: 10 Euro auf dem Weihnachtsmarkt, Urlaub 2027 ohne Ferien, 90.000 im Depot ohne Steuer.
- Kuriose Tagesmeldungen (Auto im Stuttgarter Bahntunnel) liefen bei drei Nachrichtenkonten gleichzeitig stark.
- Titelbild (80 starke gegen 80 schwache Reels): mehr als 7 Wörter (40 zu 15 %) und Zahl im Bild (24 zu 8 %) öfter bei starken, ohne Schrift (9 zu 22 %) und Gesicht (59 zu 74 %) seltener. Uhrzeit und Frage im Text: kein klarer Unterschied.- Erster Kommentar (Ivan, 22.12.): Jeder Auftrag bekommt das Feld "erster_kommentar": eine kurze Frage zum Thema, die zum Antworten einlädt (höchstens 150 Zeichen, neutral, jedes Mal anders, nicht die Frage aus der Caption). Wird nach dem Posten automatisch unter das Reel gesetzt.

## Test dieser Woche (immer nur eine Sache)
- Neugier-Modus (Ivan, 29.12.2026: 40 %, und man muss es sehen): vor jedem Skript `python3 engine/neugier.py vorschlag --id <id>` ausführen und das Ergebnis als Feld "experiment" übernehmen. Der Globus-Stil steht fest (Ivan, 02.01.2027), ausprobiert wird, wie erzählt wird: zwei von fünf Reels bekommen ein anderes Format (Zeitleiste, ein Ort, drei Länder, Duell, drei Punkte, Quiz). Das Skript nach der Anleitung bauen, Erfolgsmuster und Folgen-Hinweis bleiben. Eilmeldungen sind nie ein Experiment. In der Abschlussmeldung steht das Experiment ganz oben. Auswertung in state/experimente.md.

## Verlauf
- 2027-01-02: Fokus Geopolitik, beide Plätze täglich `welt`, Wochenrückblick am Sonntag entfällt (Ivan). Prüfen, sobald 10 neue Reels 24-Stunden-Zahlen haben.
- 2026-12-28: Erfolgsmuster und Sprechtext ohne Quellen als feste Regeln (Ivan). Hook- und Bild-Experimente pausieren. Prüfen, sobald 5 weitere Reels 24-Stunden-Zahlen haben.
- 2026-12-21: Datei angelegt.
- 2026-12-21: 2 Posts pro Tag, Neugier-Modus eingeführt (Ivan).
- KW 52: Bericht noch ohne Posts mit 24-Stunden-Zahlen, daher keine Muster. Test bleibt der Neugier-Modus.
- Teaser-Story (Ivan, 22.12.): Jeder Auftrag bekommt das Feld "story": {"text": "Hast du noch ein *Rezept* zu Hause?", "land": "DE"}. Nur anteasern, das Ergebnis nicht verraten, höchstens 90 Zeichen, ein Wort mit * hervorheben. "land" ist das Land, um das es geht. In der Sichtkontrolle auch drafts/<id>_story.jpg ansehen.
