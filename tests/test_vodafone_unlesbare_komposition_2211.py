"""Eine Komposition, die der Adapter nicht lesen kann, ist nicht gelesen.

Prüferbefund PR 211: ``_alle_angebote`` verwirft unlesbare Kompositionen nur mit
``log.info``; die Variante trug dennoch ``ANGEBOT_VOLLSTAENDIG``, und die Vortagszeile
des weiter genannten Tarifs hieß „nicht mehr im Angebot“. Das Kennzeichen gilt nur,
wenn jede sichtbare Komposition einen Satz ergab.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from telco_radar import angebot_ende
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.collect.geraete import vodafone as vf
from telco_radar.collect.geraete.vodafone import lies_buendel, loese_tarifnamen
from telco_radar.tco_model import Buendel

_FIX = Path(__file__).parent / "fixtures" / "geraete"
GESTERN, HEUTE = "2026-11-21", "2026-11-22"


def _text(name: str) -> str:
    return (_FIX / name).read_text(encoding="utf-8")


def _vorschau() -> list[dict]:
    return [
        {
            **s,
            "anbieter": "Vodafone",
            "sku_id": f"a17-{s['sku']}",
            "zustand": "neu",
            "quelle_url": s["url"],
        }
        for s in lies_buendel(_text("vodafone_virtualitem_a17_20261121.json"))
    ]


def _hole(antwort: str):
    def hole(url, kopfzeilen=None, **_):
        if url.startswith("https://api.vodafone.de/"):
            return 200, antwort
        return 200, _text("vodafone_produktseite_a17_20261121.html")

    return hole


def _antwort(unlesbar: bool) -> str:
    d = json.loads(_text("vodafone_tarif_hardware_a17_20261121.json"))
    if unlesbar:
        s = next(x for x in d["data"][0]["tariffs"] if x["tariffName"] == "Mobil S")
        for atom in s["atomics"]:
            for k in atom["prices"]["composition"]:
                k.pop("offerCoreHash", None)
    return json.dumps(d)


@pytest.fixture(autouse=True)
def _ohne_wartezeit(monkeypatch):
    monkeypatch.setattr(vf, "_TARIF_RATE_LIMIT", 0.0)


def _zeile(tarif: str, sku: str, tag: str) -> Buendel:
    return Buendel(
        sku_id=sku,
        anbieter="Vodafone",
        tarif_name=tarif,
        tarif_id="vodafone:x",
        tarif_id_guete="hoch",
        tarif_monatlich=30.0,
        geraet_zuzahlung=1.0,
        geraet_monatsrate=5.0,
        laufzeit_monate=24,
        anschlusspreis=0.0,
        quelle_url="https://www.vodafone.de/x",
        abgerufen_am=tag,
        zustand="neu",
    )


def test_unlesbare_komposition_markiert_den_tarif_nicht_als_beendet(tmp_path, caplog):
    roh = _vorschau()
    loese_tarifnamen(_hole(_antwort(True)), {}, roh)
    assert "Mobil S" not in {r["tarif_name"] for r in roh}, "Voraussetzung"
    sku = roh[0]["sku_id"]
    assert not any(r.get(angebot_ende.ANGEBOT_VOLLSTAENDIG) for r in roh)
    assert any("nicht vollstaendig" in m for m in caplog.messages), "keine Warnung"

    gestern = _zeile("Mobil S", sku, GESTERN)
    tco = TcoDB(tmp_path / "geraete_tco.json")
    tco.upsert_buendel([gestern], GESTERN)
    tco.upsert_buendel([_zeile("Mobil XS", sku, HEUTE)], HEUTE)
    bilanz = SimpleNamespace(
        name="Vodafone", status="ok", vollstaendig=True, buendel=roh
    )
    angebot_ende.nach_lauf(tco.buendel(), [bilanz], HEUTE)
    assert angebot_ende.FELD not in tco.nach_id(gestern.id)


def test_gegenprobe_lesbare_antwort_bleibt_vollstaendig():
    roh = _vorschau()
    loese_tarifnamen(_hole(_antwort(False)), {}, roh)
    assert roh and all(r.get(angebot_ende.ANGEBOT_VOLLSTAENDIG) for r in roh)
