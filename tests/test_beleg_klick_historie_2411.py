"""Das Manifest liest auch die Klick-Ergebnisse früherer Stände (Befund 24.11.2026).

Der Geräte-Lauf checkte 23 Sekunden vor dem Klick-Commit aus: die Bilder lagen im
Release, sein Arbeitsbaum trug aber die Klick-Ergebnisse vom Vortag, also hatte das
Manifest keine Bildfolge für die Positionen des 24.11. Jetzt liest
``scripts/belege_manifest.py`` je Tag den jüngsten Stand aus der Git-Historie dazu.
Feste Tage, ein echtes Git im Wegwerfordner, kein Netz.
"""

from __future__ import annotations

import json
import os
import subprocess
from datetime import date
from pathlib import Path

import pytest
from test_beleg_skripte import lade_skript

from telco_radar.beleg_folgen import lies_folgen
from telco_radar.beleg_klick_historie import (
    FRISCH_TAGE,
    ergebnisse_der_historie,
)
from telco_radar.beleg_regeln import KENNUNG_LAENGE
from telco_radar.klick_vertrag import FORMAT, ORDNER

HEUTE = date(2026, 11, 24)
K_GESTERN = "a" * 64
K_HEUTE = "b" * 64
ANSICHT = "c3c3c3c3c3c3"


def _ergebnis(tag: str, beleg_id: str) -> dict:
    return {
        "format": FORMAT,
        "datum": tag,
        "seiten": [
            {
                "kombinationen": [
                    {
                        "beleg": {
                            "beleg_id": beleg_id,
                            "bildfolge": [
                                {
                                    "schritt": "tarif",
                                    "text": f"Tarif vom {tag}",
                                    "ansicht": ANSICHT,
                                },
                                {"schritt": "preis", "text": "Preis"},
                            ],
                            "bildfolge_fehlt": [],
                        }
                    }
                ]
            }
        ],
    }


def _git(root: Path, *argv: str, tag: str | None = None) -> None:
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.test",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.test",
        "PATH": os.environ["PATH"],
        "HOME": str(root),
    }
    if tag:
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = f"{tag}T02:36:45+00:00"
    subprocess.run(["git", *argv], cwd=root, check=True, env=env, capture_output=True)


def _schreibe(root: Path, tag: str, beleg_id: str) -> None:
    datei = root / ORDNER / "vodafone.json"
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_text(json.dumps(_ergebnis(tag, beleg_id)), encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", f"klick {tag}", tag=tag)


@pytest.fixture
def repo(tmp_path):
    """Ein Arbeitsordner mit ``origin`` (der Lauf liest ``origin/main``)."""
    ursprung = tmp_path / "ursprung.git"
    arbeit = tmp_path / "arbeit"
    for ordner in (ursprung, arbeit):
        ordner.mkdir()
    _git(ursprung, "init", "-q", "--bare", "-b", "main")
    _git(arbeit, "init", "-q", "-b", "main")
    _git(arbeit, "remote", "add", "origin", str(ursprung))
    _schreibe(arbeit, "2026-11-23", K_GESTERN)
    _schreibe(arbeit, "2026-11-24", K_HEUTE)
    _git(arbeit, "push", "-q", "origin", "main")
    return arbeit


def _kennungen(ergebnisse: list[dict]) -> set[str]:
    return set(lies_folgen(ergebnisse))


def test_die_historie_liefert_den_stand_jedes_tages(repo):
    """Im Arbeitsbaum steht nur der jüngste Lauf; die Historie nennt auch den von
    gestern, dessen Beschriftung der Lauf sonst nicht mehr kennt."""
    ergebnisse, hinweise = ergebnisse_der_historie(repo, HEUTE, ref="HEAD", holen=False)
    assert hinweise == []
    assert _kennungen(ergebnisse) == {
        K_GESTERN[:KENNUNG_LAENGE],
        K_HEUTE[:KENNUNG_LAENGE],
    }


def test_gegenprobe_ein_stand_vor_dem_fenster_zaehlt_nicht(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _schreibe(tmp_path, "2026-11-01", "d" * 64)
    _schreibe(tmp_path, "2026-11-24", K_HEUTE)
    ergebnisse, _ = ergebnisse_der_historie(tmp_path, HEUTE, ref="HEAD", holen=False)
    assert _kennungen(ergebnisse) == {K_HEUTE[:KENNUNG_LAENGE]}
    assert FRISCH_TAGE == 3


def test_ohne_git_bleibt_es_beim_arbeitsbaum_mit_benanntem_grund(tmp_path):
    ergebnisse, hinweise = ergebnisse_der_historie(
        tmp_path, HEUTE, ref="HEAD", holen=False
    )
    assert ergebnisse == []
    assert hinweise and "nicht lesbar" in hinweise[0]


def test_das_manifest_kennt_die_ansicht_eines_vortags_ohne_dessen_datei(repo):
    """Der Arbeitsbaum trägt nur K_HEUTE; die Zuordnung der Position von gestern wird
    aus der Historie gesichert (``ansichten/<Tag>.json``)."""
    (repo / ORDNER / "vodafone.json").write_text(
        json.dumps(_ergebnis("2026-11-24", K_HEUTE)), encoding="utf-8"
    )
    modul = lade_skript("belege_manifest")
    from beleg_attrappe import AttrappeReleases

    assert (
        modul.main(
            ["--root", str(repo), "--heute", HEUTE.isoformat()],
            gh=AttrappeReleases({}),
        )
        == 0
    )
    gesichert = repo / "data/state/geraete_lauf/belege/ansichten/2026-11-23.json"
    assert gesichert.is_file(), "Zuordnung von gestern fehlt"
    assert K_GESTERN[:KENNUNG_LAENGE] in json.loads(
        gesichert.read_text(encoding="utf-8")
    )
