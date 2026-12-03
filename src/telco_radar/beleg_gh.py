"""Die GitHub-CLI hinter ``beleg_ablage``: ``gh``-Aufrufe für Releases und Anhänge.

``GhBasis`` kapselt jeden Aufruf (``runner`` im Test austauschbar), macht aus Fehlern
``GhFehler`` und liest mit ``verbleibend`` die restlichen Aufrufe des Stundenlimits
(``gh api rate_limit`` zählt selbst nicht). Außer ``gh`` gibt es kein Netz; das Token
liegt nur in der Umgebung (``GH_TOKEN``), nie in Argumenten oder Ausgaben.

Lesen ohne die ganze Liste (22.11.2026: ``gh api --paginate releases`` mit allen
Anhängen aller Releases, rund 15.000 Anhänge und 28 MB, riss mit „stream error …
CANCEL“ und „We couldn't respond to your request in time“): ``anhaenge_von`` liest
genau die Releases, die der Aufrufer braucht (``releases/tags/<tag>``, ein Aufruf je
Release). Jeder Lesezugriff wiederholt bei 5xx, „stream error“ und Zeitüberschreitung
des Servers höchstens ``LESEVERSUCHE`` Mal mit Pausen (``LESE_PAUSEN_S``); danach
nennt ``GhFehler`` die Zahl der Versuche. Ein Ratenlimit, ein 403 und die Frist des
Laufs (``GhZeit``) werden nie wiederholt.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .beleg_regeln import REPO, ist_beleg_tag

Runner = Callable[[Sequence[str]], "subprocess.CompletedProcess[str]"]

LESEVERSUCHE = 4
"""Versuche je Lesezugriff bei vorübergehenden Fehlern des Servers."""
LESE_PAUSEN_S = (3.0, 8.0, 20.0)
"""Pause vor dem 2., 3. und 4. Versuch."""
_LESE_WIEDERHOLBAR = re.compile(
    r"HTTP 5\d\d|stream error|CANCEL|couldn.t respond|connection reset|"
    r"unexpected EOF|timed? ?out",
    re.IGNORECASE,
)
"""Meldungen, bei denen eine Wiederholung lohnt (Last oder Abbruch bei GitHub)."""
_NICHT_GEFUNDEN = re.compile(r"HTTP 404|Not Found", re.IGNORECASE)


class GhFehler(RuntimeError):
    """Ein ``gh``-Aufruf ist gescheitert; die Meldung nennt nur den Befehl."""


class GhZeit(GhFehler):
    """Die Frist des Laufs ist abgelaufen (Timeout des Aufrufs): keine Wiederholung."""


class GhBasis:
    """Die Release-Aufrufe der GitHub-CLI (``runner`` im Test austauschbar); welche
    Releases sie liest, sagt ``_schema`` (``gegenprobe_ablage``: die Gegenprobe).
    ``beleg_ablage.Gh`` ist sie mit dem Standard-Runner."""

    _schema = staticmethod(ist_beleg_tag)

    def __init__(
        self,
        runner: Runner,
        repo: str = REPO,
        schlaf: Callable[[float], None] = time.sleep,
    ) -> None:
        self._runner, self._repo, self._schlaf = runner, repo, schlaf

    def _gh(self, *argumente: str) -> str:
        argv = ["gh", *argumente]
        try:
            fertig = self._runner(argv)
        except subprocess.TimeoutExpired as fehler:
            raise GhZeit(f"gh {argumente[0]} {argumente[1]}: {fehler}") from fehler
        except OSError as fehler:
            raise GhFehler(f"gh {argumente[0]} {argumente[1]}: {fehler}") from fehler
        if fertig.returncode != 0:
            letzte = (fertig.stderr or "").strip().splitlines()[-1:] or ["ohne Meldung"]
            raise GhFehler(
                f"gh {argumente[0]} {argumente[1]}: "
                f"Exit {fertig.returncode}: {letzte[0]}"
            )
        return fertig.stdout or ""

    def _lies(self, *argumente: str) -> str:
        """Ein Lesezugriff mit begrenzter Wiederholung (Modulkopf)."""
        letzter: GhFehler | None = None
        for versuch in range(1, LESEVERSUCHE + 1):
            try:
                return self._gh(*argumente)
            except GhZeit:
                raise
            except GhFehler as fehler:
                letzter = fehler
                if "rate limit" in str(fehler).lower() or not _LESE_WIEDERHOLBAR.search(
                    str(fehler)
                ):
                    raise
            if versuch < LESEVERSUCHE:
                self._schlaf(LESE_PAUSEN_S[min(versuch - 1, len(LESE_PAUSEN_S) - 1)])
        raise GhFehler(f"{letzter} (nach {LESEVERSUCHE} Versuchen)")

    def anhaenge_von(self, tags: Sequence[str]) -> dict[str, list[str]]:
        """Die Anhänge der genannten Releases (``releases/tags``, ein Aufruf je Tag).
        Ein Release, das es nicht gibt (HTTP 404), fehlt im Ergebnis; Tags außerhalb
        des Schemas werden nicht angefasst; ``GhFehler`` bei anderen Lesefehlern."""
        ergebnis: dict[str, list[str]] = {}
        for tag in dict.fromkeys(t for t in tags if self._schema(t)):
            try:
                roh = self._lies(
                    "api",
                    f"repos/{self._repo}/releases/tags/{tag}",
                    "--jq",
                    "[.assets[].name]",
                )
            except GhFehler as fehler:
                if _NICHT_GEFUNDEN.search(str(fehler)):
                    continue
                raise
            try:
                namen = json.loads(roh)
                if not isinstance(namen, list):
                    raise TypeError("keine Liste")
                ergebnis[tag] = sorted(str(n) for n in namen)
            except (ValueError, TypeError) as fehler:
                raise GhFehler(f"gh api {tag}: Antwort unlesbar: {fehler}") from fehler
        return ergebnis

    def _releases(self, feld: str, jq: str) -> dict[str, Any]:
        """Je Release im Schema ``feld`` aus ``jq``, eine JSON-Zeile je Release (Listen
        reißen beim Blättern nicht); ``GhFehler`` bei Lese- und Formatfehlern."""
        argv = ["api", "--paginate", f"repos/{self._repo}/releases?per_page=100"]
        ausgabe = self._gh(*argv, "--jq", f".[] | {{tag: .tag_name, {feld}: {jq}}}")
        ergebnis: dict[str, Any] = {}
        for zeile in ausgabe.splitlines():
            if not zeile.strip():
                continue
            try:
                eintrag = json.loads(zeile)
                tag, wert = str(eintrag["tag"]), eintrag[feld]
            except (ValueError, KeyError, TypeError) as fehler:
                raise GhFehler(f"gh api: Antwort unlesbar: {fehler}") from fehler
            if self._schema(tag):
                ergebnis[tag] = wert
        return ergebnis

    def anhaenge(self) -> dict[str, list[str]]:
        """Alle Releases im Schema mit ihren Anhängen (die ganze Liste, bei vielen
        Anhängen zu groß: ``release_tags`` und ``anhaenge_von`` lesen nur, was gebraucht
        wird); wirft ``GhFehler`` bei Lesefehlern."""
        roh = self._releases("dateien", "[.assets[].name]")
        try:
            return {
                tag: sorted(str(d) for d in dateien) for tag, dateien in roh.items()
            }
        except TypeError as fehler:
            raise GhFehler(f"gh api: Antwort unlesbar: {fehler}") from fehler

    def hochgeladen_am(self) -> dict[str, dict[str, str]]:
        """Uploadzeit jedes Anhangs der Belege-Releases; wirft ``GhFehler`` bei
        Lesefehlern."""
        jq = "([.assets[] | {key: .name, value: .created_at}] | from_entries)"
        roh = self._releases("zeiten", jq)
        try:
            return {t: {str(k): str(v) for k, v in z.items()} for t, z in roh.items()}
        except (AttributeError, TypeError) as fehler:
            raise GhFehler(f"gh api: Antwort unlesbar: {fehler}") from fehler

    def verbleibend(self) -> int:
        """Die restlichen Aufrufe des Stundenlimits (``gh api rate_limit``, zählt selbst
        nicht); ``GhFehler``, wenn ``gh`` sie nicht nennt."""
        roh = self._gh("api", "rate_limit", "--jq", ".resources.core.remaining")
        try:
            return max(0, int(roh.strip()))
        except ValueError as fehler:
            raise GhFehler(f"gh api rate_limit: Antwort unlesbar: {roh!r}") from fehler

    def release_anlegen(self, tag: str, titel: str) -> None:
        """Legt ein Pre-Release ohne „latest“ an."""
        self._gh(
            "release",
            "create",
            tag,
            "--repo",
            self._repo,
            "--title",
            titel,
            "--notes",
            titel,
            "--prerelease",
            "--latest=false",
        )

    def hochladen(self, tag: str, dateien: Sequence[Path]) -> None:
        """Lädt Dateien hoch; gleiche Namen werden überschrieben."""
        self._gh(
            "release",
            "upload",
            tag,
            *map(str, dateien),
            "--repo",
            self._repo,
            "--clobber",
        )

    def release_loeschen(self, tag: str) -> None:
        """Löscht Release und Tag."""
        self._gh(
            "release", "delete", tag, "--repo", self._repo, "--yes", "--cleanup-tag"
        )

    def asset_loeschen(self, tag: str, datei: str) -> None:
        """Löscht eine Datei eines Releases."""
        self._gh("release", "delete-asset", tag, datei, "--repo", self._repo, "--yes")
