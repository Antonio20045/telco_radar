"""Findet Meldungen, die vom selben Ereignis handeln könnten.

Zwei Meldungen gehören zusammen, wenn sie zwei bestimmte seltene Worte teilen. Eine
Kette über wechselnde Worte taugt nicht: Sie verband 129 von 138 Meldungen eines
Tages. Ob eine Gruppe wirklich ein Ereignis ist, entscheidet die KI.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass
from datetime import date

from ..textwerkzeug import gewicht, haeufigkeiten, wortmenge
from .themenspeicher import Eintrag

MIND_MELDUNGEN = 4
MIND_QUELLEN = 3
MIND_MELDUNGEN_TERMIN = 3
MIND_QUELLEN_TERMIN = 2
"""Vor einem Ereignis gibt es wenig zu melden, das Echo kommt erst mit ihm."""
MIND_NEUE = 2
MIND_HAEUFIGKEIT = 3
GRUPPEN_HOECHSTENS = 6
TERMINE_HOECHSTENS = 3
DASSELBE_AB = 0.6
"""Anteil gemeinsamer Meldungen, ab dem zwei Gruppen dasselbe Ereignis sind."""
TERMIN_HOECHSTENS_TAGE = 180

_MONATE = (
    "januar",
    "februar",
    "märz",
    "april",
    "mai",
    "juni",
    "juli",
    "august",
    "september",
    "oktober",
    "november",
    "dezember",
)
_KUENDIGT_AN = frozenset(
    wortmenge("""
    keynote event launch vorstellung praesentation ankuendigung ankuendigt erwartet
    vorbestellung vorbestellbar marktstart erscheint unveil unveiling
    """)
)
_BERICHTET = frozenset({"vorgestellt", "praesentiert", "unveils", "unveiled"})
_EREIGNIS = _KUENDIGT_AN | _BERICHTET | frozenset(_MONATE)
_BILANZ = frozenset(
    wortmenge("""
    quartal quartals quartalszahlen halbjahr geschaeftsjahr umsatz umsaetze ergebnis
    ergebnisse gewinn verlust bilanz revenue milliarden millionen prozent ersten
    zweiten dritten vierten
    """)
)
_ANKUENDIGUNG = re.compile(rf"(?<!\w)(?:{'|'.join(_KUENDIGT_AN)})(?!\w)", re.I)
_TERMIN = re.compile(
    rf"(?<!\w)(?P<m1>{'|'.join(_MONATE)})(?!\w)\s*(?P<t1>\d{{1,2}})\b"
    rf"|\b(?P<t2>\d{{1,2}})\.\s*(?P<m2>{'|'.join(_MONATE)})(?!\w)",
    re.I,
)


@dataclass(frozen=True)
class Gruppe:
    """Zusammengehörige Meldungen, die wichtigste zuerst, und was sie verbindet."""

    meldungen: list[Eintrag]
    worte: list[str]
    gewicht: float
    bevorstehend: bool = False

    @property
    def adressen(self) -> set[str]:
        """Woran zu erkennen ist, ob zwei Gruppen dieselben Meldungen haben."""
        return {m["url"] for m in self.meldungen}


def finde_gruppen(
    neue: list[Eintrag], fruehere: list[Eintrag], heute: date
) -> list[Gruppe]:
    """Höchstens sechs Gruppen und dazu höchstens drei mit bevorstehendem Termin."""
    suche = _Suche(neue, fruehere)
    grosse = suche.gruppen(MIND_MELDUNGEN, MIND_QUELLEN)
    grosse.sort(key=lambda g: (-_praegnanz(g.worte), -len(g.meldungen), -g.gewicht))
    grosse = grosse[:GRUPPEN_HOECHSTENS]

    termine = []
    for g in suche.gruppen(MIND_MELDUNGEN_TERMIN, MIND_QUELLEN_TERMIN):
        hinweise = sum(_kuendigt_an(m, heute) for m in g.meldungen)
        if hinweise >= max(2, len(g.meldungen) // 2):
            dichte = hinweise / len(g.meldungen)
            termine.append((-dichte, -len(g.meldungen), -g.gewicht, g))
    termine.sort(key=lambda t: t[:3])
    return grosse + [
        Gruppe(g.meldungen, g.worte, g.gewicht, bevorstehend=True)
        for *_, g in termine[:TERMINE_HOECHSTENS]
        if not any(_dieselbe(g, grosse_gruppe) for grosse_gruppe in grosse)
    ]


def text(m: Eintrag) -> str:
    """Alles, worin nach Worten gesucht wird."""
    return f"{m['headline']} {m['operator']} {m['title']} {m['summary']}"


def rang(m: Eintrag) -> tuple[int, str]:
    """Die wichtigste Meldung zuerst, bei gleicher Note die neueste."""
    return int(m["relevance"]), m["date"]


class _Suche:
    """Die seltenen Worte aller Meldungen und welche Meldungen je zwei davon teilen."""

    def __init__(self, neue: list[Eintrag], fruehere: list[Eintrag]) -> None:
        self.meldungen = neue + fruehere
        self.anzahl_neue = len(neue)
        mengen = [wortmenge(text(m)) for m in self.meldungen]
        self.haeufigkeit = haeufigkeiten(mengen)
        ausgaben = len({m["week"] for m in fruehere}) + bool(neue)
        # Je Ausgabe gerechnet: über vier Ausgaben zusammen galt „eine“ als selten.
        fuenftel = len(self.meldungen) // max(1, ausgaben) // 5
        hoechstens = max(2 * MIND_MELDUNGEN, fuenftel)
        self.seltene = [
            sorted(
                w for w in m if MIND_HAEUFIGKEIT <= self.haeufigkeit[w] <= hoechstens
            )
            for m in mengen
        ]
        self.paare: dict[tuple[str, str], set[int]] = {}
        for nr, worte in enumerate(self.seltene):
            for paar in itertools.combinations(worte, 2):
                self.paare.setdefault(paar, set()).add(nr)

    def gruppen(self, mind_meldungen: int, mind_quellen: int) -> list[Gruppe]:
        """Die Wortpaare mit genug Meldungen; stark Überschneidendes wird eins."""
        gross_genug = [
            (nummern, paar)
            for paar, nummern in self.paare.items()
            if len(nummern) >= mind_meldungen and self._quellen(nummern) >= mind_quellen
        ]
        gross_genug.sort(key=lambda g: (-len(g[0]), g[1]))
        vereint: list[tuple[set[int], set[str]]] = []
        for nummern, paar in gross_genug:
            for bisher, worte in vereint:
                if _anteil(bisher, nummern) >= DASSELBE_AB:
                    bisher |= nummern
                    worte |= set(paar)
                    break
            else:
                vereint.append((set(nummern), set(paar)))
        return [
            self._gruppe(nummern, worte)
            for nummern, worte in vereint
            if sum(nr < self.anzahl_neue for nr in nummern) >= MIND_NEUE
        ]

    def _quellen(self, nummern: set[int]) -> int:
        return len({self.meldungen[nr]["source"].strip() for nr in nummern} - {""})

    def _gruppe(self, nummern: set[int], worte: set[str]) -> Gruppe:
        """``worte`` der Gruppe sind die acht häufigsten, die ein Drittel teilt."""
        anzahl = haeufigkeiten(self.seltene[nr] for nr in nummern)
        verbindend = [w for w, n in anzahl.items() if n >= max(2, len(nummern) // 3)]
        verbindend.sort(key=lambda w: (-anzahl[w], self.haeufigkeit[w], w))
        meldungen = [self.meldungen[nr] for nr in sorted(nummern)]
        return Gruppe(
            sorted(meldungen, key=rang, reverse=True),
            verbindend[:8],
            gewicht(worte, self.haeufigkeit),
        )


def _anteil(a: set[int] | set[str], b: set[int] | set[str]) -> float:
    return len(a & b) / min(len(a), len(b))


def _dieselbe(a: Gruppe, b: Gruppe) -> bool:
    return _anteil(a.adressen, b.adressen) >= DASSELBE_AB


def _praegnanz(worte: list[str]) -> float:
    """Wie sehr die Worte ein Ereignis benennen statt einer Firma oder Kategorie.

    Gerechnet je Wort, sonst gewinnt, wer mehr Füllworte teilt. Eine Ziffer im Wort
    deutet auf ein Produkt („pixel-11-serie“).
    """
    if all(w in _BILANZ for w in worte):
        return 0.0
    ereignis = sum(w in _EREIGNIS for w in worte)
    if len(worte) <= 2 and not ereignis:
        return 0.1
    ohne_bilanz = sum(w not in _BILANZ for w in worte)
    produkt = sum(any(z.isdecimal() for z in w) for w in worte)
    return (ohne_bilanz + 2 * ereignis + produkt) / len(worte)


def _kuendigt_an(m: Eintrag, heute: date) -> bool:
    """Ob die Meldung nach vorn zeigt: mit einem Wort oder einem künftigen Termin."""
    inhalt = text(m)
    return bool(_ANKUENDIGUNG.search(inhalt)) or any(
        _steht_bevor(int(t["t1"] or t["t2"]), (t["m1"] or t["m2"]).lower(), heute)
        for t in _TERMIN.finditer(inhalt)
    )


def _steht_bevor(tag: int, monat: str, heute: date) -> bool:
    """Das Jahr fehlt fast immer: Ist der Tag dieses Jahr vorbei, gilt das nächste."""
    try:
        termin = date(heute.year, _MONATE.index(monat) + 1, tag)
        if termin < heute:
            termin = termin.replace(year=heute.year + 1)
    except ValueError:
        return False
    return (termin - heute).days <= TERMIN_HOECHSTENS_TAGE
