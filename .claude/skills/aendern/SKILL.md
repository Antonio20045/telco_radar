---
name: aendern
description: Ablauf für jede gewünschte Änderung an Website, Daten, Quellen oder Code von Telco Radar. Immer laden, sobald jemand sagt, was anders werden, dazukommen, wegfallen oder repariert werden soll, auch ohne das Wort „Code“.
---

# Eine Änderung vom Wunsch bis zur Website

Die Person, die den Wunsch hat, ist meist kein Entwickler. Sie schreibt einen Satz und sagt am Ende Ja. Alles dazwischen machst du. Sprich mit ihr Deutsch, in kurzen ganzen Sätzen und ohne Fachbegriffe. Frag nur, wenn zwei Lesarten zu sichtbar verschiedenen Ergebnissen führen.

Jeder Schritt mit „Helfer“ läuft in einem eigenen, frischen Subagenten, weil man die eigenen Fehler übersieht. Gib ihm den Wunsch im Wortlaut, den Plan mit der Absicht und seinen Abschnitt von hier, aber nicht deine Vermutungen. Er arbeitet nach der Absicht, auch in Fällen, die der Plan nicht nennt, und widerspricht, wenn der Plan an ihr vorbeigeht. Die Helfer laufen nacheinander; Git führst nur du.

## 1. Plan (du)

Bring zuerst `main` auf den neuesten Stand und leg einen Zweig an. Dann kläre am Code:

- Wozu will die Person das? Diese Absicht ist der erste Satz des Plans. Kannst du sie nicht sicher erkennen, frag nach.
- Woran sieht man von außen, dass es fertig ist? Keine Pixelwerte als Kriterium.
- Wo ist das heute gelöst, und gibt es dafür schon einen Weg im Repo? Den benutzt du.
- Was darf sich nicht ändern?

Der Plan ist höchstens eine halbe Seite. Mehr als etwa 300 Zeilen ohne Tests heißt: in mehrere Pull Requests teilen. Umbau und neues Verhalten kommen nie in denselben.

## 2. Gegenprüfung (Helfer, ändert nichts)

„Erfüllt dieser Plan die Absicht, woran scheitert er, und geht es einfacher? Prüf am Code. Nenne nur Einwände mit Datei und Zeile.“ Prüf jeden Einwand selbst nach und pass den Plan an.

## 3. Test (Helfer, ändert nur `tests/`)

Der Test entsteht vor dem Code. Bei neuem Verhalten ist er jetzt rot, und zwar an der fachlichen Erwartung, nicht an einem Importfehler. Bei einem reinen Umbau hält er das heutige Verhalten fest und ist vorher und nachher grün. Es gelten diese Regeln:

1. Der Name sagt als Satz, was jemand erlebt. Erwartete Werte kommen aus dem Wunsch, nie aus der Ausgabe des Codes.
2. So klein wie möglich und nur einmal: eine Tabelle aus Eingabe und Ergebnis, ein Browser nur, wenn das Verhalten erst dort entsteht.
3. Das Ergebnis zählt, nicht der Weg dorthin.
4. Eigener Code läuft echt, nur fremde Dienste werden nachgebaut.
5. Immer dasselbe Ergebnis: keine Uhrzeit, kein Netz, kein anderer Test.
6. Jemand hat ihn rot gesehen.
7. Ein Verhalten je Test, und die Meldung sagt, was erwartet war.

Ein Test prüft, ob Besucher etwas lesen, bedienen und erreichen können. Ob es schön ist, beurteilt ein Mensch am Bild. Gibt es für eine reine Textänderung kein Verhalten zu prüfen, entfällt der Test, und der Pull Request sagt das.

## 4. Bau (Helfer, ändert keine Tests aus Schritt 3)

Die einfachste Änderung, die den Test grün macht, an dem einen Ort, an den sie gehört. Kein zweiter Weg für etwas Vorhandenes. Hält der Helfer den Test für falsch, sagt er das, statt ihn zu ändern.

## 5. Prüfung (Helfer, ändert nichts)

Er bekommt Wunsch, Plan und `git diff origin/main` und fragt zuerst, ob die Änderung die Absicht erfüllt. Aufhalten dürfen nur: eine verfehlte Absicht, ein echter Fehler mit Beleg, ein zweiter Weg für etwas Vorhandenes, ein Kriterium ohne Test, wenn die Änderung dieses Verhalten berührt. Was unberührt bleibt, belegt der Vergleich unten, nicht ein zusätzlicher Test. Geschmack zählt nicht. Nach einer Korrektur prüft ein neuer Helfer noch einmal.

Vergleich die Website selbst: Bau sie am selben Tag mit dem Befehl aus `CLAUDE.md` („Site ohne Crawl und LLM“) einmal von `origin/main` in einem eigenen `git worktree` und einmal vom Zweig, dann `diff -rq`. Nur die gewollten Seiten dürfen abweichen.

## 6. Pull Request und Ja

Der Pull Request ist der einzige Ort, der Plan und Prüfung festhält: Wunsch, Lösung, was geprüft wurde, was offen ist. Warte auf den grünen Check `test`.

Zeig der Person dann Bilder vorher und nachher, am Schreibtisch und am Telefon (`scripts/schiess_screenshot.py --site <Ordner> --seite <Seite>`), sieh sie vorher selbst an, und frag in einem Satz, ob das so auf die Website soll. Ohne ihr Ja wird nicht gemergt.

## 7. Veröffentlichen

Nach dem Ja mit „Squash“ mergen. Render baut danach von selbst, meist in unter fünf Minuten. Fertig ist es erst, wenn das ausgelieferte HTML unter https://telco-radar.onrender.com die Änderung enthält; das prüfst du mit `curl`. Erst dann sagst du der Person, dass es live ist. Kommt nichts an, sag es ihr und nenne den Grund, zum Beispiel verbrauchte Bauminuten bei Render.

Ist die Änderung auf der Website falsch, nimmst du sie mit einem Revert-Pull-Request zurück.
