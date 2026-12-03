"""Tagesumlauf der Gegenprobe: Zeit je Anbieter und Teile je Anbieter.

Ziel (Antonio, 22.11.2026): zu jedem Preis von heute ein Screenshot der Anbieterseite.
Für o2, congstar und Saturn/MediaMarkt ist das Bild der Gegenprobe das einzige
(``gegenprobe_fenster.TAEGLICH``: jeden Tag fällig, ältestes Bild zuerst). Ein Job
(``MATRIX_JOB_FRIST_S``) schafft das nicht für jeden Anbieter: o2 hat 1.122
Seitenbesuche je Tag zu je rund 21 s, ein Job rund 400. Zwei Mittel, beide ohne Netz
und ohne Uhr:

- ``nach_zeit``: im selben Lauf bekommt jeder Anbieter gleich viele SEKUNDEN statt
  gleich viele Besuche (1&1 braucht 42 s je Besuch, Saturn 13 s); was einer nicht
  braucht, geht an die anderen, weil immer der Anbieter mit der wenigsten verbrauchten
  Zeit dran ist.
- ``jobnamen``: der Plan teilt einen Anbieter, dessen fällige Besuche nicht in einen Job
  passen, in Teile (``o2-teil2von4``). Jeder Teil nimmt jeden n-ten Besuch der
  Prüfreihenfolge (``teil_von``), alle Teile rechnen aus demselben Bestand und
  überschneiden sich nicht. Die Teile eines Hosts laufen gleichzeitig; damit der Host
  nicht öfter angefragt wird als von einem Job, gilt in jedem Teil n-mal so viel
  Abstand (``scripts/gegenprobe.py``: ``tor``).
"""

from __future__ import annotations

import math
import re
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence

TEILE_MAX = 4
"""Höchstens so viele Teile je Anbieter (ein Job je Teil, alle gleichzeitig)."""
AUSLASTUNG = 0.85
"""So viel der Jobfrist plant der Plan ein; der Rest ist Luft für langsamere Läufer."""
STANDARD_SEKUNDEN = 30.0
SEKUNDEN_JE_BESUCH: dict[str, float] = {
    "1-1": 42.3,
    "congstar": 16.0,
    "o2": 21.4,
    "saturn-mediamarkt": 12.9,
    "telekom": 26.9,
    "vodafone": 31.5,
}
"""Gemessene Sekunden je Seitenbesuch und Job (Bilanzen der Gegenprobe vom 21. und
22.11.2026, ``sekunden / besuche``; o2 vom 21.11. ohne die Wartungsstunden)."""

_TEIL = re.compile(r"^(?P<job>.+)-teil(?P<k>\d+)von(?P<n>\d+)$")


def zerlege(name: str) -> tuple[str, int, int]:
    """(Job, Teil k, Teile n) aus ``o2-teil2von4``; ohne Endung (job, 1, 1).
    ``ValueError`` bei k < 1 oder k > n."""
    treffer = _TEIL.match(name)
    if treffer is None:
        return name, 1, 1
    k, n = int(treffer["k"]), int(treffer["n"])
    if not 1 <= k <= n:
        raise ValueError(f"Teil {k} von {n} gibt es nicht ({name!r})")
    return treffer["job"], k, n


def zerlege_alle(namen: Iterable[str]) -> tuple[list[str], tuple[int, int]]:
    """(Jobs, (k, n)) zu den ``--anbieter``-Werten eines Aufrufs. Teile verschiedener
    Zerlegungen in einem Aufruf (``ValueError``) gibt es nicht: ein Teil ist ein Job."""
    jobs: list[str] = []
    teile: set[tuple[int, int]] = set()
    for name in namen:
        job, k, n = zerlege(name)
        jobs.append(job)
        if n > 1:
            teile.add((k, n))
    if len(teile) > 1:
        raise ValueError(f"mehrere Teile in einem Aufruf: {sorted(teile)}")
    return jobs, (teile.pop() if teile else (1, 1))


def teil_von(gruppen: Sequence, k: int, n: int) -> list:
    """Der k-te von n Teilen der Seitenbesuche in Prüfreihenfolge: jeder n-te ab k."""
    return list(gruppen[k - 1 :: n])


def teile_noetig(job: str, besuche: int, frist_s: float) -> int:
    """So viele Jobs, damit ``besuche`` Seitenbesuche in ``frist_s`` (mit
    ``AUSLASTUNG``) passen; mindestens 1, höchstens ``TEILE_MAX``."""
    je = SEKUNDEN_JE_BESUCH.get(job, STANDARD_SEKUNDEN)
    noetig = math.ceil(besuche * je / (frist_s * AUSLASTUNG))
    return max(1, min(TEILE_MAX, noetig))


def jobnamen(besuche_je_job: Mapping[str, int], frist_s: float) -> list[str]:
    """Die Jobnamen des Plans: ein Job ohne fällige Besuche fehlt, einer, der in einen
    Job passt, steht allein, ein größerer in Teilen (``o2-teil1von4`` …)."""
    namen: list[str] = []
    for job in sorted(besuche_je_job):
        if besuche_je_job[job] <= 0:
            continue
        n = teile_noetig(job, besuche_je_job[job], frist_s)
        namen += [job] if n == 1 else [f"{job}-teil{k}von{n}" for k in range(1, n + 1)]
    return namen


def nach_zeit(
    gruppen: Iterable,
    anbieter_von: Callable[[object], str],
    verbraucht: Callable[[str], float],
) -> Iterator:
    """Die Seitenbesuche so, dass immer der Anbieter mit der wenigsten verbrauchten
    Zeit (``verbraucht(anbieter)``, bei jedem Schritt neu gelesen) den nächsten Besuch
    bekommt; je Anbieter bleibt die Prüfreihenfolge. Gleiche Zeit: der mit den wenigeren
    Besuchen, dann alphabetisch (bei gleich schnellen Anbietern das alte Reihum)."""
    je: dict[str, deque] = {}
    for gruppe in gruppen:
        je.setdefault(anbieter_von(gruppe), deque()).append(gruppe)
    besucht: dict[str, int] = dict.fromkeys(je, 0)
    while je:
        wahl = min(je, key=lambda a: (verbraucht(a), besucht[a], a))
        besucht[wahl] += 1
        yield je[wahl].popleft()
        if not je[wahl]:
            del je[wahl]
