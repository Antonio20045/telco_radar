"""Datumsprüfung beim Veröffentlichen (scripts/render_deploy.sh).

Die Geräteseite muss das Datum der eingecheckten Preis-Tabelle tragen
(zusammenfassung-alle.json, Feld abgerufen_am), nicht den Kalendertag:
Am 12.12.2026 stoppte die alte Prüfung zu Recht den alten Bestand,
blockierte nach Mitternacht UTC aber auch die neueste Tabelle
(Tabelle 12.12., Prüfung 13.12. verlangte 2026-12-13). Alte Stände
fängt die neue Regel weiter: Seite mit älterem Datum als die Tabelle
ist rot. Andere Seiten (index.html, Tagesbericht) tragen weiter das
Tagesdatum. Fehlt die Zusammenfassung oder das Feld, bricht der
Deploy laut ab statt zu raten.

Getestet wird das Skript selbst, ohne Netz: ein curl-Stub liefert als
Live-Seite die Fixture-Datei und vermerkt jeden Bau, den jemand anstoesst.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKRIPT = ROOT / "scripts" / "render_deploy.sh"

CURL_STUB = """#!/usr/bin/env bash
# Test-Stub: POST (Bau anstossen) -> Vermerk und 202, GET -> Fixture-Seite.
ziel=""
post=0
while [ $# -gt 0 ]; do
  case "$1" in
    -o) ziel="$2"; shift 2 ;;
    -X) [ "$2" = "POST" ] && post=1; shift 2 ;;
    *) shift ;;
  esac
done
if [ "$post" = 1 ]; then
  echo bau >> "$STUB_BAUTEN"
  printf '202'
else
  cp "$STUB_SEITE" "$ziel"
fi
"""


def _lauf(tmp_path: Path, seite: str, seiten_datum: str,
          zusammenfassung: dict | None) -> subprocess.CompletedProcess:
    """render_deploy.sh gegen Fixture-Seite und Fixture-Zusammenfassung.

    zusammenfassung=None heißt: die Datei fehlt ganz.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "curl"
    stub.write_text(CURL_STUB, encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

    seiten_datei = tmp_path / seite
    seiten_datei.write_text(
        f"<html><body>Stand {seiten_datum}</body></html>", encoding="utf-8")

    zusammenfassung_datei = tmp_path / "zusammenfassung-alle.json"
    if zusammenfassung is not None:
        zusammenfassung_datei.write_text(
            json.dumps(zusammenfassung), encoding="utf-8")

    umgebung = dict(os.environ)
    umgebung.update({
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOOK": "https://example.invalid/hook",
        "PRUEFE_PAUSE": "0",
        "PRUEFE_RUNDEN": "2",
        "LOKALE_SEITE": str(seiten_datei),
        "ZUSAMMENFASSUNG": str(zusammenfassung_datei),
        "LIVE_BASIS": "https://example.invalid",
        "STUB_SEITE": str(seiten_datei),
        "STUB_BAUTEN": str(tmp_path / "bauten.txt"),
    })
    return subprocess.run(
        ["bash", str(SKRIPT), seite],
        env=umgebung, capture_output=True, text=True, timeout=60,
    )


def test_geraeteseite_mit_tabellendatum_geht_durch(tmp_path):
    # Tabellendatum weit in der Vergangenheit: der Kalendertag darf
    # keine Rolle spielen, sonst blockiert Mitternacht die Tabelle.
    lauf = _lauf(tmp_path, "geraete.html", "2026-01-15",
                 {"abgerufen_am": "2026-01-15"})
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    assert "traegt 2026-01-15" in lauf.stdout


def test_eine_veroeffentlichung_stoesst_keinen_zweiten_bau_an(tmp_path):
    # Render baut jeden Commit auf main selbst. Im Dezember 2026 baute der
    # Hook denselben Stand noch einmal, bis die Bauminuten verbraucht waren.
    lauf = _lauf(tmp_path, "geraete.html", "2026-01-15",
                 {"abgerufen_am": "2026-01-15"})
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr
    bauten = tmp_path / "bauten.txt"
    assert not bauten.exists(), "erwartet: 0 angestossene Bauten, es waren mehr"


def test_geraeteseite_mit_altem_datum_scheitert(tmp_path):
    # Seite älter als die eingecheckte Tabelle: alter Stand, rot.
    lauf = _lauf(tmp_path, "geraete.html", "2026-01-10",
                 {"abgerufen_am": "2026-01-15"})
    assert lauf.returncode == 1
    assert "traegt 2026-01-15 nicht" in lauf.stdout


def test_fehlende_zusammenfassung_bricht_laut_ab(tmp_path):
    lauf = _lauf(tmp_path, "geraete.html", "2026-01-15", None)
    assert lauf.returncode == 1
    assert "nicht lesbar" in lauf.stdout


def test_fehlendes_feld_bricht_laut_ab(tmp_path):
    lauf = _lauf(tmp_path, "geraete.html", "2026-01-15", {"zeilen_gesamt": 1})
    assert lauf.returncode == 1
    assert "nicht lesbar" in lauf.stdout


def test_indexseite_traegt_weiter_das_tagesdatum(tmp_path):
    heute = datetime.now(timezone.utc).date()
    lauf = _lauf(tmp_path, "index.html", heute.isoformat(),
                 {"abgerufen_am": "2026-01-15"})
    assert lauf.returncode == 0, lauf.stdout + lauf.stderr

    gestern = heute - timedelta(days=1)
    lauf = _lauf(tmp_path, "index.html", gestern.isoformat(),
                 {"abgerufen_am": "2026-01-15"})
    assert lauf.returncode == 1
    assert f"traegt {heute.isoformat()} nicht" in lauf.stdout
