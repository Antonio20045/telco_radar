"""Was die Belegzeile einer Preiszeile sagt: aus DEM Urteil, das auch die Quote liest.

Die Quote (``geraete_zeilenquote``) und das Beleg-Panel der Zeile
(``geraete_preisbeleg``) fragen beide ``geraete_zeilengegenprobe.zusammen``: die Belege
der Zeile aus Klick-Messung und Gegenprobe, der vollständige zuerst. Hier steht nur,
wie das Panel daraus seine EINE Zeile unter dem Bild macht (Live-Abnahme 24.11.2026:
Quote und Hinweis widersprachen sich, einmal nach jeder Seite). ``ordnet_zu`` heißt:
die Zeile hat einen Beleg, den die Quote zählt. Ein früherer Beleg zum selben Preis
(``frueher``) zählt nicht, die Zeile nennt ihn ehrlich. Rechnet nichts.
"""

from __future__ import annotations

from .geraete_belegbild import datum_de
from .geraete_zeilengegenprobe import HERKUNFT

SATZ_FRUEHER = "Beleg vom {datum} · Preis seither gleich"
SATZ_ANDERER_TAG = "Messung vom {datum}"
SATZ_ANDERES_BILD = "ein anderes Bild belegt die Zeile"
ZEIGT_NUR = "Messbild vom {datum} (nur {zeigt})"
ZEIGT_VOLL = "Beleg: Messbild vom {datum}"


def hat_beleg(belege: list[dict]) -> bool:
    """Zählt die Quote die Zeile? (EINE Antwort: ``geraete_zeilenquote.quote``)"""
    return any(b.get("vollstaendig", True) for b in belege)


def _klick(belege: list[dict]) -> dict | None:
    return next((b for b in belege if not b.get("herkunft")), None)


def _gezaehlt(belege: list[dict], konfig: dict) -> bool:
    """Ist DIESES Bild (Adresse, Streifen) ein Gegenprobe-Beleg, den die Quote zählt?"""
    return any(
        b.get("herkunft") == HERKUNFT
        and b.get("vollstaendig", True)
        and b["url"] == konfig["url"]
        and b["ausschnitt"] == konfig["ausschnitt"]
        for b in belege
    )


def beleglage(
    eintrag: dict,
    karte: dict,
    belege: list[dict],
    frueher: dict | None,
    grund: str,
) -> dict:
    """Der Beleg der Seite (``geraete_preisbeleg.beleg``) mit dem Urteil der Quote.

    ``konfig`` (das Bild der Gegenprobe): ``ordnet_zu`` ist nur wahr, wenn genau dieses
    Bild der Beleg ist, den die Quote zählt; jedes andere Bild trägt seinen Grund
    (``grund``: anderer Messtag, fehlende Angaben, sonst ``grund`` aus dem Urteil der
    Gegenprobe) und, hat die Zeile keinen Beleg, „kein Beleg dieser Zeile“
    (``zeile_belegt`` falsch). ``frueher`` nennt den früheren Beleg desselben Preises;
    nur ein VOLLSTÄNDIGES Messbild vom Messtag verdrängt ihn. ``zusatz`` (Messbild des
    Klick-Laufs) trägt ``text``: vollständig oder nur der Teil, den es zeigt; die
    Vorlage setzt es als Link in dieselbe Zeile. Zeigt die Seite ein Messbild, steht
    kein „Kein Screenshot“ dazu (``konfig_fehlt`` leer)."""
    konfig = eintrag["konfig"]
    zusatz = eintrag["zusatz"]
    klick = _klick(belege)
    if zusatz is not None and klick is not None:
        vorlage = ZEIGT_VOLL if klick.get("vollstaendig", True) else ZEIGT_NUR
        zusatz = {
            **zusatz,
            "text": vorlage.format(datum=zusatz["datum"], zeigt=klick.get("zeigt", "")),
        }
    tag = str(karte.get("abgerufen_am") or "")
    messbild_heute = (
        zusatz is not None
        and klick is not None
        and klick.get("vollstaendig", True)
        and bool(tag)
        and zusatz["datum"] == datum_de(tag)
    )
    if konfig is not None:
        ganz = konfig["ordnet_zu"]
        konfig = {
            **konfig,
            "ordnet_zu": _gezaehlt(belege, konfig),
            "zeile_belegt": hat_beleg(belege),
        }
        if ganz and not konfig["ordnet_zu"]:
            konfig.update(_warum(konfig, tag, frueher, grund, messbild_heute))
    ohne_bild = eintrag["konfig_fehlt"] if konfig is None and zusatz is None else ""
    return {**eintrag, "konfig": konfig, "zusatz": zusatz, "konfig_fehlt": ohne_bild}


def _warum(
    konfig: dict, tag: str, frueher: dict | None, grund: str, messbild_heute: bool
) -> dict:
    """Die eine Begründung unter einem Bild, das alles zeigt und doch nicht der gezählte
    Beleg ist (ein Bild mit Lücke trägt seinen Grund schon: ``konfig["grund"]``)."""
    if frueher is not None and frueher["url"] == konfig["url"]:
        if messbild_heute:
            return {"grund": SATZ_ANDERER_TAG.format(datum=datum_de(tag))}
        return {"frueher": SATZ_FRUEHER.format(datum=datum_de(frueher["datum"]))}
    if tag and datum_de(tag) != konfig["datum"]:
        return {"grund": SATZ_ANDERER_TAG.format(datum=datum_de(tag))}
    return {"grund": konfig["grund"] or grund or SATZ_ANDERES_BILD}
