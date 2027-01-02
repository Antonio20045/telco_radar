"""Vorsortieren: Die billige KI wirft Unwichtiges weg, bevor die gute liest.

Was hier fällt, gilt als gelesen und kommt nicht wieder. Deshalb fällt nur, was die
KI klar verneint. Was den deutschen Markt betrifft, sieht sie gar nicht erst;
scheitert sie oder wird die Zeit knapp, geht alles ungefiltert weiter.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..models import Item
from ..textwerkzeug import extract_json
from .ereignisse import Frage

log = logging.getLogger(__name__)

STAPEL = 50
TEXT_ZEICHEN = 400
STICHPROBE = 20
MINDESTZEIT = 60.0
"""Sekunden; mit weniger fängt das Vorsortieren nicht an."""
_NEIN = {"false", "nein", "no", "0", "verwerfen", "drop", "raus"}

Bereiche = dict[str, list[Item]]
"""Je Region oder Themenfeld die Meldungen."""

_ANWEISUNG = """\
Du bist die VORSORTIERUNG eines Wettbewerbs-Radar-Dienstes fuer einen deutschen
Netzbetreiber. Du bewertest NICHTS und fasst NICHTS zusammen - du entscheidest
nur, ob eine Meldung dem Analysten ueberhaupt vorgelegt wird.

Du bekommst eine nummerierte JSON-Liste (nr, titel, quelle, text). "text" ist
der Anfang des Artikels und kann leer sein.

VERWIRF eine Meldung NUR, wenn sie eindeutig in eine dieser vier Gruppen faellt:
- reines Boilerplate: Personalien, Sponsoring, Auszeichnungen, ESG-,
  Nachhaltigkeits- und Diversity-Prosa, Termin- und Kalenderhinweise
- Kapitalmarkt-Formalia: Hauptversammlung, Stimmrechtsmitteilung,
  Pflichtveroeffentlichung, "8-K Current report", "Monthly Return" - Meldungen
  ohne eigene Aussage
- Zulieferer- oder Agentur-PR ohne erkennbare Marktfolge: Messeauftritte,
  Whitepaper- und Studienwerbung, Lob des eigenen Produkts ohne Kunde,
  Preis oder Datum
- Ratgeber-, SEO- und Blogtexte: "die 10 besten ...", "so richten Sie ...",
  "was ist eigentlich ...", Vergleichs- und Listicle-Seiten

BEHALTEN ist der Standard, und im Zweifel wird BEHALTEN. Behalte insbesondere
alles, was einen Preis, einen Tarif, ein Geraet, einen Marktstart, eine
Uebernahme, eine regulatorische Entscheidung oder eine Netzfunktion nennt, die
ein Endkunde merkt - auch wenn der Absender klein ist oder die Meldung regional
wirkt. OB eine Meldung wichtig ist, entscheidet der Analyst nach dir, nicht du.

Antworte AUSSCHLIESSLICH mit einem JSON-Array, ein Objekt je Meldung:
[{"nr": <Nummer aus der Eingabe>, "behalten": true, "grund": "<3-5 Woerter>"}]
Jede Nummer der Eingabe kommt genau einmal vor. Kein weiterer Text.
"""


def sortiere_vor(
    bereiche: Bereiche,
    settings: dict[str, Any],
    frage: Frage,
    geschuetzt: Callable[[str], bool],
    laufzeit: Callable[[], float],
) -> tuple[Bereiche, dict[str, Any]]:
    """Die Bereiche ohne Unwichtiges und die Bilanz; leer heißt, es lief nicht.

    ``geschuetzt`` sagt zu einem Text, ob er den deutschen Markt betrifft,
    ``laufzeit``, wie viele Sekunden der ganze Lauf schon dauert. Ein Bereich, aus dem
    nichts übrig bleibt, fällt weg.
    """
    if not bereiche or not settings.get("vorsortierung_enabled", True):
        return bereiche, {}
    schluss = _schluss(settings, laufzeit())
    if schluss is None:
        return bereiche, {}

    def offen(m: Item) -> bool:
        return not geschuetzt(f"{m.operator or ''} {m.title} {m.summary}")

    stapel = []
    for meldungen in bereiche.values():
        fragen = [(nr, m) for nr, m in enumerate(meldungen) if offen(m)]
        stapel += [dict(fragen[n : n + STAPEL]) for n in range(0, len(fragen), STAPEL)]

    def pruefe(teil: dict[int, Item]) -> dict[int, str] | str:
        if laufzeit() >= schluss:
            return "frist_batches"
        try:
            return _unwichtige(teil, frage)
        except Exception as exc:  # noqa: BLE001 - der Stapel geht ungefiltert weiter
            log.warning("%d Meldungen nicht vorsortiert: %.160s", len(teil), exc)
            return "fehler_batches"

    with ThreadPoolExecutor(max(1, int(settings.get("llm_max_workers", 4)))) as pool:
        antworten = list(pool.map(pruefe, stapel))
    weg = [
        (teil[nr], grund)
        for teil, antwort in zip(stapel, antworten, strict=True)
        if isinstance(antwort, dict)
        for nr, grund in sorted(antwort.items())
    ]
    kennungen = {m.id for m, _ in weg}
    uebrig = {
        bereich: behalten
        for bereich, meldungen in bereiche.items()
        if (behalten := [m for m in meldungen if m.id not in kennungen])
    }
    angeboten = sum(map(len, bereiche.values()))
    geprueft = sum(map(len, stapel))
    return uebrig, {
        "angeboten": angeboten,
        "durchlass": angeboten - geprueft,
        "geprueft": geprueft,
        "verworfen": len(weg),
        "behalten": angeboten - len(weg),
        "batches": len(stapel),
        "fehler_batches": antworten.count("fehler_batches"),
        "frist_batches": antworten.count("frist_batches"),
        "stichprobe": [
            {"titel": m.title[:120], "quelle": m.source_name, "grund": grund}
            for m, grund in weg[:STICHPROBE]
        ],
    }


def lesetext(meldung: Item) -> str:
    """Der längste Text, den die Quelle mitgeliefert hat."""
    return max(meldung.summary.strip(), meldung.volltext.strip(), key=len)


def _schluss(settings: dict[str, Any], jetzt: float) -> float | None:
    """Bis zu welcher Laufzeit sortiert wird; ``None`` heißt nicht anfangen.

    Die Reserve gehört dem Veröffentlichen: Überzieht das Vorsortieren, kostet das
    den ganzen Bericht.
    """
    ende = float(settings.get("job_frist_sekunden", 3000)) - float(
        settings.get("veroeffentlichung_reserve_sekunden", 420)
    )
    if ende - jetzt < MINDESTZEIT:
        log.warning("Nicht vorsortiert, der Lauf hat kaum noch Zeit")
        return None
    return min(ende, jetzt + float(settings.get("vorsortierung_frist_sekunden", 480)))


def _unwichtige(teil: dict[int, Item], frage: Frage) -> dict[int, str]:
    """Die Nummern, zu denen die KI klar nein sagt, mit ihrem Grund."""
    zeilen = [
        {
            "nr": nr,
            "titel": m.title,
            "quelle": m.source_name,
            "text": lesetext(m)[:TEXT_ZEICHEN],
        }
        for nr, m in teil.items()
    ]
    text = f"{len(teil)} Meldungen:\n{json.dumps(zeilen, ensure_ascii=False)}"
    antwort = extract_json(frage(_ANWEISUNG, text))
    if isinstance(antwort, dict):  # manche KI packt die Liste in einen Umschlag
        antwort = next((w for w in antwort.values() if isinstance(w, list)), [])
    unwichtig = {}
    for zeile in antwort if isinstance(antwort, list) else []:
        try:
            nr = int(zeile["nr"])
        except (KeyError, TypeError, ValueError):
            continue
        if nr in teil and str(zeile.get("behalten")).strip().lower() in _NEIN:
            unwichtig[nr] = " ".join(str(zeile.get("grund") or "").split())[:80]
    return unwichtig
