"""Fix und Flex sind zwei Bündel: jede Stelle bildet die ID aus dem Satz gleich.

Befund aus dem Merge von #228: `angebot_ende.lesungen` und `report/geraete_preisbeleg`
bildeten die Bündel-ID ohne `nachraten_monate`. Ein Flex-Satz („36 + 12 Monate Flex“)
bekam dann die ID der Fix-Zeile (`…--36m` statt `…--36m-flex12`):

* Nennt der Anbieter heute nur noch Flex, galt Fix als gelesen (bleibt „im Angebot“)
  und die Flex-Zeile als nicht mehr genannt (wird „nicht mehr im Angebot“).
* Der Beleg einer Flex-Zeile wurde unter der ID der Fix-Zeile geführt und konnte sie
  überschreiben.

Die eine Stelle ist `tco_model.buendel_id_aus_satz`.
"""

from __future__ import annotations

import json
from pathlib import Path

from telco_radar import angebot_ende
from telco_radar.report import geraete_preisbeleg as pb
from telco_radar.tco_model import Buendel, buendel_id, buendel_id_aus_satz

SKU = "samsung-galaxy-s26-256gb-schwarz"
TARIF = "All-Net-Flat S"
GESTERN, HEUTE = "2026-11-22", "2026-11-23"
FLEX = {"nachraten_monate": 12, "nachrate": 18.0}
ID_FIX = buendel_id(SKU, "1&1", TARIF, 36)
ID_FLEX = buendel_id(SKU, "1&1", TARIF, 36, 12)


def _satz(**anders) -> dict:
    return {
        "anbieter": "1&1",
        "sku_id": SKU,
        "tarif_name": TARIF,
        "laufzeit_monate": 36,
        "abgerufen_am": GESTERN,
        **anders,
    }


def test_fix_und_flex_haben_zwei_ids():
    assert ID_FIX.endswith("--36m")
    assert ID_FLEX.endswith("--36m-flex12")


def test_die_id_aus_dem_satz_traegt_die_nachraten():
    assert buendel_id_aus_satz(_satz()) == ID_FIX
    assert buendel_id_aus_satz(_satz(**FLEX)) == ID_FLEX


def test_die_id_aus_dem_satz_ist_die_des_buendels():
    satz = _satz(**FLEX, tarif_monatlich=None, buendel_monatlich=28.99)
    b = Buendel(
        sku_id=SKU,
        anbieter="1&1",
        tarif_name=TARIF,
        laufzeit_monate=36,
        buendel_monatlich=28.99,
        **FLEX,
    )
    assert buendel_id_aus_satz(satz) == b.id == ID_FLEX


def test_die_kundengruppe_bleibt_im_schluessel():
    satz = _satz(tarif_name="Young L", anbieter="o2", kundengruppe="young")
    assert buendel_id_aus_satz(satz) == buendel_id(
        SKU, "o2", "Young L", 36, kundengruppe="young"
    )


def test_angebot_ende_nur_flex_gelesen_markiert_die_fix_zeile_nicht_die_flex_zeile():
    """Heute nennt das Gerät nur noch Flex: Fix ist weg, Flex bleibt."""
    roh = [
        _satz(**FLEX, abgerufen_am=HEUTE, **{angebot_ende.ANGEBOT_VOLLSTAENDIG: True})
    ]
    gelesen = angebot_ende.lesungen(roh)
    assert gelesen == {("1&1", SKU): {ID_FLEX}}
    bestand = [
        {**_satz(), "id": ID_FIX},
        {**_satz(**FLEX), "id": ID_FLEX},
    ]

    markiert = angebot_ende.markiere(bestand, gelesen, HEUTE)

    assert markiert == 1
    assert bestand[0][angebot_ende.FELD] == HEUTE
    assert angebot_ende.FELD not in bestand[1]


def test_angebot_ende_nur_fix_gelesen_markiert_die_flex_zeile_nicht_die_fix_zeile():
    roh = [_satz(abgerufen_am=HEUTE, **{angebot_ende.ANGEBOT_VOLLSTAENDIG: True})]
    bestand = [
        {**_satz(), "id": ID_FIX},
        {**_satz(**FLEX), "id": ID_FLEX},
    ]

    angebot_ende.markiere(bestand, angebot_ende.lesungen(roh), HEUTE)

    assert angebot_ende.FELD not in bestand[0]
    assert bestand[1][angebot_ende.FELD] == HEUTE


def _bestand(tmp_path: Path, saetze: list[dict]) -> pb.Preisbelege:
    (tmp_path / "geraete_tco.json").write_text(
        json.dumps({"buendel": saetze}), encoding="utf-8"
    )
    return pb.Preisbelege(tmp_path, None, lambda _k: None)


def test_preisbeleg_ordnet_flex_und_fix_ihrer_eigenen_zeile_zu(tmp_path):
    fix = {**_satz(), "id": ID_FIX, "quelle_url": "https://example.de/fix"}
    flex = {**_satz(**FLEX), "id": ID_FLEX, "quelle_url": "https://example.de/flex"}
    for reihenfolge in ((fix, flex), (flex, fix)):
        belege = _bestand(tmp_path, list(reihenfolge))
        assert belege.satz(ID_FIX)["quelle_url"] == "https://example.de/fix"
        assert belege.satz(ID_FLEX)["quelle_url"] == "https://example.de/flex"


def test_preisbeleg_findet_flex_auch_unter_dem_gebildeten_schluessel(tmp_path):
    """Ältere Bestände tragen noch eine andere gespeicherte ID: der gebildete
    Schlüssel führt trotzdem zur Flex-Zeile, nie zur Fix-Zeile."""
    alt = {**_satz(**FLEX), "id": "alte-id", "quelle_url": "https://example.de/flex"}
    fix = {**_satz(), "id": ID_FIX, "quelle_url": "https://example.de/fix"}
    belege = _bestand(tmp_path, [alt, fix])

    assert belege.satz(ID_FLEX)["quelle_url"] == "https://example.de/flex"
    assert belege.satz(ID_FIX)["quelle_url"] == "https://example.de/fix"
