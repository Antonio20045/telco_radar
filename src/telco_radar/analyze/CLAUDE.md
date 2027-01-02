# Analyse: LLM-Stufen

- 402 wird nie wiederholt, sondern als `LLMModelUnavailable` an den nächsten Anbieter der Kette gegeben.
- Eine leere Antwort heißt meist zu kleines `max_tokens`, weil die Denkspur mitzählt; Untergrenze je Stufe 16000.
- Jede Stufe holt ihr Modell aus `_modelle_fuer_anbieter()`; wer einen Anbieter ergänzt, prüft alle Aufrufer.
- `_als_text` in `meldungen/bewerten.py` ist eine Positivliste: ein neues Feld am `Item` erreicht die bewertende KI erst, wenn es dort steht.
- Stufen, deren Ergebnis an einer Karte hängt (etwa Übersetzung), laufen auf `berichtete_items()`, nicht auf `new_items`.
- Die Sprache wird nie auf der Überschrift erkannt, sondern auf Text ab 200 Zeichen. `py3langid.classify()` liefert eine Log-Wahrscheinlichkeit; Schwellen brauchen `norm_probs=True`.
- Meldungen werden nie gekappt, nur parallelisiert: Scheitert ein Stapel beim Bewerten, stehen seine Meldungen in `Urteil.ungelesen` und bleiben aus dem Seen-Store.
- Wer die Gliederung des Berichts ändert, ändert `meldungen/anweisungen.py` (`BERICHT`, `BERICHT_THEMENFELDER`) und `_mangel` in `meldungen/redaktion.py` gemeinsam.
- `config/ctm_fokus.yaml` sagt, was „für uns wichtig“ heißt, und steuert die Reihenfolge der Startseite.
