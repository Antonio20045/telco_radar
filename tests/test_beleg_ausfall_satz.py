"""Issue #130: kein Befehl und kein Statuscode als Erstes auf der Geräteseite.

Am 14.11.2026 stand unter dem Kopfbild „Nicht neu gebaut: Belegbilder (Manifest nicht
erneuert, … gh release delete: Exit 1: HTTP 502 …)“, obwohl das Manifest frisch war und
nur das Löschen einer abgelaufenen Bildersammlung gescheitert war.

Feste Daten, nie das heutige Datum (CLAUDE.md Regel 7).
"""

from __future__ import annotations

import json
from datetime import date


from telco_radar.beleg_manifest import (
    MANIFEST_NAME,
    baue_manifest,
)
from telco_radar.beleg_regeln import dateiname
from telco_radar.report import geraete_belege
from telco_radar.report.geraete_belege import SATZ_FEHLEN, TEIL

TECHNIK = "belege-2026-11-06 nicht gelöscht: gh release delete: Exit 1: HTTP 502"
STAND = date(2026, 11, 13)
SATZ = (
    "Die Belegbilder sind auf dem Stand vom 13.11.2026; "
    "die Preise sind davon nicht betroffen."
)


class Umgebung:
    """Mimt die Jinja-Umgebung, die `installiere` mit `env.globals` füllt."""

    def __init__(self) -> None:
        self.globals: dict = {}


def manifest_vom_13(grund: str | None) -> dict:
    """Manifest vom 13.11. mit einem Bild; ``grund`` vermerkt den Ausfall vom 14.11."""
    bild = dateiname("g", "o2", STAND)
    manifest = baue_manifest({f"belege-{STAND.isoformat()}": [bild]}, STAND)
    if grund:
        manifest["ausfall"] = f"2026-11-14: {grund}"
    return manifest


def ausfaelle_fuer(ordner, manifest: dict | str) -> list:
    inhalt = manifest if isinstance(manifest, str) else json.dumps(manifest)
    (ordner / MANIFEST_NAME).write_text(inhalt, encoding="utf-8")
    return geraete_belege.installiere(Umgebung(), ordner, [{"date": "2026-11-14"}])


def test_ausfall_traegt_den_satz_und_behaelt_den_technischen_grund(tmp_path):
    (ausfall,) = ausfaelle_fuer(tmp_path, manifest_vom_13(TECHNIK))
    assert (ausfall.teil, ausfall.satz) == (TEIL, SATZ)
    assert TECHNIK in ausfall.grund


def test_vermerk_ohne_bilder_nennt_fehlende_bilder_statt_eines_stands(tmp_path):
    leer = {**baue_manifest({}, STAND), "ausfall": f"2026-11-14: {TECHNIK}"}
    (ausfall,) = ausfaelle_fuer(tmp_path, leer)
    assert ausfall.satz == SATZ_FEHLEN


def test_unlesbares_manifest_nennt_fehlende_bilder_ohne_technik(tmp_path):
    (ausfall,) = ausfaelle_fuer(tmp_path, "{kaputt")
    assert ausfall.satz == SATZ_FEHLEN
    assert "BelegManifestFehler" in ausfall.grund


def test_gegenprobe_ohne_vermerk_kein_ausfall(tmp_path):
    assert ausfaelle_fuer(tmp_path, manifest_vom_13(None)) == []
