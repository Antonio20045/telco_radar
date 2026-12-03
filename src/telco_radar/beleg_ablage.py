"""Belegbilder in GitHub-Releases legen, Abgelaufenes löschen (``gh``, beleg_regeln).

Quelle der Wahrheit für die Seite sind allein die Anhänge der Releases, ohne Index im
Repo: wer ein Bild ins richtige Release lädt, hat es veröffentlicht, wer eines löscht,
hat es zurückgenommen. ``beleg_manifest`` liest die Anhänge und schreibt das Manifest.

``veroeffentliche`` (Klick-Job): Jedes Bild geht ins Tages-Release; eine große Änderung
geht zusätzlich ins Monats-Release (``beleg_regeln.gross_tag``). Fehlende Releases
entstehen als Pre-Release ohne „latest“. Dateien gehen in Paketen hoch (``PAKET``), mit
``--clobber`` (zweiter Lauf am selben Tag); kein Name doppelt (HTTP 404). Ein
gescheitertes Paket steht in der Bilanz, die übrigen laufen weiter. Bilder mit höherem
``nachrang`` (Ansichten) gehen nach allen anderen hoch.

Gelöscht wird nichts (23.11.2026, ``beleg_regeln``: Archiv statt Löschfrist);
``raeume_auf`` gibt es nicht mehr. Hochgeladene Bilder bleiben im Release, und
``--clobber`` überschreibt nur einen Anhang gleichen Namens; der Name trägt Gerät,
Anbieter, Tag und Kennung der Messung (``beleg_regeln``): ein Lauf mit anderem Bild hat
eine andere Kennung und damit einen anderen Namen, ein früherer Beleg wird nie ersetzt.

Ein Paket kann halb ankommen (``gh`` lädt parallel, bricht beim ersten Fehler ab),
frisch angelegte Releases antworten kurz mit 404. ``veroeffentliche`` liest danach die
Anhänge und lädt bei vorübergehenden Fehlern (404, „already exists“, 429, 5xx, Limit)
nur den Rest erneut (``VERSUCHE``, Pause ``BACKOFF_S`` oder ``Retry-After``). Fehlendes
ist ``fehlgeschlagen``, ``ausgelassen``: Zeit vorbei.

Ratenlimit (22.11.2026: ``HTTP 403: API rate limit exceeded for installation``, der
``GITHUB_TOKEN`` hat rund 1000 Aufrufe je Stunde und Repo, geteilt mit allen Workflows,
ein Anhang ist ein Aufruf): vor jedem Paket liest ``Gh.verbleibend`` die restlichen
Aufrufe. Reichen sie nicht für das Paket und die ``RESERVE_AUFRUFE`` der anderen
Workflows, hört der Lauf auf; der Rest zählt als ``ratenlimit``. Meldet ``gh`` das
erschöpfte Limit mitten im Paket, gibt es keine Wiederholung. Was schon im Release liegt
(gleicher Name), geht nicht noch einmal hoch (``vorhanden``).

``frist_ende`` ist die monotone Zeit, bis zu der ein neues Paket beginnen darf
(Regel 8); der Rest heißt ``ausgelassen``. Außer ``gh`` gibt es kein Netz; das Token
liegt nur in der Umgebung (``GH_TOKEN``), nie in Argumenten oder Ausgaben.
"""

from __future__ import annotations

import re
import subprocess
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

from .beleg_bilanz import Bilanz
from .beleg_gh import GhBasis, GhFehler, Runner
from .beleg_limit import (
    HINWEIS_LIMIT,
    LIMIT_MELDUNGEN,
    liegt_schon,
    limit_reicht,
)
from .beleg_regeln import (
    MAX_ANHAENGE_JE_RELEASE,
    REPO,
    datum_der_datei,
    gross_tag,
    ist_gross_tag,
    tages_tag,
)

ZEIT_JE_AUFRUF_S = 300
PAKET = 40
"""Dateien je ``gh release upload``: klein genug, dass ein Fehler wenig kostet."""
VERSUCHE = 5
"""Hochladeversuche je Paket bei vorübergehenden Fehlern."""
BACKOFF_S, PAUSE_ZWISCHEN_PAKETEN_S = (10.0, 30.0, 60.0, 120.0), 1.0
VORUEBERGEHEND = ("HTTP 404", "already exists", "HTTP 429", "HTTP 50", "rate limit")
"""Teile einer ``GhFehler``-Meldung, die eine Wiederholung lohnen."""
Anhaenge = Mapping[str, Sequence[str]]
"""Tag eines Releases -> Dateinamen seiner Anhänge."""


class Releases(Protocol):
    """Was die Ablage von GitHub braucht (im Test durch eine Attrappe ersetzt)."""

    def anhaenge(self) -> dict[str, list[str]]:
        """Release-Tag -> Dateinamen aller Releases (die ganze Liste; große Läufe
        lesen mit ``anhaenge_von``)."""
        ...

    def anhaenge_von(self, tags: Sequence[str]) -> dict[str, list[str]]:
        """Die Anhänge der genannten Releases; ein fehlendes Release fehlt im
        Ergebnis, ``GhFehler`` bei anderen Lesefehlern."""
        ...

    def hochgeladen_am(self) -> dict[str, dict[str, str]]:
        """Release-Tag -> Dateiname -> Uploadzeit (ISO 8601)."""
        ...

    def verbleibend(self) -> int:
        """Aufrufe, die das Stundenlimit noch erlaubt; ``GhFehler``, wenn unlesbar."""
        ...

    def release_anlegen(self, tag: str, titel: str) -> None:
        """Legt ein Pre-Release an."""
        ...

    def hochladen(self, tag: str, dateien: Sequence[Path]) -> None:
        """Lädt Dateien hoch (überschreibt gleiche Namen)."""
        ...

    def release_loeschen(self, tag: str) -> None:
        """Löscht Release samt Tag."""
        ...

    def asset_loeschen(self, tag: str, datei: str) -> None:
        """Löscht eine Datei eines Releases."""
        ...


def _lauf(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv, capture_output=True, text=True, timeout=ZEIT_JE_AUFRUF_S, check=False
    )


def runner_mit_frist(
    ende: float,
    uhr: Callable[[], float] = time.monotonic,
    lauf: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> Runner:
    """Ein ``gh``-Runner, dessen Timeout die Restzeit bis ``ende`` (monotone Zeit)
    ist, höchstens ``ZEIT_JE_AUFRUF_S``; ist sie aufgebraucht, scheitert der Aufruf
    sofort mit ``TimeoutExpired`` (``Gh`` macht daraus ``GhFehler``), ohne ``gh`` zu
    starten."""

    def runner(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        rest = ende - uhr()
        if rest <= 0:
            raise subprocess.TimeoutExpired(list(argv), 0)
        return lauf(
            argv,
            capture_output=True,
            text=True,
            timeout=min(ZEIT_JE_AUFRUF_S, rest),
            check=False,
        )

    return runner


class Gh(GhBasis):
    """``GhBasis`` mit dem Standard-Runner (``_lauf``) und dem Repo des Projekts."""

    def __init__(
        self,
        runner: Runner = _lauf,
        repo: str = REPO,
        schlaf: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(runner, repo, schlaf)


@dataclass(frozen=True)
class Bild:
    """Ein Bild mit Dateinamen; ``gross`` große Änderung, ``nachrang`` 0 zuerst."""

    datei: Path
    gross: bool
    nachrang: int = 0


def _freier_tag(
    belegt: dict[str, int], bauen: Callable[[date, int], str], tag: date
) -> str:
    teil = 1
    while belegt.get(bauen(tag, teil), 0) >= MAX_ANHAENGE_JE_RELEASE:
        teil += 1
    return bauen(tag, teil)


def release_schon_da(fehler: GhFehler) -> bool:
    """Meldet ``release_anlegen``, dass das Release schon da ist? Dann hat ein anderer
    Job desselben Tages es angelegt (22.11.2026: „Release.tag_name already exists“, 352
    Bilder verloren); das Release ist da und das Hochladen geht weiter."""
    return "already exists" in str(fehler).lower()


def ist_voruebergehend(fehler: GhFehler) -> bool:
    """Lohnt eine Wiederholung (Release noch nicht sichtbar, Wettlauf, Last)?"""
    return any(teil in str(fehler) for teil in VORUEBERGEHEND)


def lies_teile(
    gh: Releases, bauen: Callable[[date, int], str], tag: date
) -> dict[str, list[str]]:
    """Die Teile (``…``, ``…-2`` …) einer Release-Familie, die ``_freier_tag`` und
    ``liegt_schon`` brauchen: Teil 1 und jeden weiteren, solange der Teil davor voll ist
    (``MAX_ANHAENGE_JE_RELEASE``); ein späterer Teil nimmt erst dann Bilder auf. Ein
    Teil, den es nicht gibt, beendet das Lesen; ``GhFehler`` bei Lesefehlern."""
    gelesen: dict[str, list[str]] = {}
    teil = 1
    while True:
        name = bauen(tag, teil)
        da = gh.anhaenge_von([name])
        if name not in da:
            return gelesen
        gelesen[name] = list(da[name])
        if len(da[name]) < MAX_ANHAENGE_JE_RELEASE:
            return gelesen
        teil += 1


def _lade_paket(
    tag: str,
    paket: list[Bild],
    vorhanden: dict[str, list[str]],
    gh: Releases,
    bilanz: Bilanz,
    frist_ende: float | None,
    uhr: Callable[[], float],
    schlaf: Callable[[float], None],
) -> list[Bild]:
    """Lädt ein Paket, wiederholt den Rest, gibt das Angekommene zurück."""
    vorher = set(vorhanden.get(tag, []))
    offen = list(paket)
    fertig: list[Bild] = []
    letzter: GhFehler | None = None
    for versuch in range(1, VERSUCHE + 1):
        try:
            gh.hochladen(tag, [bild.datei for bild in offen])
            fertig.extend(offen)
            offen = []
            break
        except GhFehler as fehler:
            letzter = fehler
        try:
            da = set(gh.anhaenge_von([tag]).get(tag, []))
        except GhFehler:
            da = set()
        angekommen = [b for b in offen if b.datei.name in da - vorher]
        fertig.extend(angekommen)
        offen = [b for b in offen if b not in angekommen]
        if offen and any(m in str(letzter).lower() for m in LIMIT_MELDUNGEN):
            bilanz.ratenlimit_erreicht = True
            bilanz.hinweis_limit = HINWEIS_LIMIT.format(rest="0")
            break
        if not offen or versuch == VERSUCHE or not ist_voruebergehend(letzter):
            break
        m = re.search(r"retry.{0,20}?(\d+)\s*second", str(letzter), re.I)
        pause = float(m[1]) if m else BACKOFF_S[min(versuch - 1, len(BACKOFF_S) - 1)]
        if frist_ende is not None and uhr() + pause >= frist_ende:
            break
        schlaf(pause)
    if offen and letzter is not None and bilanz.ratenlimit_erreicht:
        bilanz.fehler.append(
            f"{tag}: {len(offen)} von {len(paket)} Bildern nicht veröffentlicht "
            f"(Ratenlimit): {letzter}"
        )
        bilanz.ratenlimit += len(offen)
    elif offen and letzter is not None:
        bilanz.fehler.append(
            f"{tag}: {len(offen)} von {len(paket)} Bildern fehlen: {letzter}"
        )
        bilanz.fehlgeschlagen += len(offen)
    vorhanden.setdefault(tag, []).extend(b.datei.name for b in fertig)
    return fertig


def _lade_tag(
    tag: str,
    eintraege: list[Bild],
    vorhanden: dict[str, list[str]],
    gh: Releases,
    bilanz: Bilanz,
    frist_ende: float | None,
    uhr: Callable[[], float],
    schlaf: Callable[[float], None] = time.sleep,
) -> None:
    """Legt das Release an (falls nötig) und lädt die Bilder paketweise hoch."""
    if frist_ende is not None and uhr() >= frist_ende:
        bilanz.ausgelassen += len(eintraege)
        return
    if not limit_reicht(gh, bilanz, min(PAKET, len(eintraege))):
        bilanz.ratenlimit += len(eintraege)
        return
    if tag not in vorhanden:
        try:
            gh.release_anlegen(tag, f"Belege {tag.removeprefix('belege-')}")
        except GhFehler as fehler:
            if not release_schon_da(fehler):
                bilanz.fehler.append(f"{tag}: {fehler}")
                bilanz.fehlgeschlagen += len(eintraege)
                return
        vorhanden[tag] = []
    for i, start in enumerate(range(0, len(eintraege), PAKET)):
        paket = eintraege[start : start + PAKET]
        if frist_ende is not None and uhr() >= frist_ende:
            bilanz.ausgelassen += len(paket)
            continue
        if not limit_reicht(gh, bilanz, len(paket)):
            bilanz.ratenlimit += len(paket)
            continue
        if i:
            schlaf(PAUSE_ZWISCHEN_PAKETEN_S)
        angekommen = len(
            _lade_paket(tag, paket, vorhanden, gh, bilanz, frist_ende, uhr, schlaf)
        )
        if ist_gross_tag(tag):
            bilanz.gross += angekommen
        else:
            bilanz.hochgeladen += angekommen


def veroeffentliche(
    bilder: Sequence[Bild],
    heute: date,
    gh: Releases,
    frist_ende: float | None = None,
    uhr: Callable[[], float] = time.monotonic,
    schlaf: Callable[[float], None] = time.sleep,
    nur_fehlende: bool = False,
) -> Bilanz:
    """Lädt hoch (Modulkopf). Kein Zugriff auf ``gh`` ohne Bilder. ``nur_fehlende``:
    was schon im Release liegt (gleicher Name), geht nicht noch einmal hoch (der
    Belege-Job: ein wiederholter Lauf holt nur nach, was fehlt)."""
    bilanz = Bilanz()
    if not bilder:
        return bilanz
    einmalig = {
        b.datei.name: b
        for b in sorted(bilder, key=lambda b: (b.nachrang, b.datei.name))
    }
    vorhanden: dict[str, list[str]] = {}
    zu_lesen: dict[str, tuple[Callable[[date, int], str], date]] = {}
    for b in einmalig.values():
        lese_datum = datum_der_datei(b.datei.name) or heute
        lese_familien: list[Callable[[date, int], str]] = [tages_tag]
        if b.gross:
            lese_familien.append(gross_tag)
        for lese_bauen in lese_familien:
            zu_lesen[lese_bauen(lese_datum, 1)] = (lese_bauen, lese_datum)
    try:
        for _, (lese_bauen, lese_datum) in sorted(zu_lesen.items()):
            vorhanden.update(lies_teile(gh, lese_bauen, lese_datum))
    except GhFehler as fehler:
        bilanz.fehler.append(f"Releases nicht lesbar: {fehler}")
        bilanz.fehlgeschlagen = len(bilder)
        return bilanz
    belegt = {tag: len(dateien) for tag, dateien in vorhanden.items()}
    je_tag: dict[str, list[Bild]] = {}
    bilanz.doppelt = sorted(
        n for n, z in Counter(b.datei.name for b in bilder).items() if z > 1
    )
    for bild in einmalig.values():
        tag_datum = datum_der_datei(bild.datei.name) or heute
        familien = [tages_tag] + ([gross_tag] if bild.gross else [])
        for bauen in familien:
            if nur_fehlende and liegt_schon(
                vorhanden, bauen, tag_datum, bild.datei.name
            ):
                bilanz.vorhanden += 1
                continue
            tag = _freier_tag(belegt, bauen, tag_datum)
            belegt[tag] = belegt.get(tag, 0) + 1
            je_tag.setdefault(tag, []).append(bild)
    for tag in sorted(je_tag):
        _lade_tag(tag, je_tag[tag], vorhanden, gh, bilanz, frist_ende, uhr, schlaf)
    return bilanz
