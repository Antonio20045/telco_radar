"""Ein kaputter Zusatzsammler fällt allein aus, nicht der Lauf."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from telco_radar import pipeline

JETZT = datetime(2026, 7, 15, 12, tzinfo=UTC)

NUR_ZWEI_SAMMLER = {
    "lieferzeit_radar_aktiv": True,
    "aenderungsradar_aktiv": True,
    "tarif_radar_aktiv": False,
    "ct_radar_aktiv": False,
}


def test_scheitert_ein_sammler_sammelt_der_naechste_trotzdem(tmp_path, caplog):
    (tmp_path / "config").mkdir()
    warenkorb = tmp_path / "config/lieferzeit_warenkorb.yaml"
    warenkorb.write_text("produkte: [", "utf-8")

    with caplog.at_level(logging.ERROR, logger="telco_radar"):
        _, bilanzen = pipeline._zusatzsammler(
            tmp_path, NUR_ZWEI_SAMMLER, "", jetzt=JETZT
        )

    assert bilanzen["lieferzeit"] == {}, "der kaputte Sammler darf nichts melden"
    assert "seiten" in bilanzen["aenderung"], "der nächste Sammler lief nicht"
    assert "Lieferzeit-Radar uebersprungen" in caplog.text
