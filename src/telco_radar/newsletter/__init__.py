"""Der Newsletter - ein AUSSPIELKANAL, kein vierter Anwendungsfall.

Das ist die wichtigste Abgrenzung dieses Pakets, weil sie den teuersten
Fehler verhindert: einen zweiten redaktionellen Apparat zu bauen, der eigene
Texte schreibt und dann zwangslaeufig irgendwann etwas anderes sagt als die
Website. Drei Regeln, in der Umsetzung nicht verhandelbar:

  * **Keine neuen Inhalte.** Die Mail enthaelt ausschliesslich Textbausteine,
    die im Bericht schon stehen. Was in der Mail steht, steht wortgleich auf
    der Seite. `tests/test_newsletter_render.py` haelt jeden inhaltstragenden
    Block gegen das Quell-JSON.
  * **Kein Modellaufruf pro Empfaenger.** Ein Verteiler mit 200 Personen
    kostet sonst 200 Editor-Laeufe, dauert laenger als der Radar-Lauf selbst
    und erzeugt 200 leicht verschiedene Wahrheiten. Die Mail ist eine
    Auswahl- und Formatierungsaufgabe.
  * **Die Mail ist ein Anreisser, nicht der Bericht.** Ziel jeder Ausgabe ist
    der Klick auf die Seite.

Aufbau des Pakets:

  `quelle.py`   Bericht und Promo-Aktionen als einheitliche Eintraege.
  `filters.py`  Was bekommt wer? Die vier Dimensionen, die Stichwoerter
                und die Verknuepfungsregel.
  `render.py`   Aus Bericht + Treffern werden HTML und Text.

Verschickt wird noch nichts; der Versand kommt ueber Power Automate.
Ansehen: `PYTHONPATH=src python scripts/preview_newsletter.py`.
"""
