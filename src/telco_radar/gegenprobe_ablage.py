"""Bilder der Gegenprobe in GitHub-Releases: Name, Release, Hochladen, Aufräumen.

Die Bilder eines (Gerät, Anbieter, Tag) liegen untereinander in einem Bogen
(``gegenprobe_boegen``: ein Upload je Bogen statt je Preis, wegen des Ratenlimits des
Tokens); ein zweiter Lauf am selben Tag lädt einen Bogen gleichen Namens nicht noch
einmal. Er liegt im Release ``gegenprobe-<datum>-<job>`` (``release_tag``; ``job`` aus
``gegenprobe_fenster.job_von``): die Anbieter-Jobs der Matrix laden parallel, jeder in
sein eigenes Release, alle Teile eines Anbieters in dasselbe (der erste legt es an, die
übrigen nehmen es, wie es ist: ``beleg_ablage.release_schon_da``). Ab
``beleg_regeln.MAX_ANHAENGE_JE_RELEASE`` Anhängen geht es in ``…-t2`` usw. weiter
(GitHub nimmt höchstens 1000). Das Release vom 21.11.2026 heißt noch
``gegenprobe-<datum>`` und gilt weiter.

Hochladen (``veroeffentliche``) läuft über ``beleg_ablage`` (Pakete, Wiederholung bei
vorübergehenden Fehlern) und bis ``frist_ende`` (Restzeit des Jobs, CLAUDE.md Regel 8);
gelesen werden nur die Releases dieses Jobs und Tages (``beleg_ablage.lies_teile``), nie
die Liste aller Releases.
Ein nicht hochgeladenes Bild steht als ``bild_fehlt`` mit Grund an der Zeile, nie als
leeres Feld.

Gelöscht wird nichts mehr (23.11.2026, Antonio: jeder Beleg bleibt abrufbar; wie
``beleg_regeln`` für die Klick-Belege). Die Bilder einer Prüfung stehen mit ihrer
Adresse in der Tagesdatei der Gegenprobe (``data/state/gegenprobe/<tag>.jsonl``, je
Bündel und Tag); von dort öffnet sie der Preisverlauf (``geraete_verlauf_belege``).
Der Abschnitt ``gegenprobe`` des Belege-Manifests (``liste``) bleibt als eingefrorener
Stand dessen, was die frühere Löschfrist stehen ließ: ein Bild davor, das nicht darin
steht, ist weg (``Liste.vorhanden``); alles danach gilt als vorhanden.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path

from . import gegenprobe as gp
from .beleg_ablage import (
    Bild,
    Gh,
    GhFehler,
    Releases,
    _freier_tag,
    _lade_tag,
    release_schon_da,
)
from .beleg_ablage import lies_teile as _lies_teile
from .beleg_bilanz import Bilanz
from .beleg_regeln import REPO
from .gegenprobe_boegen import Bogenplan, lege_boegen
from .gegenprobe_fenster import job_von

PREFIX = gp.RELEASE_PREFIX
TEIL = "-t"
_TAG = re.compile(r"^gegenprobe-(\d{4}-\d{2}-\d{2})(?:-[a-z0-9-]+)?$")
_URL = re.compile(
    rf"^https://github\.com/{re.escape(REPO)}/releases/download/([^/]+)/([^/]+)$"
)
SCHLUESSEL = "gegenprobe"
"""Abschnitt im Belege-Manifest: ``{"stand": Tag der Liste, "anhaenge": {…}}``."""
GRUND_FRIST = "Bild nicht hochgeladen: Zeitbudget des Jobs erschöpft"
GRUND_RELEASES = "Bild nicht hochgeladen: Releases nicht lesbar"
GRUND_FEHLER = "Bild nicht hochgeladen"
GRUND_RATENLIMIT = "Bild nicht hochgeladen: Ratenlimit des Tokens (Reserve gewahrt)"


def ist_gegenprobe_tag(tag: str) -> bool:
    """Gehört das Release zur Gegenprobe? Fremde fasst nichts an."""
    return bool(_TAG.match(tag or ""))


def datum_des_tags(tag: str) -> date | None:
    """Der Prüftag im Release-Namen; None außerhalb des Schemas."""
    treffer = _TAG.match(tag or "")
    if not treffer:
        return None
    try:
        return date.fromisoformat(treffer.group(1))
    except ValueError:
        return None


def release_tag(datum: str, job: str, teil: int = 1) -> str:
    """``gegenprobe-<datum>-<job>``, ab dem zweiten Teil mit ``-t<teil>``."""
    basis = f"{PREFIX}{datum}-{job}"
    return basis if teil <= 1 else f"{basis}{TEIL}{teil}"


def url(tag: str, datei: str) -> str:
    """Die öffentliche Adresse eines Anhangs."""
    return f"https://github.com/{REPO}/releases/download/{tag}/{datei}"


def zerlege(adresse: str) -> tuple[str, str] | None:
    """(Release, Datei) einer Bildadresse der Gegenprobe; sonst None."""
    treffer = _URL.match(adresse or "")
    if not treffer or not ist_gegenprobe_tag(treffer.group(1)):
        return None
    return treffer.group(1), treffer.group(2)


class GhGegenprobe(Gh):
    """``beleg_ablage.Gh`` für die Releases der Gegenprobe."""

    _schema = staticmethod(ist_gegenprobe_tag)


def _teil(datum: str, job: str, _tag: date, teil: int) -> str:
    """``release_tag`` in der Form, die ``beleg_ablage._freier_tag`` aufruft."""
    return release_tag(datum, job, teil)


def _ziele(
    dateien: dict[str, Path], datum: str, vorhanden: dict[str, list[str]]
) -> dict[str, str]:
    """Je Datei das Release: schon da (zweiter Lauf) oder der erste Teil des Jobs mit
    Platz (``_freier_tag``)."""
    belegt = {tag: len(namen) for tag, namen in vorhanden.items()}
    ziel: dict[str, str] = {}
    for bid, datei in sorted(dateien.items()):
        job = job_von(gp.anbieter_aus_id(bid))
        if datei.name in ziel:
            continue
        da = [
            t
            for t, namen in vorhanden.items()
            if t.startswith(release_tag(datum, job)) and datei.name in namen
        ]
        if da:
            ziel[datei.name] = da[0]
            continue
        tag = _freier_tag(belegt, partial(_teil, datum, job), date.min)
        belegt[tag] = belegt.get(tag, 0) + 1
        ziel[datei.name] = tag
    return ziel


def _lies(gh: Releases, datum: str, jobs: Iterable[str]) -> dict[str, list[str]]:
    """Die Releases dieses Tages je Job (Teil 1, weitere nur bei vollem Vorgänger)."""
    tag = date.fromisoformat(datum)
    vorhanden: dict[str, list[str]] = {}
    for job in sorted(set(jobs)):
        vorhanden.update(_lies_teile(gh, partial(_teil, datum, job), tag))
    return vorhanden


def veroeffentliche(
    ergebnisse: list[gp.Ergebnis],
    bilder: Mapping[str, bytes],
    datum: str,
    ordner: Path,
    gh: Releases | None,
    frist_ende: float | None = None,
    uhr: Callable[[], float] = time.monotonic,
    schlaf: Callable[[float], None] = time.sleep,
) -> Bilanz:
    """Legt die Bögen ab und lädt sie hoch (Modulkopf); ``gh`` None: nur lokal.
    Setzt an jeder Zeile ``bild`` (angekommen) oder ``bild_fehlt`` (Grund)."""
    bilanz = Bilanz()
    plan = lege_boegen(ergebnisse, bilder, datum, ordner)
    if gh is None:
        for e in ergebnisse:
            if e.buendel_id in plan.streifen:
                datei = plan.streifen[e.buendel_id].datei
                e.bild_fehlt = f"nicht veröffentlicht (lokal: {datei})"
            elif e.buendel_id in plan.fehlt:
                e.bild_fehlt = plan.fehlt[e.buendel_id]
        return bilanz
    jobs = {job_von(gp.anbieter_aus_id(bid)) for bid in plan.streifen}
    try:
        vorhanden = _lies(gh, datum, jobs)
    except GhFehler as fehler:
        bilanz.fehler.append(f"Releases nicht lesbar: {fehler}")
        _vermerke(ergebnisse, plan, {}, {}, GRUND_RELEASES)
        return bilanz
    dateien = {bid: s.datei for bid, s in sorted(plan.streifen.items())}
    ziel = _ziele(dateien, datum, vorhanden)
    neu: dict[str, list[Bild]] = {}
    for name, tag in sorted(ziel.items()):
        if name not in vorhanden.get(tag, []):
            datei = next(d for d in dateien.values() if d.name == name)
            neu.setdefault(tag, []).append(Bild(datei, False))
    for tag, liste in sorted(neu.items()):
        _lege_release_an(tag, vorhanden, gh, bilanz, frist_ende, uhr)
        _lade_tag(tag, liste, vorhanden, gh, bilanz, frist_ende, uhr, schlaf)
    grund = GRUND_FRIST if bilanz.ausgelassen else GRUND_FEHLER
    if bilanz.fehler:
        grund = f"{GRUND_FEHLER}: {bilanz.fehler[-1][:160]}"
    if bilanz.ratenlimit:
        grund = GRUND_RATENLIMIT
    _vermerke(ergebnisse, plan, ziel, vorhanden, grund)
    return bilanz


def _lege_release_an(tag, vorhanden, gh, bilanz, frist_ende, uhr) -> None:
    """Legt ein fehlendes Release an (solange Zeit ist); ein Release, das ein anderer
    Teil des Jobs gerade angelegt hat, ist da (``release_schon_da``)."""
    if tag in vorhanden or (frist_ende and uhr() >= frist_ende):
        return
    try:
        gh.release_anlegen(tag, f"Gegenprobe {tag.removeprefix(PREFIX)}")
        vorhanden[tag] = []
    except GhFehler as fehler:
        if release_schon_da(fehler):
            vorhanden[tag] = []
        else:
            bilanz.fehler.append(f"{tag}: {fehler}")


def _vermerke(ergebnisse, plan: Bogenplan, ziel, vorhanden, grund: str) -> None:
    """``bild`` für angekommene Bögen, ``bild_fehlt`` mit Grund für alle anderen."""
    for e in ergebnisse:
        streifen = plan.streifen.get(e.buendel_id)
        if streifen is None:
            if e.buendel_id in plan.fehlt:
                e.bild, e.bild_fehlt = None, plan.fehlt[e.buendel_id]
            continue
        tag = ziel.get(streifen.datei.name)
        if tag is not None and streifen.datei.name in vorhanden.get(tag, []):
            e.bild, e.bild_fehlt = url(tag, streifen.datei.name), None
        else:
            e.bild, e.bild_fehlt = None, grund


@dataclass(frozen=True)
class Liste:
    """Die Anhänge der Gegenprobe-Releases am Tag ``stand`` (Belege-Manifest)."""

    stand: date
    urls: frozenset[str]

    def vorhanden(self, adresse: str, mindest_tage: int) -> bool:
        """Zeigt die Seite das Bild? Ja, wenn es in der Liste steht oder jünger ist,
        als je gelöscht wird (``mindest_tage`` vor ``stand``: nach der Liste
        hochgeladen). Eine Adresse außerhalb des Schemas zählt als vorhanden."""
        teile = zerlege(adresse)
        if teile is None or adresse in self.urls:
            return True
        tag_datum = datum_des_tags(teile[0])
        return tag_datum is not None and (self.stand - tag_datum).days < mindest_tage


def als_abschnitt(
    stand: date, bleibt: Mapping[str, Iterable[str]], gesperrt: str | None = None
) -> dict:
    """Der Abschnitt ``SCHLUESSEL`` für das Belege-Manifest; ``loeschen_gesperrt``
    nennt den Grund, wenn das Aufräumen ausgesetzt ist."""
    return {
        "stand": stand.isoformat(),
        "anhaenge": {t: sorted(n) for t, n in sorted(bleibt.items())},
        "loeschen_gesperrt": gesperrt,
    }


def liste(manifest: Path) -> Liste | None:
    """Die Liste aus dem Belege-Manifest; None ohne Datei oder Abschnitt (dann gilt
    jedes Bild als vorhanden). ``ValueError`` bei einem kaputten Abschnitt."""
    if not manifest.is_file():
        return None
    daten = json.loads(manifest.read_text(encoding="utf-8")).get(SCHLUESSEL)
    if daten is None:
        return None
    try:
        urls = frozenset(
            url(tag, n) for tag, namen in daten["anhaenge"].items() for n in namen
        )
        return Liste(date.fromisoformat(daten["stand"]), urls)
    except (KeyError, TypeError, AttributeError) as fehler:
        raise ValueError(
            f"{manifest.name}: Abschnitt {SCHLUESSEL}: {fehler}"
        ) from fehler
