"""Die Frist eines Anbieters im Sammellauf: ob noch Zeit ist und wie viel.

`weiter()` sagt, ob die Frist des Anbieters noch nicht abgelaufen ist (`None` heißt:
keine Frist); `restzeit()` nennt die Sekunden bis dahin oder `None`. Eine Stufe, die
nach dem Standard läuft (o2 Young, ``o2_young``), rechnet damit gegen die Restzeit
(CLAUDE.md Regel 8). Eine einfache Funktion als `weiter` bleibt gültig; wer die
Restzeit braucht, liest sie mit ``getattr(weiter, "restzeit", None)``.
"""

from __future__ import annotations

import time


class Frist:
    """Ende der Frist als `time.monotonic()`-Wert, oder `None` ohne Frist."""

    def __init__(self, bis: float | None) -> None:
        self.bis = bis

    def __call__(self) -> bool:
        """Noch Zeit? Ohne Frist immer ja."""
        return self.bis is None or time.monotonic() <= self.bis

    def restzeit(self) -> float | None:
        """Sekunden bis zum Ende (negativ nach Ablauf); `None` ohne Frist."""
        return None if self.bis is None else self.bis - time.monotonic()
