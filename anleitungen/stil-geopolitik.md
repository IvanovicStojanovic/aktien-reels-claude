# Globus-Stil: der Standard für alle Reels (Ivan, 02.01.2027)

Ivan: "Desto mehr Animationen und Einschläge, desto besser. Das Video soll das globale Geschehen widerspiegeln. Das ist ganz wichtig." Und: "Wenn es um Boote geht, fahren Boote von A nach B, wenn es um Waffenlieferungen geht, sieht man, wie die über den Globus transportiert werden."

**Grundsatz: Was gesagt wird, passiert sichtbar auf dem Globus.** Beim Skript für jeden Satz fragen: Was bewegt sich hier, von wo nach wo? Sätze so schreiben, dass es etwas zu zeigen gibt.

## Was zu welchem Thema passt
| Im Satz geht es um | Animation |
|---|---|
| Raketen, Drohnen, Luftabwehr | `einschlaege` mit `art` rakete, drohne oder abfang |
| Schiffe, Öl, Häfen, Handel | `route` mit schiff oder tanker und fertigem Seeweg |
| Waffenlieferung, Militärhilfe | `route` mit waffen, transporter, panzer oder jet |
| Soldaten, Marine, Manöver | `route` mit kriegsschiff, hubschrauber, panzer, jet |
| Reise, Besuch, Abschiebung | `route` mit flugzeug |
| Warenexport, Lastwagen, Geld | `route` mit container, lkw oder geld |
| Zölle, Einreisestopp, Sanktionen | `mauer` um das Land |
| Gesperrte Meerenge, Blockade | `route` mit `"stopp": true` oder `sperre` |
| Gipfel, Verhandlung, Bündnis | `gipfel` |
| Zahlen im Vergleich | `saeulen` |
| Folgen für andere Länder | `welle` |
| Innenpolitik, ein Land im Mittelpunkt | `grenze` (kommt von selbst), besser: `welle`, `saeulen` oder eine passende `route` |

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
```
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
- Einschläge, Waffen, Militär, Sperren und gestoppte Schiffe nur, wenn ein Fakt Ereignis und Ort belegt: `"fakt": <Nummer>`. Bei Einschlägen muss der Ort im Fakt stehen.
- Nur "Explosionen gemeldet" heißt nicht "getroffen": dann so sprechen und den Einschlag nur am gemeldeten Ort zeigen.
- In diesen Szenen gehört "Karte: Grafik" in `source`.
- Keine Opfer, keine drastischen Details.

## Sichtkontrolle
Fährt das Fahrzeug über den richtigen Weg (Schiffe nur auf Wasser)? Stimmen Start und Ziel mit dem Satz überein? Sitzt jeder Einschlag am richtigen Ort? Ist nichts von Untertiteln oder Foto verdeckt?

Beispiele: `anleitungen/beispiel-geo.json` (Felder) und `proben/stil-globus-test.json` (alle Animationen).
