"""Daten-Commit des Tages-Laufs darf nicht am Push scheitern.

Beleg 13.12.2026: Lauf #5 tor-grün, aber main war durch einen Merge
während des Laufs weiter - `git push` scheiterte, Tagesdaten verloren.
`scripts/daten_ablegen.sh` holt vor dem Push den aktuellen Stand und
rebased den Daten-Commit darauf; bei echtem Konflikt scheitert es laut,
statt zu überschreiben. Geprüft an Wegwerf-Repos (Bare-Remote + Klone).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

SKRIPT = Path(__file__).resolve().parents[1] / "scripts" / "daten_ablegen.sh"


def _git(cwd: Path, *args: str) -> str:
    ergebnis = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return ergebnis.stdout.strip()


def _schreibe(pfad: Path, inhalt: str) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(inhalt, encoding="utf-8")


def _welt(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Bare-Remote mit main, dazu Lauf-Klon und Fremd-Klon (bewegt main)."""
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)],
                   check=True, capture_output=True)
    saat = tmp_path / "saat"
    subprocess.run(["git", "clone", str(remote), str(saat)],
                   check=True, capture_output=True)
    _git(saat, "config", "user.name", "Test")
    _git(saat, "config", "user.email", "test@example.invalid")
    _schreibe(saat / "outputs/poc-daten/tabelle-alle.csv", "stand alt\n")
    _schreibe(saat / "code.py", "alt\n")
    _git(saat, "add", ".")
    _git(saat, "commit", "-m", "Saat")
    _git(saat, "push", "origin", "main")

    lauf = tmp_path / "lauf"
    fremd = tmp_path / "fremd"
    for ziel in (lauf, fremd):
        subprocess.run(["git", "clone", str(remote), str(ziel)],
                       check=True, capture_output=True)
        _git(ziel, "config", "user.name", "Test")
        _git(ziel, "config", "user.email", "test@example.invalid")
    return remote, lauf, fremd


def _ablegen(lauf: Path, ausgabe: Path | None = None) -> subprocess.CompletedProcess:
    umgebung = dict(os.environ, GITHUB_REF_NAME="main")
    if ausgabe is not None:
        umgebung["GITHUB_OUTPUT"] = str(ausgabe)
    return subprocess.run(
        ["bash", str(SKRIPT)], cwd=lauf, env=umgebung,
        capture_output=True, text=True,
    )


def _remote_datei(remote: Path, pfad: str) -> str:
    return _git(remote, "show", f"main:{pfad}")


def test_main_bewegt_sich_waehrend_des_laufs_daten_landen_trotzdem(tmp_path):
    remote, lauf, fremd = _welt(tmp_path)
    # Während des Laufs geht main weiter (Code-Änderung, wie ein Merge).
    _schreibe(fremd / "code.py", "neu\n")
    _git(fremd, "commit", "-am", "Merge-artige Änderung")
    _git(fremd, "push", "origin", "main")
    # Der Lauf hat neue Daten.
    _schreibe(lauf / "outputs/poc-daten/tabelle-alle.csv", "stand heute\n")
    ausgabe = tmp_path / "github_output"

    ergebnis = _ablegen(lauf, ausgabe)

    assert ergebnis.returncode == 0, ergebnis.stderr
    # Nur bei abgelegten Daten löst der Tages-Job die Veröffentlichung aus.
    assert ausgabe.read_text(encoding="utf-8") == "abgelegt=true\n"
    assert _remote_datei(remote, "outputs/poc-daten/tabelle-alle.csv") == "stand heute"
    assert _remote_datei(remote, "code.py") == "neu"
    betreff = _git(remote, "log", "-1", "--format=%s", "main")
    assert betreff.startswith("preise: Stand ")


def test_konflikt_scheitert_laut_und_ueberschreibt_nichts(tmp_path):
    remote, lauf, fremd = _welt(tmp_path)
    # Fremd ändert dieselbe Daten-Datei - echter Konflikt.
    _schreibe(fremd / "outputs/poc-daten/tabelle-alle.csv", "stand fremd\n")
    _git(fremd, "commit", "-am", "Fremde Daten")
    _git(fremd, "push", "origin", "main")
    _schreibe(lauf / "outputs/poc-daten/tabelle-alle.csv", "stand heute\n")

    ergebnis = _ablegen(lauf)

    assert ergebnis.returncode != 0
    assert "kollidiert" in ergebnis.stderr
    assert _remote_datei(remote, "outputs/poc-daten/tabelle-alle.csv") == "stand fremd"


def test_keine_neuen_daten_kein_commit(tmp_path):
    remote, lauf, _fremd = _welt(tmp_path)
    vorher = _git(remote, "rev-parse", "main")
    ausgabe = tmp_path / "github_output"

    ergebnis = _ablegen(lauf, ausgabe)

    assert ergebnis.returncode == 0, ergebnis.stderr
    assert "nichts abzulegen" in ergebnis.stdout
    assert _git(remote, "rev-parse", "main") == vorher
    # Ohne neue Daten keine Veröffentlichung auslösen.
    assert ausgabe.read_text(encoding="utf-8") == "abgelegt=false\n"
