"""Verträge der Stufe 0 ohne Basis: jeder Verstoß ist rot und nennt Ort und Regel.

Geprüft wird an einem kleinen Projekt im Wegwerfordner, das alle Verträge hält;
jeder Test bricht genau eine Stelle und erwartet genau ihre Meldung.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import pytest

from scripts import waechter_vertraege as wv

RADAR = """\
jobs:
  radar:
    timeout-minutes: 60
"""
GERAETE = """\
jobs:
  lauf:
    timeout-minutes: 330
    steps:
      - name: Gerätepreise lesen
        run: python scripts/geraete_methode.py
      - name: Daten committen
        run: git add data/state/geraete_methode
      - name: Seite bauen
        id: render
        run: python -m render
      - name: Ausliefern und live prüfen
        if: ${{ !cancelled() && steps.render.outputs.gerendert == 'true' }}
        run: scripts/render_deploy.sh geraete.html
"""
DEPLOY = """\
for versuch in 1 2 3; do
  heute=$(date -u +%Y-%m-%d)
done
exit 1
"""


def _schreibe(wurzel: Path, pfad: str, inhalt: str | bytes) -> Path:
    ziel = wurzel / pfad
    ziel.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(inhalt, bytes):
        ziel.write_bytes(inhalt)
    else:
        ziel.write_text(inhalt, encoding="utf-8")
    return ziel


def _herkunft(wurzel: Path, ordner: str, eintraege: list[dict]) -> None:
    _schreibe(wurzel, f"{ordner}/_herkunft.json", json.dumps({"eintraege": eintraege}))


def _eintrag(datei: str, roh: bytes, **mehr) -> dict:
    return {
        "datei": datei,
        "url": "https://x.test/a",
        "sha256_roh": hashlib.sha256(roh).hexdigest(),
        **mehr,
    }


@pytest.fixture
def projekt(tmp_path: Path) -> Path:
    _schreibe(tmp_path, wv.CLAUDE_MD, "# Regeln\n")
    for ordner in wv.waechter_claude.ORDNER_CLAUDE_MD:
        _schreibe(tmp_path, f"{ordner}/CLAUDE.md", "# Ordner\n")
    _schreibe(tmp_path, wv.RADAR, RADAR)
    _schreibe(tmp_path, wv.GERAETE, GERAETE)
    _schreibe(tmp_path, wv.SETTINGS, "job_frist_sekunden: 3600\n")
    _schreibe(tmp_path, wv.DEPLOY, DEPLOY)
    _schreibe(tmp_path, "tests/test_a.py", "def test_a():\n    assert True\n")
    roh = b"<html>echt</html>"
    _schreibe(tmp_path, "tests/fixtures/x/seite.html.gz", gzip.compress(roh))
    _herkunft(tmp_path, "tests/fixtures/x", [_eintrag("seite.html.gz", roh)])
    _schreibe(tmp_path, "tests/fixtures/bestand/2026-10-03/state/a.json", "{}")
    return tmp_path


def _ersetze(wurzel: Path, pfad: str, alt: str, neu: str) -> None:
    ziel = wurzel / pfad
    text = ziel.read_text(encoding="utf-8")
    assert alt in text, alt
    ziel.write_text(text.replace(alt, neu), encoding="utf-8")


def test_das_beispielprojekt_haelt_alle_vertraege(projekt):
    assert wv.pruefe(projekt) == []


def test_claude_md_mit_101_zeilen_ist_rot(projekt):
    _schreibe(projekt, wv.CLAUDE_MD, "x\n" * 101)
    assert wv.pruefe(projekt) == ["CLAUDE.md hat 101 Zeilen, erlaubt 100"]


def test_claude_md_mit_100_zeilen_ist_gruen(projekt):
    _schreibe(projekt, wv.CLAUDE_MD, "x\n" * 100)
    assert wv.pruefe(projekt) == []


def test_claude_md_ueber_10000_bytes_ist_rot(projekt):
    _schreibe(projekt, wv.CLAUDE_MD, "x" * 10001)
    assert wv.pruefe(projekt) == ["CLAUDE.md hat 10001 Bytes, erlaubt 10000"]


def test_fehlende_claude_md_ist_rot(projekt):
    (projekt / wv.CLAUDE_MD).unlink()
    assert wv.pruefe(projekt) == ["CLAUDE.md fehlt"]


def test_fixture_ohne_eintrag_ist_rot(projekt):
    _schreibe(projekt, "tests/fixtures/x/erfunden.html", "<p>nachgebaut</p>")
    assert wv.pruefe(projekt) == [
        "tests/fixtures/x/erfunden.html: kein Eintrag in _herkunft.json"
    ]


def test_fixture_in_ordner_ohne_herkunft_ist_rot(projekt):
    _schreibe(projekt, "tests/fixtures/sample.xml", "<rss/>")
    assert wv.pruefe(projekt) == [
        "tests/fixtures/sample.xml: _herkunft.json fehlt im Ordner"
    ]


def test_veraenderte_fixture_ist_rot(projekt):
    _schreibe(
        projekt, "tests/fixtures/x/seite.html.gz", gzip.compress(b"<html>neu</html>")
    )
    assert wv.pruefe(projekt) == [
        "tests/fixtures/x/seite.html.gz: sha256 weicht vom Eintrag in _herkunft.json ab"
    ]


def test_sha256_einer_gz_gilt_fuer_den_entpackten_inhalt(projekt):
    roh = b"<html>echt</html>"
    _schreibe(projekt, "tests/fixtures/x/seite.html.gz", gzip.compress(roh, mtime=1))
    assert wv.pruefe(projekt) == []


def test_eintrag_ohne_beleg_ist_rot(projekt):
    roh = b"<html>echt</html>"
    eintrag = _eintrag("seite.html.gz", roh)
    del eintrag["url"]
    _herkunft(projekt, "tests/fixtures/x", [eintrag])
    assert wv.pruefe(projekt) == [
        "tests/fixtures/x/seite.html.gz: Eintrag ohne"
        " url oder quelle oder abgeleitet_aus"
    ]


def test_abgeleitete_datei_mit_quelle_ist_gruen(projekt):
    roh = b"text aus dem pdf"
    _schreibe(projekt, "tests/fixtures/x/seite.txt", roh)
    eintraege = [
        _eintrag("seite.html.gz", b"<html>echt</html>"),
        {"datei": "seite.txt", "abgeleitet_aus": "seite.pdf"}
        | {"sha256_roh": hashlib.sha256(roh).hexdigest()},
    ]
    _herkunft(projekt, "tests/fixtures/x", eintraege)
    assert wv.pruefe(projekt) == []


def test_eingetragene_aber_fehlende_datei_ist_rot(projekt):
    roh = b"<html>echt</html>"
    _herkunft(
        projekt,
        "tests/fixtures/x",
        [_eintrag("seite.html.gz", roh), _eintrag("weg.html", roh)],
    )
    assert wv.pruefe(projekt) == [
        "tests/fixtures/x/weg.html: in _herkunft.json eingetragen, Datei fehlt"
    ]


def test_unlesbare_herkunft_ist_rot(projekt):
    _schreibe(projekt, "tests/fixtures/x/_herkunft.json", "{kaputt")
    assert wv.pruefe(projekt) == [
        "tests/fixtures/x/seite.html.gz: _herkunft.json nicht lesbar"
    ]


def test_schnappschuss_zaehlt_hier_nicht(projekt):
    _schreibe(projekt, "tests/fixtures/bestand/2026-10-03/state/b.json", "{}")
    assert wv.pruefe(projekt) == []


@pytest.mark.parametrize(
    ("code", "name"),
    [
        ("import inspect\nq = inspect.getsource(int)\n", "getsource"),
        ("from inspect import getsourcelines\n", "getsourcelines"),
        ("import linecache\n", "linecache"),
        ("import inspect as i\nq = i.findsource(int)\n", "findsource"),
    ],
)
def test_quelltext_ueber_inspect_ist_rot(projekt, code, name):
    _schreibe(projekt, "tests/test_b.py", code)
    meldungen = wv.pruefe(projekt)
    assert meldungen and all(f"liest Quelltext über {name}" in m for m in meldungen)
    assert all(m.startswith("tests/test_b.py:") for m in meldungen)


def test_inspect_ohne_quelltext_ist_gruen(projekt):
    _schreibe(
        projekt, "tests/test_b.py", "import inspect\nx = inspect.signature(int)\n"
    )
    assert wv.pruefe(projekt) == []


def test_jobfrist_ohne_passendes_timeout_ist_rot(projekt):
    _ersetze(projekt, wv.RADAR, "timeout-minutes: 60", "timeout-minutes: 75")
    assert wv.pruefe(projekt) == [
        "config/settings.yaml: job_frist_sekunden 3600 ≠"
        " .github/workflows/radar.yml timeout 75 min"
    ]


@pytest.mark.parametrize("schritt", ["Daten committen", "Seite bauen"])
def test_seitenbau_mit_continue_on_error_ist_rot(projekt, schritt):
    _ersetze(
        projekt,
        wv.GERAETE,
        f"      - name: {schritt}\n",
        f"      - name: {schritt}\n        continue-on-error: true\n",
    )
    assert wv.pruefe(projekt) == [
        f".github/workflows/geraete-methode.yml: Schritt {schritt!r} schluckt Fehler"
        " (continue-on-error)"
    ]


def test_schritte_ueber_mehrere_jobs_zaehlen_wie_einer(projekt):
    """Seit aadb972: ein Job je Anbieter liest, ``sammeln`` committet und baut."""
    _ersetze(
        projekt,
        wv.GERAETE,
        "      - name: Daten committen\n",
        "  sammeln:\n    steps:\n      - name: Daten committen\n",
    )
    assert wv.pruefe(projekt) == []
    _ersetze(projekt, wv.GERAETE, "- name: Seite bauen", "- name: Daten committen")
    meldungen = wv.pruefe(projekt)
    assert any("'Daten committen' 2-mal" in m for m in meldungen), meldungen


def test_doppelter_schrittname_ist_nicht_pruefbar_und_rot(projekt):
    _ersetze(projekt, wv.GERAETE, "- name: Seite bauen", "- name: Daten committen")
    meldungen = wv.pruefe(projekt)
    assert any("'Daten committen' 2-mal" in m for m in meldungen), meldungen


@pytest.mark.parametrize(
    ("pfad", "alt", "neu", "meldung"),
    [
        (
            wv.GERAETE,
            "steps.render.outputs.gerendert == 'true'",
            "steps.render.outcome != 'skipped'",
            "der Render-Hook läuft auch ohne gebaute Seite",
        ),
        (wv.GERAETE, "render_deploy.sh geraete.html", "render_deploy.sh", "live"),
        (wv.DEPLOY, "1 2 3", "1 2", "versucht nicht dreimal"),
        (wv.DEPLOY, "date -u +%Y-%m-%d", "date", "Tagesdatum"),
        (wv.DEPLOY, "exit 1\n", "exit 0\n", "endet nicht rot"),
    ],
)
def test_render_hook_ohne_livepruefung_ist_rot(projekt, pfad, alt, neu, meldung):
    _ersetze(projekt, pfad, alt, neu)
    meldungen = wv.pruefe(projekt)
    assert len(meldungen) == 1 and meldung in meldungen[0], meldungen


def test_render_hook_mit_continue_on_error_ist_rot(projekt):
    _ersetze(
        projekt,
        wv.GERAETE,
        "      - name: Ausliefern und live prüfen\n",
        "      - name: Ausliefern und live prüfen\n        continue-on-error: true\n",
    )
    assert wv.pruefe(projekt) == [
        ".github/workflows/geraete-methode.yml: der Render-Hook schluckt Fehler"
    ]


@pytest.mark.parametrize(
    "zeile", ["git add data/ site/", "git add site", "git add -f site/x"]
)
def test_workflow_der_site_committet_ist_rot(projekt, zeile):
    """Seit 04.12.2026 baut Render die Seite; ein Commit von site/ ist rot."""
    _schreibe(projekt, ".github/workflows/x.yml", f"jobs:\n  x:\n    run: {zeile}\n")
    assert wv.pruefe(projekt) == [
        ".github/workflows/x.yml:3: committet site/ (Render baut die Seite)"
    ]


def test_ein_pfad_der_site_nur_enthaelt_bleibt_gruen(projekt):
    _schreibe(projekt, ".github/workflows/x.yml", "run: git add data/state/site_a\n")
    assert wv.pruefe(projekt) == []


def test_fehlender_workflow_ist_rot(projekt):
    """Ohne den Geräte-Workflow bleiben Radar-Frist und site-Regel grün."""
    (projekt / wv.GERAETE).unlink()
    meldungen = wv.pruefe(projekt)
    assert meldungen and all("nicht prüfbar" in m for m in meldungen)
    assert len(meldungen) == len(wv.REGELN) - 2


def test_fehlende_ordner_claude_md_ist_rot(projekt):
    (projekt / wv.waechter_claude.ORDNER_CLAUDE_MD[1] / "CLAUDE.md").unlink()
    assert wv.pruefe(projekt) == ["src/telco_radar/report/CLAUDE.md fehlt"]
