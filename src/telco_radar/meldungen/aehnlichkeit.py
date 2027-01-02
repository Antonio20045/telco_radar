"""Woran man erkennt, dass zwei Meldungen vom selben Ereignis berichten.

Verglichen werden die Überschriften: gemeinsame Worte, gemeinsame Zahlen und die
Firma, um die es geht. Was in jeder achten Meldung vorkommt, unterscheidet nichts
und zählt deshalb nicht als Name.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from ..models import Item

SICHER_AB = 0.50
SICHER_MIT_ZAHL_AB = 0.16
ZWEIFEL_AB = 0.12
"""Anteil gemeinsamer Worte an der kürzeren Überschrift."""
MIND_SELTEN = 3
TITELWORT_HOECHSTENS = 40
"""Bei 900 Meldungen kämen sonst „network“ und „mobile“ als seltene Worte durch."""

Worte = frozenset[str]

_WORT = re.compile(r"[a-z0-9äöüß]+")
_TITELWORT = re.compile(r"[A-Za-zÄÖÜäöü][\w&.\-]+")
_ENDUNG = re.compile(r"(?<=.{4})(?:en|es|er|s)$")
_ZAHL = re.compile(
    r"(\d+(?:[.,]\d+)*)\s*[-\s]?\s*"
    r"(gw|mw|kw|tb|gb|mb|gbit|mbit|mhz|ghz|khz|mrd|mio|bn|billion|billionen|"
    r"milliarden|millionen|million|prozent|%|eur|euro|€|usd|dollar|\$)?",
    re.I,
)
_EINHEIT = {
    "€": "eur",
    "euro": "eur",
    "$": "usd",
    "dollar": "usd",
    "milliarden": "mrd",
    "millionen": "mio",
    "million": "mio",
    "billion": "mrd",
    "billionen": "mrd",
    "bn": "mrd",
    "prozent": "%",
}
_FUELLWORTE = frozenset(
    _WORT.findall("""
    after als amid and announced announcement announces are auch auf aus aux avec
    before bei beim com con dans das dass dei del della delle dem den der des die
    durch ein eine einem einen eines for from fuer für gegen haben has hat have ihre
    ihren into ist its kann koennen können las launch launches les los mais mehr mit
    more nach nel neue neuen neuer neues new nicht não oder over para plan plans por
    pour que report reports said says sein seine seinen sich sind sobre sul sur sus
    than that the this ueber una unas und unos unter vom von was werden were wie
    will wird with zum zur über
    """)
)
_KEIN_NAME = frozenset(
    _WORT.findall("""
    achiev achieves add adds and bet bets billion boost boosts broadband business
    cloud company consumer corp customer customers cut cuts data digital drive
    drives enabl enables enhanc enhances expand expands eye eyes first for global
    gmbh group growth help helps how inc industry integrat integrates international
    internet interview invest invests jump jumps launch launches make makes market
    million mobile more move moves network networks new news next partner partners
    platform plot plots put puts report reports revenue rise rises scale select
    selects service services sign signs soar soars solution solutions target targets
    team teams technologies technology telecom telecoms the unveil unveils update
    video week what why wireless with year
    """)
)
"""Englische Überschriften schreiben auch Tätigkeitsworte groß."""


@dataclass(frozen=True)
class Merkmale:
    """Was von einer Meldung für den Vergleich gebraucht wird."""

    quelle: str
    worte: Worte
    zahlen: Worte
    betreiber: Worte
    namen: Worte
    seltene_worte: Worte


def merkmale(meldungen: list[Item]) -> list[Merkmale]:
    """Die Merkmale jeder Meldung; was selten ist, entscheidet der ganze Stapel."""
    achtel = len(meldungen) // 8
    titelworte = [worte(m.title) for m in meldungen]
    seltene_namen = _nur_seltene([namen(m) for m in meldungen], achtel)
    seltene_worte = _nur_seltene(titelworte, min(TITELWORT_HOECHSTENS, achtel))
    return [
        Merkmale(
            quelle=m.source_name,
            worte=titelworte[n],
            zahlen=_zahlen(f"{m.title} {m.summary[:400]}"),
            betreiber=worte(m.operator or "", ausser=_KEIN_NAME),
            namen=seltene_namen[n],
            seltene_worte=seltene_worte[n],
        )
        for n, m in enumerate(meldungen)
    ]


def worte(text: str, ausser: Worte = frozenset()) -> Worte:
    """Die Wortstämme eines Textes ohne Füllworte."""
    return frozenset(
        _ENDUNG.sub("", w)
        for w in _WORT.findall(text.lower())
        if len(w) >= 3 and w not in _FUELLWORTE and w not in ausser
    )


def namen(meldung: Item) -> Worte:
    """Wer in der Meldung vorkommen könnte: Betreiber und großgeschriebene Worte."""
    grosse = [
        re.sub(r"[^a-z0-9äöüß]", "", w.lower())
        for w in _TITELWORT.findall(meldung.title)
        if w[0].isupper()
    ]
    return worte(" ".join([meldung.operator or "", *grosse])) - _KEIN_NAME


def gemeinsam(a: Worte, b: Worte) -> float:
    """Anteil der gemeinsamen Worte an der kürzeren Überschrift."""
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def koennen_dasselbe_sein(a: Merkmale, b: Merkmale) -> bool:
    """Ob es um dieselbe Firma gehen kann.

    Tragen beide einen Betreiber, zählt nur er: Im Deutschen ist jedes Hauptwort
    groß, „Tarif“ sähe sonst aus wie ein Name. Nennt eine Meldung niemanden („EE“
    ist zu kurz), genügt ein seltenes gemeinsames Wort aus zwei Quellen.
    """
    if a.betreiber and b.betreiber:
        return bool(a.betreiber & b.betreiber)
    if a.namen and b.namen:
        return bool(a.namen & b.namen)
    return a.quelle != b.quelle and bool(a.seltene_worte & b.seltene_worte)


def _nur_seltene(mengen: list[Worte], hoechstens: int) -> list[Worte]:
    anzahl = Counter(wort for menge in mengen for wort in menge)
    grenze = max(MIND_SELTEN, hoechstens)
    return [frozenset(w for w in menge if anzahl[w] <= grenze) for menge in mengen]


def _zahlen(text: str) -> Worte:
    """Kennzeichnende Zahlen wie „1gw“ oder „34,95eur“.

    Jahreszahlen und kleine Zahlen ohne Einheit stehen in jeder zweiten Überschrift.
    """
    gefunden = set()
    for wert, einheit in _ZAHL.findall(text):
        ziffern = re.sub(r"[.,]", "", wert)
        if len(ziffern) == 4 and 1900 <= int(ziffern) <= 2100:
            continue
        if einheit or ziffern != wert or len(ziffern) >= 4:
            einheit = _EINHEIT.get(einheit.lower(), einheit.lower())
            gefunden.add(wert.replace(".", "") + einheit)
    return frozenset(gefunden)
