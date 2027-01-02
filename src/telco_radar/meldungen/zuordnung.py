"""Ordnet Meldungen der Fachpresse dem Betreiber zu, den ihr Titel nennt."""

from __future__ import annotations

import re
from collections.abc import Iterable

from ..config import Operator
from ..models import Item

_ALLTAGSWOERTER = {"spark", "tim", "globe", "smart", "bell", "one", "free"}
"""Namen, die allein fast nie den Betreiber meinen."""
_MINDESTLAENGE = 3


def ordne_zu(meldungen: Iterable[Item], betreiber: list[Operator]) -> None:
    """Setzt Betreiber und Region; der längste Name gewinnt, nur ganze Wörter zählen."""
    namen = [
        (name.lower().strip(), b)
        for b in betreiber
        for name in b.match_terms
        if len(name.strip()) >= _MINDESTLAENGE
        and name.lower().strip() not in _ALLTAGSWOERTER
    ]
    namen.sort(key=lambda n: (-len(n[0]), not n[1].name.lower().startswith(n[0])))
    muster = [(re.compile(rf"(?<!\w){re.escape(n)}(?!\w)"), b) for n, b in namen]
    for meldung in meldungen:
        if meldung.origin != "industry_news":
            continue
        titel = meldung.title.lower()
        treffer = next((b for m, b in muster if m.search(titel)), None)
        if treffer:
            meldung.region, meldung.operator = treffer.region_key, treffer.name
