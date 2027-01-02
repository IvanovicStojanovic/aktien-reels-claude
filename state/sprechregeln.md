# Sprechregeln für die KI-Stimme (Pflicht vor jedem Skript)

Stand 25.12.2026, nach Ivans Rückmeldung "Formulierungen falsch betont". Quellen: Google-Leitfaden für Chirp-3-HD-Skripte (Satzzeichen steuern Pausen und Rhythmus, gesprächig schreiben, lange Sätze teilen, nach kleinen Änderungen neu anhören) und die deutsche Satzbetonung (Hauptakzent fällt auf das letzte Inhaltswort).

Die Stimme liest wie ein Vorleser: Jedes Satzende fällt ab, und das letzte Inhaltswort bekommt den Hauptakzent. Was nicht wie ein gesprochener Satz gebaut ist, klingt falsch. `engine/check.py` prüft die Regeln 2, 3 und 5 und meldet Fehler als "Stimme ...".

1. **Das Wichtigste ans Satzende.** "Dann muss sich Ricarda Lang *entschuldigen*." statt "Dann entschuldigt sich Ricarda *Lang*." Das neue Wort oder die Überraschung steht hinten, Bekanntes vorne.
2. **Ganze Sätze mit Verb.** Keine Schlagzeilen-Fetzen wie "Zollpause verlängert." oder "331 zu 0 Stimmen.". Kurze Schlagworte gehören ins Bild, nicht in den Sprechtext.
3. **Kein Doppelpunkt im Sprechtext.** Zitate stehen in indirekter Rede: "Lang schreibt, das sei eine blöde Aktion gewesen." Medien werden gar nicht gesprochen (Ivan, 28.12.): kein "laut dpa", kein "berichtet Reuters". Sie stehen im Feld `source` unten im Bild. Wer selbst spricht, wird genannt. Unbestätigtes bekommt "soll" oder "offenbar".
4. **Erzählen statt aufzählen.** Sätze verbinden mit und, aber, denn, deshalb, doch, und dann. Ein guter Satz hat 6 bis 14 Wörter. Zwei Mini-Sätze lieber zu einem verbinden.
5. **Fragen mit 3 bis 6 Wörtern**, mit Fragewort vorne: "Und wie reagiert sie darauf?". Nie Ein-Wort-Fragen wie "Warum?".
6. **Spannungspause mit drei Punkten:** "Ihre Antwort darauf... eine Therapie." Die Stimme macht dort eine echte Pause. Höchstens einmal pro Reel. Ein Gedankenstrich " - " gibt einen kurzen Bruch.
7. **Höchstens eine Zahl pro Satz, nie am Satzanfang.** "Das Repräsentantenhaus stimmte mit 331 zu 0 dafür."
8. **Kein Englisch und keine ungewohnten Abkürzungen.** Falsch klingende Wörter kommen in assets/aussprache.json (Umschrift) oder assets/aussprache_ipa.json (IPA, nur Google).
9. **Eine Szene wird am Stück gesprochen.** Die Beats einer Szene bilden zusammen einen Gedanken, damit die Betonung fließt. Ein Beat hat 1 bis 2 Sätze.
10. **Laut-Lese-Test:** Jeden Beat einmal laut lesen. Würde ein Mensch das in einem Video so sagen? Wenn nicht, umformulieren.

11. **Spannungsbogen (Ivan 25.12.: "rising Spannungsaufbau").** Das Skript steigt an statt gleichmäßig zu berichten:
    - Hook: Konflikt oder Folge in einem Satz, dann sofort eine offene Frage ("Und das hat Folgen.").
    - Mitte: jede Szene bringt eine neue Stufe. Überleitungen, die steigern: "Doch dann...", "Und es wird noch heikler.", "Jetzt kommt der eigentliche Knall."
    - Vor der Auflösung werden die Sätze kürzer (4 bis 7 Wörter), dann folgt die Pause mit "..." und die Pointe.
    - Danach nur noch ein ruhiger Satz, die Frage an die Zuschauer und der Folgen-Hinweis. Nach der Pointe nichts Neues mehr nachschieben.
12. **Keine Sätze gleicher Länge hintereinander.** Lang, kurz, mittel abwechseln. Drei gleich gebaute Sätze klingen wie eine Liste.
13. **Namen klingen wie in der Landessprache (Ivan 02.01.2027).** Gilt für Städte und Personen aus jedem Land. Die Namen in `assets/aussprache_namen.json` spricht die Stimme von selbst richtig, auch im Genitiv. Fehlt ein fremder Name, vor dem Abgeben die Lautschrift nachschlagen (`python3 engine/aussprache.py suchen "Name"`, sonst Duden oder eine andere verlässliche Quelle) und im Auftrag als `spec.aussprache` angeben, zum Beispiel `{"Tschassiw Jar": "ˈtʃasiu̯ ˈjar"}`. Nie raten. Dauerhaft wichtige Namen in die Datei eintragen. Feste deutsche Namen wie Moskau, Peking, Kiew und Warschau bleiben deutsch.

Beispiel (Ricarda-Lang-Reel, vorher → nachher):
- "Ein Witz über Merz." → "Ein Witz über Merz sorgt für Ärger."
- "Dann entschuldigt sich Ricarda Lang." → "Und jetzt muss sich Ricarda Lang entschuldigen."
- "Ricarda Lang antwortet laut dpa: Eine Therapie?" → "Ricarda Langs Antwort darauf... eine Therapie."
- "Lang schreibt auf X: Blöde Aktion, so sollten wir nicht miteinander umgehen." → "Auf X schreibt Lang, das sei eine blöde Aktion gewesen."
