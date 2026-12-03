"""Git-Historie der Klick-Läufe: eine Gesamtfrist, Hinweise auf der Seite (24.11.).

Prüfer #243: die Git-Aufrufe hatten je 60 s statt einer gemeinsamen Restzeit, und
ein Git-Fehler stand nur auf stderr. Jetzt teilen sich alle Aufrufe ``GESAMT_FRIST_S``;
läuft sie ab, entfällt nur die Ergänzung, und der Hinweis steht im Manifest und als
Ausfall „Belegbilder“ auf der Seite. Feste Tage, ein vorgetäuschtes Git, kein Netz.
"""

from __future__ import annotations

import subprocess
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from telco_radar.beleg_klick_historie import (
    FRIST_S,
    GESAMT_FRIST_S,
    HINWEIS_FRIST,
    ergebnisse_der_historie,
)
from telco_radar.beleg_manifest import (
    MANIFEST_NAME,
    baue_manifest,
    lies_manifest,
    schreibe,
)
from telco_radar.report import geraete_belege

HEUTE = date(2026, 11, 24)


class Uhr:
    def __init__(self) -> None:
        self.jetzt = 1000.0

    def __call__(self) -> float:
        return self.jetzt


def _git_der_langsam_ist(uhr: Uhr, je_aufruf_s: float, frist_je_aufruf: list[float]):
    """Ein Git, dessen Aufruf ``je_aufruf_s`` Sekunden braucht; es merkt sich das
    ``timeout``, das ihm der Aufrufer gab."""

    def lauf(argv, **kwargs):
        frist_je_aufruf.append(kwargs["timeout"])
        uhr.jetzt += je_aufruf_s
        ausgabe = "h1 2026-11-24\nh0 2026-11-23\n" if argv[1] == "log" else ""
        return subprocess.CompletedProcess(argv, 0, ausgabe, "")

    return lauf


def test_alle_git_aufrufe_teilen_sich_die_gesamtfrist(tmp_path):
    uhr, fristen = Uhr(), []
    lauf = _git_der_langsam_ist(uhr, 50.0, fristen)
    ergebnisse, hinweise = ergebnisse_der_historie(
        tmp_path, HEUTE, lauf=lauf, holen=True, frist_s=GESAMT_FRIST_S, uhr=uhr
    )
    assert ergebnisse == []
    assert hinweise == [HINWEIS_FRIST.format(s=int(GESAMT_FRIST_S))]
    assert all(f <= FRIST_S for f in fristen)
    assert fristen[-1] < FRIST_S, "der letzte Aufruf bekam nur die Restzeit"
    assert uhr.jetzt - 1000.0 <= GESAMT_FRIST_S + 50.0, "kein Aufruf nach der Frist"


def test_ohne_ablauf_gibt_es_keinen_hinweis(tmp_path):
    uhr, fristen = Uhr(), []
    lauf = _git_der_langsam_ist(uhr, 1.0, fristen)
    _, hinweise = ergebnisse_der_historie(
        tmp_path, HEUTE, lauf=lauf, holen=True, frist_s=GESAMT_FRIST_S, uhr=uhr
    )
    assert hinweise == []


def test_der_hinweis_steht_im_manifest_und_als_ausfall_auf_der_seite(tmp_path):
    manifest = baue_manifest({}, HEUTE)
    manifest["hinweise"] = [HINWEIS_FRIST.format(s=120)]
    schreibe(tmp_path / MANIFEST_NAME, manifest)
    assert lies_manifest(tmp_path / MANIFEST_NAME).hinweise == (
        HINWEIS_FRIST.format(s=120),
    )

    umgebung = SimpleNamespace(globals={})
    ausfaelle = geraete_belege.installiere(umgebung, tmp_path, [{"date": "2026-11-24"}])
    treffer = [
        a for a in ausfaelle if "Bildfolgen der Vortage nicht gelesen" in a.grund
    ]
    assert treffer and treffer[0].teil == geraete_belege.TEIL
    assert "Bildfolgen der Vortage" in (treffer[0].satz or "")


def test_ohne_hinweis_kein_ausfall_und_kein_schluessel(tmp_path):
    schreibe(tmp_path / MANIFEST_NAME, baue_manifest({}, HEUTE))
    assert lies_manifest(tmp_path / MANIFEST_NAME).hinweise == ()
    assert "hinweise" not in Path(tmp_path / MANIFEST_NAME).read_text(encoding="utf-8")
