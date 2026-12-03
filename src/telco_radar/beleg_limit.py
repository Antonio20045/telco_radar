"""Ratenlimit und Doppelladen der Belege-Ablage (``beleg_ablage``).

Der ``GITHUB_TOKEN`` hat rund 1000 Aufrufe je Stunde und Repo, geteilt mit allen
Workflows; ein Anhang ist ein Aufruf. ``limit_reicht`` liest vor jedem Paket die
restlichen Aufrufe und lässt ``RESERVE_AUFRUFE`` für die anderen Workflows frei; danach
lädt der Lauf nichts mehr hoch (kein Hämmern gegen HTTP 403). ``liegt_schon`` sagt, ob
ein Name im Release schon liegt (ein wiederholter Lauf holt nur Fehlendes nach). Kein
Netz außer ``gh`` über ``Releases``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import TYPE_CHECKING

from .beleg_bilanz import Bilanz
from .beleg_gh import GhFehler

if TYPE_CHECKING:
    from .beleg_ablage import Releases

RESERVE_AUFRUFE = 250
"""Aufrufe des Stundenlimits, die der Upload den anderen Workflows des Repos lässt."""
AUFRUFE_JE_PAKET = 3
"""Zusatzaufrufe je Paket neben einem Aufruf je Datei (Release lesen, Wiederholung)."""
HINWEIS_LIMIT = (
    "Belege: Ratenlimit des Tokens erreicht ({rest} Aufrufe übrig, Reserve "
    f"{RESERVE_AUFRUFE} für die anderen Workflows): der Rest ist nicht veröffentlicht "
    "und folgt beim erneuten Lauf des Jobs"
)
LIMIT_MELDUNGEN = ("api rate limit exceeded", "secondary rate limit")
"""Meldungen von GitHub, dass das Stundenlimit verbraucht ist oder das zweite Limit
greift (es verlangt Pause und droht mit Sperre): eine Wiederholung ist zwecklos, der
Lauf hört auf."""
HINWEIS_UNGEPRUEFT = (
    "Belege: Limit nicht lesbar, Reserve ungeprüft ({grund}); der Lauf geht weiter, "
    "ein 403 beendet ihn"
)


def liegt_schon(
    vorhanden: Mapping[str, Sequence[str]],
    bauen: Callable[[date, int], str],
    tag: date,
    name: str,
) -> bool:
    """Liegt ``name`` schon in einem Teil des Releases (``…``, ``…-2`` …)?"""
    teil = 1
    while bauen(tag, teil) in vorhanden:
        if name in vorhanden[bauen(tag, teil)]:
            return True
        teil += 1
    return False


def lesen_erlaubt(gh: Releases, anzahl: int) -> int:
    """Wie viele von ``anzahl`` Lesezugriffen (ein Aufruf je Release) lassen die
    ``RESERVE_AUFRUFE`` der anderen Workflows frei? Nie mehr als ``anzahl``; ist die
    Zahl nicht lesbar (``GhFehler``), gilt ``anzahl`` und der Aufrufer bleibt bei seinem
    eigenen Budget."""
    try:
        rest = gh.verbleibend()
    except GhFehler:
        return anzahl
    return max(0, min(anzahl, rest - RESERVE_AUFRUFE))


def limit_reicht(gh: Releases, bilanz: Bilanz, anzahl: int) -> bool:
    """Darf ein Paket mit ``anzahl`` Dateien noch hoch? Nein, wenn das Limit schon
    erreicht war oder nach dem Paket weniger als ``RESERVE_AUFRUFE`` blieben; dann ist
    ``bilanz.ratenlimit_erreicht`` gesetzt und der Rest des Laufs lädt nichts mehr hoch.
    Ist die Zahl nicht lesbar (``GhFehler``), steht das in ``bilanz.hinweis_ungeprueft``
    und der Lauf geht weiter; die 403-Behandlung schützt dann allein."""
    if bilanz.ratenlimit_erreicht:
        return False
    try:
        rest = gh.verbleibend()
    except GhFehler as fehler:
        bilanz.hinweis_ungeprueft = HINWEIS_UNGEPRUEFT.format(grund=fehler)
        return True
    if rest - anzahl - AUFRUFE_JE_PAKET >= RESERVE_AUFRUFE:
        return True
    bilanz.ratenlimit_erreicht = True
    bilanz.hinweis_limit = HINWEIS_LIMIT.format(rest=rest)
    return False
