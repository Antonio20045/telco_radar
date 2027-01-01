"""Archiv der Belege (23.11.2026): nichts wird gelöscht, das Lesen wächst nicht mit.

Antonio: jeder Beleg bleibt dauerhaft abrufbar. Der alte Stand löschte Tages-Releases
nach 7 Tagen und las jedes Release bei jedem Lauf. Feste Daten, nie das heutige Datum.
"""

from __future__ import annotations

from datetime import date

import pytest

from telco_radar import beleg_archiv as archiv
from telco_radar.beleg_regeln import KENNUNG_BOGEN


def test_lade_bedarf_liefert_nur_die_gesuchten_belege(tmp_path):
    ordner = tmp_path / "geraete_lauf" / "belege"
    eintraege = [
        {
            "datum": "2026-11-01",
            "geraet_id": "g",
            "anbieter_id": "o2",
            "kennung": "a" * 16,
            "url": "u1",
            "gross": False,
        },
        {
            "datum": "2026-11-01",
            "geraet_id": "g",
            "anbieter_id": "o2",
            "kennung": "b" * 16,
            "url": "u2",
            "gross": False,
        },
    ]
    assert archiv.schreibe_tag(ordner, "2026-11-01", eintraege)
    gesucht = ("2026-11-01", "g", "o2", "a" * KENNUNG_BOGEN)
    gefunden, fehler = archiv.lade_bedarf(ordner, [], {gesucht})
    assert fehler == [] and list(gefunden) == [gesucht]
    assert gefunden[gesucht]["url"] == "u1"
    assert not archiv.schreibe_tag(ordner, "2026-11-01", eintraege[:1])


def test_eine_kaputte_tagesdatei_ist_ein_benannter_fehler_nie_ein_leerer_tag(tmp_path):
    ordner = tmp_path / "geraete_lauf" / "belege"
    ordner.mkdir(parents=True)
    (ordner / "2026-11-01.json").write_text("{kaputt", encoding="utf-8")
    with pytest.raises(archiv.ArchivFehler):
        archiv.lies_tag(ordner, "2026-11-01")
    gefunden, fehler = archiv.lade_bedarf(
        ordner, [], {("2026-11-01", "g", "o2", "a" * KENNUNG_BOGEN)}
    )
    assert gefunden == {} and "2026-11-01.json" in fehler[0]


def test_ein_tag_ohne_bilder_schreibt_keine_datei(tmp_path):
    assert not archiv.schreibe_tag(tmp_path / "a", "2026-11-01", [])
    assert not (tmp_path / "a").exists()


def test_regeln_nennen_keine_loeschfrist_mehr():
    import telco_radar.beleg_regeln as regeln

    assert not hasattr(regeln, "AUFBEWAHRUNG_TAGE")
    assert not hasattr(regeln, "AUFBEWAHRUNG_GROSS_TAGE")
    assert regeln.ausserhalb_fenster(date(2026, 11, 1), date(2026, 11, 9), False)
    assert not regeln.ausserhalb_fenster(date(2026, 11, 2), date(2026, 11, 9), False)


def test_der_archivordner_stoert_die_leser_von_geraete_lauf_nicht(tmp_path):
    from telco_radar import geraete_lauf

    state = tmp_path / "state"
    (state / geraete_lauf.ORDNER).mkdir(parents=True)
    (state / geraete_lauf.ORDNER / "2026-11-20.json").write_text("{}", encoding="utf-8")
    assert archiv.ARCHIV_NAME.startswith(geraete_lauf.ORDNER + "/")
    archiv.schreibe_tag(
        state / archiv.ARCHIV_NAME,
        "2026-12-01",
        [{"datum": "2026-12-01", "geraet_id": "g", "anbieter_id": "o2"}],
    )
    assert (state / archiv.ARCHIV_NAME / "2026-12-01.json").is_file()
    assert geraete_lauf.juengster_tag(state) == "2026-11-20"
