# Globus-Stil: der Standard für alle Reels (Ivan, 02.01.2027)

Ivan: "Desto mehr Animationen und Einschläge, desto besser. Das Video soll das globale Geschehen widerspiegeln. Das ist ganz wichtig." Und: "Wenn es um Boote geht, fahren Boote von A nach B, wenn es um Waffenlieferungen geht, sieht man, wie die über den Globus transportiert werden."

**Grundsatz: Was gesagt wird, passiert sichtbar auf dem Globus.** Beim Skript für jeden Satz fragen: Was bewegt sich hier, von wo nach wo? Sätze so schreiben, dass es etwas zu zeigen gibt. Ein Satz mit Animation hat mindestens 6, besser 8 Wörter, sonst ist er vorbei, bevor man sie sieht.

Der Globus sieht realistisch aus: Satellitenfarben, Sonne, Wolken und eine Nachtseite (Ivan, 02.01.2027). Dafür ist im Auftrag nichts nötig, der Schalter ist `globus` in `config.json`.

## Was zu welchem Thema passt
| Im Satz geht es um | Animation |
|---|---|
| Raketen, Drohnen, Explosion, Anschlag | `einschlaege` mit `art` rakete, ballistisch, drohne, explosion oder abfang |
| Luftabwehr, Schutzschirm | `luftabwehr` |
| Bodentruppen rücken vor, Offensive | `vormarsch` (Landfahrzeug oder soldaten) |
| Frontlinie, Artillerie, Gefechte | `front` |
| Truppen sammeln sich, Manöver, Verlegung | `aufmarsch` (soldaten, panzer, jet, kriegsschiff), `route` |
| Besetztes oder umstrittenes Gebiet | `gebiet` |
| Raketentest, Raketenstart | `start` |
| Atomtest, Atomkraftwerk, Atomanlage | `atom` mit `modus` test, anlage oder bunker |
| Spionage, Satellitenbilder, Aufklärungsdrohne | `aufklaerung` |
| Seeblockade | `blockade` oder `route` mit `"stopp": true` |
| Gesperrte Meerenge, geschlossener Grenzübergang | `sperre` |
| Exportverbot, Flugverbot, Embargo | `sperre` mit `figur` (chip, flugzeug, fass, getreide, ...) |
| Zölle, Einreisestopp, Sanktionen | `mauer` um das Land |
| Waffenlieferung, Militärhilfe | `route` mit waffen, transporter, panzer, haubitze, raketenwerfer, jet |
| Marine, Flugzeugträger, U-Boot | `route` mit kriegsschiff, traeger, uboot |
| Handel, Häfen, Öl, Flüssiggas | `route` mit schiff, tanker, lng und fertigem Seeweg; zug, lkw an Land |
| Waren und Rohstoffe | `route` mit container, chip, getreide, fass, goldbarren, geld |
| Reise, Besuch, Abschiebung | `route` mit flugzeug |
| Flucht, Evakuierung | `route` mit menschen, boot, bus |
| Hilfsgüter | `abwurf`, `route` mit hilfe, `figur` zelte |
| Pipeline, Gasstopp, Leck, Sabotage | `pipeline`, mit `stopp` oder `leck` |
| Hackerangriff, Internetausfall | `cyber` |
| Stromausfall, zerstörtes Netz | `stromausfall` |
| Demonstration, Streik, Unruhen | `protest` |
| Putsch, Regierungssturz | `putsch` |
| Wahl, Abstimmung | `wahl`, Ergebnisse als `saeulen` |
| Gipfel, Verhandlung | `gipfel` |
| Vertrag, Handelsabkommen | `abkommen` |
| Bündnis, NATO, Koalition | `buendnis` |
| Waffenruhe, Friedensschluss | `waffenruhe` |
| Urteil, Gericht, Gesetz | `figur` hammer, dokument, parlament |
| Rede, Ankündigung, Warnung | `figur` podium, megafon |
| Erdbeben, Sturm, Flut, Waldbrand, Vulkan | `katastrophe` mit `typ` |
| Seuche, Krise greift über | `ausbreitung` |
| Preis, Kurs, Inflation | `kurs` mit `figur` (fass, goldbarren, getreide, geld, chip) und `richtung` |
| Fabrik, Hafen, Raffinerie, Staudamm, Radar | `figur` mit dem Namen |
| Zahlen im Vergleich | `saeulen` |
| Folgen für andere Länder | `welle` |
| Innenpolitik, ein Land im Mittelpunkt | `grenze` (kommt von selbst), besser: `figur`, `welle` oder `saeulen` |

## Die Felder je Satz (beat)
`"animation"` ist eine Liste mit höchstens zwei Einträgen. Orte sind Kürzel (`"CN"`, `"EU"`) oder `[Länge, Breite]`.
```json
{"art": "route", "von": "CN", "nach": "DE", "fahrzeug": "schiff", "ueber": "asien-europa"}
{"art": "route", "von": "US", "nach": "UA", "fahrzeug": "waffen", "anzahl": 4, "fakt": 2}
{"art": "route", "von": "IR", "nach": "CN", "fahrzeug": "tanker", "ueber": "hormus", "stopp": true, "fakt": 3}
{"art": "mauer", "land": "US"}
{"art": "sperre", "ort": [56.3, 26.5], "text": "Hormus", "fakt": 3}
{"art": "gipfel", "ort": [6.1, 46.2], "laender": ["US", "RU", "UA"], "text": "Genf"}
{"art": "saeulen", "werte": [{"land": "CN", "wert": "98 %", "hoehe": 98}, {"land": "JP", "wert": "2 %", "hoehe": 2}]}
{"art": "welle", "von": "IR", "nach": ["DE", "FR"]}
{"art": "sperre", "ort": [104, 35], "figur": "chip", "text": "Exportstopp", "fakt": 1}
{"art": "vormarsch", "von": [39.5, 50.5], "nach": [35.5, 48.5], "fahrzeug": "panzer", "text": "Donezk", "fakt": 2}
{"art": "front", "linie": [[37.9, 50], [37.6, 48.9], [36.5, 47.4]], "text": "Ostukraine", "fakt": 2}
{"art": "aufmarsch", "ort": [30, 52.6], "fahrzeug": "soldaten", "anzahl": 6, "gegen": "UA", "text": "Belarus", "fakt": 2}
{"art": "luftabwehr", "ort": [34.9, 31.9], "text": "Tel Aviv", "fakt": 2}
{"art": "blockade", "linie": [[119, 24.8], [118.9, 22.8], [120.3, 21.2]], "text": "Taiwan", "fakt": 2}
{"art": "start", "ort": [125.7, 39.5], "nach": [139, 42], "text": "Pjöngjang", "fakt": 2}
{"art": "aufklaerung", "ort": [51.7, 33.7], "fahrzeug": "satellit", "text": "Natans", "fakt": 2}
{"art": "gebiet", "punkte": [[38.5, 49.8], [40, 49], [35, 46.2]], "text": "Besetzt", "fakt": 2}
{"art": "cyber", "land": "DE", "von": "RU", "fakt": 2}
{"art": "stromausfall", "land": "ES", "fakt": 2}
{"art": "protest", "ort": [2.3, 48.9], "text": "Paris", "fakt": 2}
{"art": "putsch", "land": "NE", "ort": [2.1, 13.5], "text": "Niamey", "fakt": 2}
{"art": "wahl", "land": "US"}
{"art": "waffenruhe", "laender": ["IL", "LB"], "fakt": 2}
{"art": "abkommen", "laender": ["EU", "IN"], "text": "Freihandel"}
{"art": "buendnis", "laender": ["DE", "FR", "PL", "GB"]}
{"art": "pipeline", "von": [28.7, 60.5], "nach": [13.6, 54.1], "ueber": [[24, 59.6], [17, 55.5]], "inhalt": "gas", "stopp": true, "fakt": 2}
{"art": "atom", "ort": [34.6, 47.5], "modus": "anlage", "text": "Saporischschja", "fakt": 2}
{"art": "katastrophe", "typ": "erdbeben", "ort": [37, 37.2], "text": "Gaziantep", "fakt": 2}
{"art": "ausbreitung", "von": "CN", "nach": ["JP", "IN"], "figur": "virus"}
{"art": "abwurf", "ort": [34.4, 31.4], "text": "Gaza"}
{"art": "kurs", "ort": [45, 24], "figur": "fass", "richtung": "hoch", "text": "8 Prozent"}
{"art": "figur", "ort": [4.3, 52.1], "figur": "hammer", "text": "Den Haag"}
```
- `linie` bei `blockade` und Wegpunkte von Schiffen liegen auf dem Meer, `front` und `vormarsch` auf Land. `cyber` mit `von` nur, wenn der Ursprung belegt ist.
- `"radius"` (in Grad) bei `katastrophe`, `luftabwehr`, `start` und anderen Ortsszenen macht den Ausschnitt größer oder kleiner, ein Hurrikan etwa 5 bis 7.
- Fahrende Figuren: abfangrakete, aufklaerer, ballistisch, bomber, boot, bus, container, drohne, flugzeug, haubitze, hubschrauber, jet, kiste, kriegsschiff, lkw, lng, menschen, militaerlkw, panzer, rakete, raketenwerfer, schiff, soldaten, tanker, traeger, transporter, uboot, zug. Feste Figuren für `figur`, `kurs` und `sperre`: akw, bunker, chip, dokument, fabrik, fass, gebaeude, geld, getreide, goldbarren, hafen, hammer, hilfe, luftabwehr, megafon, parlament, podium, protest, radar, raffinerie, satellit, schloss, server, sperre, staudamm, strommast, taube, virus, vulkan, wahlurne, zelte. Neue Figur: in `engine/figuren3d/modelle.js` bauen und mit `engine/figuren3d/rendern.cjs` rendern.
- Seewege: `asien-europa`, `asien-europa-kap`, `asien-usa`, `golf-asien`, `golf-europa`, `hormus`, `usa-europa`, `schwarzes-meer`, `ostsee`. Die Richtung ergibt sich aus `von` und `nach`. Andere Strecken als Wegpunkte auf dem Meer: `"ueber": [[lon, lat], ...]`.
- `"einschlaege"`: `[{"text": "Teheran", "lon": 51.4, "lat": 35.7, "von": [34.8, 31.5], "art": "rakete", "seite": "rechts", "fakt": 2}]`. Der Einschlag kommt genau dann, wenn der Ortsname gesprochen wird. Ohne `von` kommt das Geschoss von oben (Startort unbekannt). `abfang` = Blitz in der Luft.
- `"text"` und Werte stehen im Bild und müssen in derselben Szene gesprochen werden.
- `"ort"`: `{"land": "CN"}`, mit `"lon"`/`"lat"` für eine Stadt, mit `"pfeil": "EU"` für eine Verbindung. Ohne Angabe gilt der Ort des Satzes davor.
- `"schild"`: `{"text": "Scott Bessent", "sub": "US-Finanzminister", "land": "US"}`. `"zahl"`: `"98 %"`, muss gesprochen werden. `"wichtig"`: ein bis zwei Wörter, die farbig werden.

## Echte Bilder
Nur an besonderen Stellen, zusätzlich zur Animation: die bekannte Person im Hook und ein bis drei weitere Fotos. Steht ein Foto im selben Satz wie eine Animation, wird es klein unten rechts gezeigt.
- `"foto"`: `{"commons": "File:..."}`, Personen als `{"wiki": "Name", "person": true}`.
- `"objekt"`: Gebäude oder Gegenstand, freigestellt auf der Karte: `{"commons": "File:...", "lon": 116.4, "lat": 39.9}`. Gebäude vor blauem Himmel mit `"himmel": true` und `"ausschnitt": [links, oben, rechts, unten]`. Nie Personen.
- Gibt es kein sicher passendes Foto, lieber nur animieren.

## Pflicht (prüft engine/check.py)
- Mindestens die Hälfte der Sätze mit `animation` oder `einschlaege`, mindestens zwei verschiedene je Reel (`config.json` → `animationen`). Bei EIL ist das nur ein Hinweis.
- Einschläge, Waffen, Militär, Sperren, gestoppte Schiffe, Lecks und alle Ereignisse (Liste `EREIGNIS` in `engine/animation_regeln.py`: Vormarsch, Front, Cyberangriff, Protest, Putsch, Katastrophe, Waffenruhe und weitere) nur, wenn ein Fakt Ereignis und Ort belegt: `"fakt": <Nummer>`. Bei Einschlägen muss der Ort im Fakt stehen.
- Nur "Explosionen gemeldet" heißt nicht "getroffen": dann so sprechen und den Einschlag nur am gemeldeten Ort zeigen.
- In diesen Szenen gehört "Karte: Grafik" in `source`.
- Keine Opfer, keine drastischen Details.

## Sichtkontrolle
Fährt das Fahrzeug über den richtigen Weg (Schiffe nur auf Wasser)? Stimmen Start und Ziel mit dem Satz überein? Sitzt jeder Einschlag am richtigen Ort? Ist nichts von Untertiteln oder Foto verdeckt?

Beispiele: `anleitungen/beispiel-geo.json` (Felder) und `proben/stil-globus-test.json` und `proben/stil-globus-test-2.json` (Animationen).
