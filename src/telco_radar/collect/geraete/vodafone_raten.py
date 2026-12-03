"""Vodafone: XS und S gibt es nicht mit 36 Raten.

BEFUND 23.11.2026 (Beleg `docs/belege/vodafone-36-raten-2311/`)
---------------------------------------------------------------
Die Tarifschnittstelle `glados/v2/tariff/v2/hardware` nennt zu Mobil XS und S je
12, 24 und 36 Monate Ratenlaufzeit, auch mit `financingDuration=36` und
`virtualItemId=267,268,271`. Die Produktseite verkauft XS und S nicht mit 36
Raten. Im Konfigurator (Galaxy S26 256 GB, 23.11.2026) steht bei der Ratenwahl,
WOERTLICH:

    „Du kannst Dein Smartphone nicht in 36 Raten zahlen, wenn Du den Tarif
    GigaMobil XS oder S waehlst. Du willst in 36 Raten zahlen? Waehl den Tarif M,
    L oder XL.“

    „In den Tarifen GigaMobil XS und S kannst Du Dein Smartphone nicht in 36
    Raten zahlen. Du willst den Tarif XS oder S? Waehl 24 oder 12 Raten.“

Dieselben Saetze gibt es fuer die Young-Tarife („GigaMobil Young XS und S“) und
fuer Gigakombi; sie stehen als versteckte Meldungen (`ws10-is-hidden`, Kennungen
`device-details-*duration-notification`) im HTML jeder Produktseite und der
Tarifuebersicht.

WOHER DIE REGEL KOMMT - UND WO SIE NICHT STEHT
----------------------------------------------
* Die Schnittstelle traegt KEIN Merkmal: Mobil XS und S haben mit 36 Monaten
  dieselben Felder wie XL (`virtualItemId` 267, 268, 271; `financingDuration` 36).
* Das Skriptbuendel `device-details.bundle.js` (und `core.js`, `vendor.js`,
  `flyout.bundle.js`, `global-page-options.js`) nennt die Kennungen der
  Meldungen nirgends und schaltet sie nicht ein; die Auswahl der Ratenlaufzeiten
  (`zL`, `Ble`) liest nur die Laufzeiten der Preisantwort. Welcher Code die
  Meldung zeigt, wurde nicht gefunden.
* Maschinenlesbar ist damit nur der Meldungstext selbst, der Tarifgroessen nennt
  (`hinweise`). Die Regel wird aus ihm gelesen; steht er auf keiner der beiden
  gelesenen Seiten, gilt die zuletzt belegte Regel (`KEINE_36_RATEN_GROESSEN`),
  und der Lauf nennt das unter `regel_36_raten_nicht_belegt` (`nicht_belegt`) -
  ein Ende der Regel faellt so auf, statt stillschweigend Angebote zu streichen
  oder zu behalten.

Die Groesse wird ueber die `virtualItemId` zum Tarif (`TARIFE_JE_GROESSE`), nie
ueber den Namen. Fundstelle der Tabelle: `device-details.bundle.js`, Konstanten
`Hn` (Young 138-142) und `$n` (Mobil 2026: 267-271; GigaMobil 2024: 133-137).
"""

from __future__ import annotations

import html as _html
import re

from ...vodafone_angebot import KEINE_36_RATEN_GROESSEN, RATENLAUFZEIT_GESPERRT

KANAL_CONSUMER = "consumer"
KANAL_YOUNG = "young"
"""Kanalnamen der Produktseite (`sailsPageOptions`, `additionalPageOptions`)."""


TARIFE_JE_GROESSE: dict[str, dict[str, tuple[str, ...]]] = {
    KANAL_CONSUMER: {
        "XS": ("267", "133"),
        "S": ("268", "134"),
        "M": ("269", "135"),
        "L": ("270", "136"),
        "XL": ("271", "137"),
    },
    KANAL_YOUNG: {
        "XS": ("138",),
        "S": ("139",),
        "M": ("140",),
        "L": ("141",),
        "XL": ("142",),
    },
}
"""`virtualItemId` je Kanal und Groesse (`device-details.bundle.js`: `$n`, `Hn`)."""

_GROESSE = r"(?:XS|S|M|L|XL)"
_SATZ_RE = re.compile(r"[^.?!<>]*nicht in 36 Raten zahlen[^.?!<>]*")
_TARIF_RE = re.compile(
    rf"Tarifen?\s+GigaMobil(?P<young>\s+Young)?\s+(?P<erste>{_GROESSE})\b"
    rf"(?:\s+(?:und|oder)\s+(?P<zweite>{_GROESSE})\b)?"
)

Hinweise = dict[str, frozenset]
"""Kanal -> Groessen, die ein Meldungstext der Seite von 36 Raten ausnimmt."""


def hinweise(seite: str | None) -> Hinweise:
    """Die Groessen, die die Meldungstexte der Seite von 36 Raten ausnehmen, je Kanal.

    Gelesen werden nur Saetze mit „nicht in 36 Raten zahlen“, die einen Tarif
    „GigaMobil [Young] <Groesse> [und|oder <Groesse>]“ nennen. Ein Kanal ohne
    solchen Satz fehlt im Ergebnis (nicht gelesen), er steht nie leer darin.
    """
    text = re.sub(r"\s+", " ", _html.unescape(seite or "").replace("\xa0", " "))
    gelesen: dict[str, set] = {}
    for satz in _SATZ_RE.findall(text):
        for treffer in _TARIF_RE.finditer(satz):
            kanal = KANAL_YOUNG if treffer.group("young") else KANAL_CONSUMER
            gelesen.setdefault(kanal, set()).update(
                g for g in (treffer.group("erste"), treffer.group("zweite")) if g
            )
    return {kanal: frozenset(gr) for kanal, gr in gelesen.items()}


def vereint(*lesungen: Hinweise) -> Hinweise:
    """Die Hinweise mehrerer Seiten eines Laufs; je Kanal die Vereinigung."""
    out: dict[str, frozenset] = {}
    for lesung in lesungen:
        for kanal, groessen in lesung.items():
            out[kanal] = out.get(kanal, frozenset()) | groessen
    return out


def keine_36_raten(gelesen: Hinweise) -> tuple[frozenset, bool]:
    """(Tarif-IDs ohne 36 Raten, ob jeder Kanal seinen Text auf der Seite hatte).

    Ein Kanal, dessen Text gelesen wurde, gilt mit den dort genannten Groessen;
    fehlt er, gilt `KEINE_36_RATEN_GROESSEN` - und das Ergebnis ist „nicht belegt“.
    """
    ids: set = set()
    belegt = True
    for kanal, je_groesse in TARIFE_JE_GROESSE.items():
        groessen = gelesen.get(kanal)
        if not groessen:
            groessen = frozenset(KEINE_36_RATEN_GROESSEN)
            belegt = False
        for groesse in groessen:
            ids.update(je_groesse.get(groesse, ()))
    return frozenset(ids), belegt


def ist_gesperrt(
    tarif_id: str | None, laufzeit: int | None, keine_36: frozenset
) -> bool:
    """Ist das Angebot (Tarif, Ratenlaufzeit) auf der Produktseite nicht waehlbar?"""
    return laufzeit == RATENLAUFZEIT_GESPERRT and str(tarif_id) in keine_36
