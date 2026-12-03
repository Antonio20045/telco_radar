"""Ein Angebot, das ein vollständig gelesenes Gerät nicht mehr nannte (22.11.2026).

Befund: Vodafone nimmt Mobil M und L aus dem Angebot (`bntPromoHiddenSubscriptions`
269/270). Der Lauf vom 22.11. las je Gerät XS, S und XL; die M/L-Zeilen vom 21.11.
blieben im Bestand und zählten über `ist_frisch` noch drei Tage: die Seite zeigte für
das Redmi 17 im Band M „Vodafone: 1.029,78 €“ - ein Angebot, das es nicht gibt.

Vertrag (Modul `angebot_ende`):
- Der Adapter kennzeichnet nur Rohsätze, die er aus der vollständigen Angebotsantwort
  eines Geräts gebaut hat (`ANGEBOT_VOLLSTAENDIG`); der Vorschau-Rückfall nie.
- Beim Sammeln bekommt jede ältere Zeile eines solchen Geräts, die heute nicht mehr
  genannt wurde, das Feld `nicht_mehr_im_angebot_am` (Lauftag).
- Beim Lesen (`geraete_sortiment.lies`) zählt sie nicht mehr und heißt „nicht mehr im
  Angebot“, nicht „veraltet“.
- Nicht gelesen ist nicht „nicht mehr im Angebot“: ein Gerät ohne Lesung, ein
  gestörter Lauf, ein anderer Anbieter oder eine Zeile vom Lauftag bleiben unberührt
  und altern wie bisher nach `ALT_AB_TAGEN`.

Feste Tage 21.11. und 22.11.2026, kein Netz, keine Uhr; die Vodafone-Fixtures sind
gespeicherte echte Abrufe vom 21.11.2026 (Samsung Galaxy A17 5G).
"""

from __future__ import annotations

import copy
import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from telco_radar import angebot_ende, geraete_pipeline
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.collect.geraete import vodafone as vodafone_modul
from telco_radar.collect.geraete.vodafone import lies_buendel, loese_tarifnamen
from telco_radar.gegenprobe_bilanz import angezeigte
from telco_radar.report import (
    geraete_notbremse,
    geraete_preisstand,
    geraete_sortiment,
    geraete_tco_karten,
)
from telco_radar.tco_model import Buendel

GESTERN = "2026-11-21"
HEUTE = "2026-11-22"
FELD = "nicht_mehr_im_angebot_am"
VODAFONE = "Vodafone"
SKU = "xiaomi-redmi-17-128gb-schwarz"
_FIX = Path(__file__).parent / "fixtures" / "geraete"
_SEITE = "https://www.vodafone.de/privat/handys/samsung-galaxy-a17-5g.html"


def _text(name: str) -> str:
    return (_FIX / name).read_text(encoding="utf-8")


def _vorschau() -> list[dict]:
    return [
        {
            **s,
            "anbieter": VODAFONE,
            "sku_id": f"a17-{s['sku']}",
            "zustand": "neu",
            "quelle_url": s["url"],
        }
        for s in lies_buendel(_text("vodafone_virtualitem_a17_20261121.json"))
    ]


def _hole(tarifantwort: str):
    def hole(url, kopfzeilen=None, **_):
        if url.startswith("https://api.vodafone.de/"):
            return 200, tarifantwort
        return 200, _text("vodafone_produktseite_a17_20261121.html")

    return hole


@pytest.fixture(autouse=True)
def _ohne_wartezeit(monkeypatch):
    monkeypatch.setattr(vodafone_modul, "_TARIF_RATE_LIMIT", 0.0)


def test_adapter_kennzeichnet_die_vollstaendige_angebotsantwort():
    roh = _vorschau()
    loese_tarifnamen(_hole(_text("vodafone_tarif_hardware_a17_20261121.json")), {}, roh)
    assert roh, "Fixture liefert keine Rohsätze"
    assert all(s.get(angebot_ende.ANGEBOT_VOLLSTAENDIG) is True for s in roh), (
        "Rohsatz aus der vollständigen Tarifantwort ohne Kennzeichen"
    )
    gelesen = angebot_ende.lesungen(roh)
    assert set(gelesen) == {(VODAFONE, "a17-57459")}
    namen = {i.split("--")[3] for i in gelesen[(VODAFONE, "a17-57459")]}
    assert {"mobil-xs", "mobil-s", "mobil-xl"} <= namen
    assert not {"mobil-m", "mobil-l"} & namen, "ausgeblendete Tarife zählen als genannt"


def test_gegenprobe_vorschau_rueckfall_ist_nicht_vollstaendig_gelesen():
    """Die Tarifschnittstelle nennt die Variante nicht (andere hardwareId): die
    Vorschau bleibt, sie hat vier feste Angebote und beweist keine Auslistung."""
    fremd = _text("vodafone_tarif_hardware_a17_20261121.json").replace(
        '"hardwareId": "57459"', '"hardwareId": "99999"'
    )
    roh = _vorschau()
    loese_tarifnamen(_hole(fremd), {}, roh)
    assert roh
    assert not any(s.get(angebot_ende.ANGEBOT_VOLLSTAENDIG) for s in roh)
    assert angebot_ende.lesungen(roh) == {}


def test_gegenprobe_schnittstelle_gescheitert_laesst_die_vorschau_ungekennzeichnet():
    roh = _vorschau()

    def hole(url, kopfzeilen=None, **_):
        if url.startswith("https://api.vodafone.de/"):
            return 503, "Last"
        return 200, _text("vodafone_produktseite_a17_20261121.html")

    loese_tarifnamen(hole, {}, roh)
    assert roh and angebot_ende.lesungen(roh) == {}


def test_ein_gemischtes_geraet_gilt_nicht_als_vollstaendig_gelesen():
    voll = {
        "anbieter": VODAFONE,
        "sku_id": SKU,
        "tarif_name": "Mobil XS",
        "laufzeit_monate": 24,
        angebot_ende.ANGEBOT_VOLLSTAENDIG: True,
    }
    vorschau = {**voll, "tarif_name": "Mobil S"}
    del vorschau[angebot_ende.ANGEBOT_VOLLSTAENDIG]
    assert angebot_ende.lesungen([voll, vorschau]) == {}
    assert set(angebot_ende.lesungen([voll])) == {(VODAFONE, SKU)}


def _zeile(
    tarif: str,
    laufzeit: int,
    abgerufen_am: str = GESTERN,
    sku: str = SKU,
    anbieter: str = VODAFONE,
    monatlich: float = 30.0,
) -> Buendel:
    return Buendel(
        sku_id=sku,
        anbieter=anbieter,
        tarif_name=tarif,
        tarif_id=f"vodafone:vodafone-{tarif.lower().replace(' ', '-')}",
        tarif_id_guete="hoch",
        tarif_monatlich=monatlich,
        geraet_zuzahlung=1.0,
        geraet_monatsrate=5.0,
        laufzeit_monate=laufzeit,
        anschlusspreis=0.0,
        quelle_url="https://www.vodafone.de/privat/handys/xiaomi-redmi-17.html",
        abgerufen_am=abgerufen_am,
        herleitung="",
        zustand="neu",
    )


def _roh(tarif: str, laufzeit: int, sku: str = SKU, voll: bool = True) -> dict:
    satz = {
        "anbieter": VODAFONE,
        "sku_id": sku,
        "tarif_name": tarif,
        "laufzeit_monate": laufzeit,
    }
    if voll:
        satz[angebot_ende.ANGEBOT_VOLLSTAENDIG] = True
    return satz


def _bestand(tmp_path, zeilen: list[Buendel]) -> TcoDB:
    pfad = tmp_path / "state" / "geraete_tco.json"
    tco = TcoDB(pfad)
    je_tag: dict[str, list[Buendel]] = {}
    for b in zeilen:
        je_tag.setdefault(b.abgerufen_am, []).append(b)
    for tag, liste in sorted(je_tag.items()):
        tco.upsert_buendel(liste, tag)
    assert tco.save(GESTERN)
    return TcoDB(pfad)


def _satz(tco: TcoDB, b: Buendel) -> dict:
    satz = tco.nach_id(b.id)
    assert satz is not None, f"Bündel {b.id} fehlt im Bestand"
    return satz


def _bilanz(roh: list[dict], status: str = "ok", einstieg: bool = True):
    return SimpleNamespace(
        name=VODAFONE,
        status=status,
        vollstaendig=status in ("ok", "leer") and einstieg,
        buendel=roh,
    )


def _redmi_vom_21(tmp_path):
    """Der Bestand vom 21.11.: XS/S/M/L/XL je 24 Monate (M, L: die Befund-Zeilen)."""
    zeilen = {t: _zeile(t, 24) for t in ("Mobil XS", "Mobil S", "Mobil M", "Mobil L")}
    zeilen["Mobil XL"] = _zeile("Mobil XL", 24)
    return zeilen, _bestand(tmp_path, list(zeilen.values()))


def test_befund_redmi17_m_und_l_tragen_nach_dem_lauf_das_feld(tmp_path):
    """Lauf vom 22.11.: das Gerät liefert XS, S und XL vollständig; M und L fehlen."""
    zeilen, tco = _redmi_vom_21(tmp_path)
    heute = [_zeile(t, 24, HEUTE) for t in ("Mobil XS", "Mobil S", "Mobil XL")]
    tco.upsert_buendel(heute, HEUTE)
    roh = [_roh(t, 24) for t in ("Mobil XS", "Mobil S", "Mobil XL")]

    je_anbieter = angebot_ende.nach_lauf(tco.buendel(), [_bilanz(roh)], HEUTE)

    assert je_anbieter == {VODAFONE: 2}
    for t in ("Mobil M", "Mobil L"):
        assert _satz(tco, zeilen[t]).get(FELD) == HEUTE, (
            f"nicht mehr genanntes Angebot {t} trägt kein {FELD}"
        )
    for t in ("Mobil XS", "Mobil S", "Mobil XL"):
        assert FELD not in _satz(tco, zeilen[t]), f"heute genanntes {t} markiert"


def test_gegenprobe_geraet_nicht_gelesen_laesst_alle_zeilen_aktuell(tmp_path):
    """Kein Rohsatz des Geräts (Lauf ohne Lesung dieses Geräts): nichts wird markiert;
    die Zeilen vom 21.11. zählen weiter, bis ``ALT_AB_TAGEN`` sie altern lässt."""
    zeilen, tco = _redmi_vom_21(tmp_path)
    roh = [_roh("Mobil XS", 24, sku="anderes-geraet")]
    assert angebot_ende.nach_lauf(tco.buendel(), [_bilanz(roh)], HEUTE) == {}
    assert all(FELD not in s for s in tco.buendel())
    assert geraete_tco_karten.ist_frisch(GESTERN, HEUTE)
    assert geraete_tco_karten.ist_frisch(GESTERN, "2026-11-24")
    assert not geraete_tco_karten.ist_frisch(GESTERN, "2026-11-25")


@pytest.mark.parametrize(
    "bilanz",
    [
        _bilanz([_roh("Mobil XS", 24)], status="fehler"),
        _bilanz([_roh("Mobil XS", 24)], status="uebersprungen"),
        _bilanz([_roh("Mobil XS", 24)], einstieg=False),
        _bilanz([]),
    ],
    ids=["fehler", "uebersprungen", "ohne_gelesenen_einstieg", "ohne_rohsaetze"],
)
def test_gegenprobe_gestoerter_lauf_markiert_nichts(tmp_path, bilanz):
    _, tco = _redmi_vom_21(tmp_path)
    assert angebot_ende.nach_lauf(tco.buendel(), [bilanz], HEUTE) == {}
    assert all(FELD not in s for s in tco.buendel())


def test_gegenprobe_vorschau_rohsaetze_markieren_nichts(tmp_path):
    _, tco = _redmi_vom_21(tmp_path)
    roh = [_roh("Mobil XS", 24, voll=False)]
    assert angebot_ende.nach_lauf(tco.buendel(), [_bilanz(roh)], HEUTE) == {}


def test_gegenprobe_andere_laufzeit_anderes_geraet_anderer_anbieter(tmp_path):
    """Gelesen wird (Anbieter, SKU); eine Laufzeit, die heute fehlt, fällt wie ein
    Tarif; ein anderes Gerät, ein anderer Anbieter und eine heutige Zeile nicht."""
    m12 = _zeile("Mobil M", 12)
    m36 = _zeile("Mobil M", 36)
    anderes = _zeile("Mobil M", 24, sku="xiaomi-redmi-17-256gb-schwarz")
    fremd = _zeile("Mobil M", 24, anbieter="congstar")
    heutig = _zeile("Mobil M", 24, HEUTE)
    tco = _bestand(tmp_path, [m12, m36, anderes, fremd, heutig])
    roh = [_roh("Mobil M", 12), _roh("Mobil M", 24)]

    angebot_ende.nach_lauf(tco.buendel(), [_bilanz(roh)], HEUTE)

    assert FELD not in _satz(tco, m12), "heute genannte Laufzeit markiert"
    assert _satz(tco, m36).get(FELD) == HEUTE, "fehlende Laufzeit 36 nicht markiert"
    assert FELD not in _satz(tco, anderes), "anderes Gerät markiert"
    assert FELD not in _satz(tco, fremd), "anderer Anbieter markiert"
    assert FELD not in _satz(tco, heutig), "Zeile vom Lauftag markiert"


def test_feld_bleibt_seit_dem_ersten_tag_und_ueberlebt_speichern(tmp_path):
    zeilen, tco = _redmi_vom_21(tmp_path)
    roh = [_roh("Mobil XS", 24)]
    angebot_ende.nach_lauf(tco.buendel(), [_bilanz(roh)], HEUTE)
    angebot_ende.nach_lauf(tco.buendel(), [_bilanz(roh)], "2026-11-23")
    assert _satz(tco, zeilen["Mobil M"])[FELD] == HEUTE, "„seit“ wurde überschrieben"

    assert tco.save("2026-11-23")
    neu = TcoDB(tco.path)
    assert _satz(neu, zeilen["Mobil M"])[FELD] == HEUTE
    assert any(
        s.get(FELD) == HEUTE for s in json.loads(tco.path.read_text())["buendel"]
    )


def test_rueckkehr_zaehlt_wieder(tmp_path):
    """M wird später wieder genannt (neu gelesen): Feld älter als der Abruf, zählt."""
    zeilen, tco = _redmi_vom_21(tmp_path)
    angebot_ende.nach_lauf(tco.buendel(), [_bilanz([_roh("Mobil XS", 24)])], HEUTE)
    tco.upsert_buendel([_zeile("Mobil M", 24, "2026-11-23")], "2026-11-23")
    satz = _satz(tco, zeilen["Mobil M"])
    assert satz[FELD] == HEUTE and satz["abgerufen_am"] == "2026-11-23"
    assert not angebot_ende.ist_nicht_mehr_im_angebot(satz)


@pytest.mark.parametrize(
    "wert", ["unbekannt", "", None, 20261122, ["2026-11-22"]], ids=str
)
def test_unlesbares_feld_gilt_wie_kein_feld(wert):
    assert not angebot_ende.ist_nicht_mehr_im_angebot(
        {FELD: wert, "abgerufen_am": GESTERN}
    )


def _stand(b: Buendel, **zusatz) -> dict:
    return {**dataclasses.asdict(b), "id": b.id, "pruefung": "gueltig", **zusatz}


def _lies(saetze: list[dict], tmp_path, heute: str = HEUTE) -> dict[str, dict]:
    gelesen = geraete_sortiment.lies(saetze, tmp_path / "data" / "state", heute)
    return {s["id"]: s for s in gelesen}


def test_befund_seite_zeigt_kein_angebot_das_es_nicht_gibt(tmp_path):
    """Die Zeile vom 21.11. ist am 22.11. nach ``ist_frisch`` noch aktuell (der Fehler
    des Befunds); mit dem Feld zählt sie nicht und nennt den benannten Zustand."""
    m = _zeile("Mobil M", 24)
    assert geraete_tco_karten.ist_frisch(m.abgerufen_am, HEUTE), "Voraussetzung"
    alt = _stand(m)
    markiert = _stand(m, **{FELD: HEUTE})
    ohne = _stand(_zeile("Mobil S", 24))

    gelesen = _lies([markiert, ohne], tmp_path)
    flags = geraete_notbremse.felder_aus_satz(gelesen[markiert["id"]], HEUTE)
    assert not flags["zaehlt"], (
        f"nicht mehr genanntes Angebot zählt weiter ({FELD}={HEUTE}, "
        f"abgerufen_am={GESTERN})"
    )
    assert flags["nicht_mehr_im_angebot"] and not flags["nicht_lieferbar"]
    assert not flags["nicht_im_sortiment"]
    assert "nicht mehr im Angebot" in flags["notbremse"]["kurz"]
    assert geraete_notbremse.felder_aus_satz(gelesen[ohne["id"]], HEUTE)["zaehlt"], (
        "Gegenprobe: eine Zeile ohne Feld zählt wie bisher"
    )
    assert geraete_notbremse.felder_aus_satz(_lies([alt], tmp_path)[alt["id"]], HEUTE)[
        "zaehlt"
    ], "Gegenprobe: ohne Feld bleibt die Zeile vom Vortag aktuell"


def test_karte_nennt_den_zustand_statt_einer_zahl(tmp_path):
    karte = {
        "sku_id": SKU,
        "anbieter": VODAFONE,
        "abgerufen_am": GESTERN,
        "frisch": True,
        "gesamt": 1029.78,
        **geraete_notbremse.felder_aus_satz(
            _lies([_stand(_zeile("Mobil M", 24), **{FELD: HEUTE})], tmp_path)[
                _zeile("Mobil M", 24).id
            ],
            HEUTE,
        ),
    }
    sichtbar = geraete_preisstand.anzeige(karte)
    assert sichtbar["gesamt"] is None, "die Karte zeigt noch eine Zahl"
    assert sichtbar["luecke_kurz"] == "nicht mehr im Angebot"
    assert "21.11.2026" in sichtbar["leer_grund"]
    assert not sichtbar["belastbar"]
    assert geraete_preisstand.preis_sichtbar(karte) is False


def test_export_und_karte_teilen_eine_definition(tmp_path):
    """`buendel_luecke` (Export) nennt denselben Zustand wie `anzeige` (Karte)."""
    b = _zeile("Mobil M", 24)
    gelesen = _lies([_stand(b, **{FELD: HEUTE})], tmp_path)[b.id]
    zeile = Buendel(**{**dataclasses.asdict(b), "pruefung": gelesen["pruefung"]})
    assert geraete_preisstand.buendel_luecke(zeile, HEUTE) == (
        "Nicht mehr im Angebot – zuletzt am 21.11.2026 genannt."
    )
    ohne = Buendel(**{**dataclasses.asdict(b), "pruefung": "gueltig"})
    assert geraete_preisstand.buendel_luecke(ohne, HEUTE) == ""


def test_gegenprobe_zaehlt_die_nicht_mehr_genannte_zeile_nicht_als_angezeigt():
    m = _zeile("Mobil M", 24)
    s = _zeile("Mobil S", 24)
    stand = [_stand(m, **{FELD: HEUTE}), _stand(s)]
    assert [b["id"] for b in angezeigte(stand, HEUTE)] == [s.id]


_QUELLEN = {
    "anbieter": [
        {
            "name": VODAFONE,
            "typ": "netzbetreiber",
            "methode": "vodafone_api",
            "rang": 1,
            "basis_url": "https://www.vodafone.de",
            "rate_limit_sekunden": 0,
            "einstiege": [
                {
                    "url": "https://www.vodafone.de/liste",
                    "label": "x",
                    "kind": "buendel",
                }
            ],
        }
    ]
}
_KATALOG = {
    "geraete": [
        {
            "hersteller": "Xiaomi",
            "modell": "Redmi 17",
            "generation": 17,
            "speicher": [128],
            "segment": "mid",
        }
    ]
}
_STUFEN = ("XS", "S", "M", "L", "XL")


def _root(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir(exist_ok=True)
    for name, daten in (
        ("geraete_katalog.yaml", _KATALOG),
        ("farben.yaml", {"farben": {"schwarz": ["Schwarz"]}}),
        ("geraete_quellen.yaml", _QUELLEN),
    ):
        (tmp_path / "config" / name).write_text(
            yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
    zustand = tmp_path / "data" / "state"
    zustand.mkdir(parents=True, exist_ok=True)
    tarife = [
        {
            "tarif_id": f"vodafone:vodafone-mobil-{s.lower()}",
            "anbieter": VODAFONE,
            "name": f"Vodafone Mobil {s}",
            "grundgebuehr": 20.0 + 10 * i,
            "art": "mobilfunk",
            "dokument_url": "https://www.vodafone.de/tarife",
            "abgerufen_am": GESTERN,
            "preisphasen": [],
        }
        for i, s in enumerate(_STUFEN)
    ]
    (zustand / "tarife.jsonl").write_text(
        "\n".join(json.dumps(t) for t in tarife) + "\n", encoding="utf-8"
    )
    return tmp_path


def _rohsatz(stufe: str, voll: bool) -> dict:
    satz = {
        "anbieter": VODAFONE,
        "sku_id": SKU,
        "titel": "Xiaomi Redmi 17",
        "tarif_name": f"Mobil {stufe}",
        "tarif_monatlich": 20.0 + 10 * _STUFEN.index(stufe),
        "geraet_zuzahlung": 1.0,
        "geraet_monatsrate": 5.0,
        "anschlusspreis": 0.0,
        "laufzeit_monate": 24,
        "zustand": "neu",
        "url": "https://www.vodafone.de/privat/handys/xiaomi-redmi-17.html",
        "quelle": "vodafone_buendel",
    }
    if voll:
        satz[angebot_ende.ANGEBOT_VOLLSTAENDIG] = True
    return satz


def _lauf(root: Path, tag: str, stufen: tuple[str, ...], voll: bool, monkeypatch):
    from telco_radar.collect.geraete import Anbieterbilanz

    def sammle(quellen, katalog, farben, hole, heute, jetzt, frist, uhr):
        bilanz = Anbieterbilanz(
            name=VODAFONE,
            status="ok",
            gelesene_einstiege={"https://www.vodafone.de/liste"},
            buendel=[_rohsatz(s, voll) for s in stufen],
        )
        return {
            "anbieter": [bilanz],
            "listungen": [],
            "abgefragt": 1,
            "unbekannte_titel": [],
        }

    monkeypatch.setattr(geraete_pipeline, "sammle", sammle)
    return geraete_pipeline.run_geraete_stage(
        root,
        {},
        tag,
        jetzt=__import__("datetime").datetime(
            *map(int, tag.split("-")), 2, 17, tzinfo=__import__("datetime").UTC
        ),
        hole=lambda *a, **k: (404, ""),
    )


def _stand_datei(root: Path) -> dict[str, dict]:
    roh = json.loads((root / "data/state/geraete_tco.json").read_text("utf-8"))
    return {s["tarif_name"]: s for s in roh["buendel"]}


def test_lauf_ende_zu_ende_markiert_m_und_l(tmp_path, monkeypatch):
    root = _root(tmp_path)
    erster = _lauf(root, GESTERN, _STUFEN, True, monkeypatch)
    assert erster["buendel"] == 5, erster
    assert erster["nicht_mehr_im_angebot"] == {}

    zweiter = _lauf(root, HEUTE, ("XS", "S", "XL"), True, monkeypatch)

    assert zweiter["nicht_mehr_im_angebot"] == {VODAFONE: 2}
    stand = _stand_datei(root)
    for name in ("Mobil M", "Mobil L"):
        assert stand[name].get(FELD) == HEUTE, f"{name} nach dem Lauf ohne {FELD}"
        assert stand[name]["abgerufen_am"] == GESTERN
    for name in ("Mobil XS", "Mobil S", "Mobil XL"):
        assert FELD not in stand[name] and stand[name]["abgerufen_am"] == HEUTE

    gelesen = _lies(
        list(json.loads((root / "data/state/geraete_tco.json").read_text())["buendel"]),
        root,
    )
    zaehlt = {
        s["tarif_name"]: geraete_notbremse.felder_aus_satz(s, HEUTE)["zaehlt"]
        for s in gelesen.values()
    }
    assert not zaehlt["Mobil M"] and not zaehlt["Mobil L"], zaehlt
    assert zaehlt["Mobil XL"], (
        zaehlt,
        {s["tarif_name"]: (s["pruefung"], s["abgerufen_am"]) for s in gelesen.values()},
    )


def test_lauf_gegenprobe_geraet_nur_als_vorschau_gelesen_markiert_nichts(
    tmp_path, monkeypatch
):
    """Dieselben drei Tarife, aber der Adapter nennt sie nicht vollständig gelesen
    (Vorschau-Rückfall): M und L bleiben aktuell und altern nur nach Tagen."""
    root = _root(tmp_path)
    _lauf(root, GESTERN, _STUFEN, True, monkeypatch)
    zweiter = _lauf(root, HEUTE, ("XS", "S", "XL"), False, monkeypatch)
    assert zweiter["nicht_mehr_im_angebot"] == {}
    stand = _stand_datei(root)
    assert all(FELD not in s for s in stand.values())
    assert geraete_tco_karten.ist_frisch(stand["Mobil M"]["abgerufen_am"], HEUTE)


def test_lauf_ohne_den_befund_bleibt_der_bestand_unveraendert(tmp_path, monkeypatch):
    """Gegenprobe: liefert der zweite Lauf alle fünf Stufen, ändert sich nichts."""
    root = _root(tmp_path)
    _lauf(root, GESTERN, _STUFEN, True, monkeypatch)
    zweiter = _lauf(root, HEUTE, _STUFEN, True, monkeypatch)
    assert zweiter["nicht_mehr_im_angebot"] == {}
    assert all(FELD not in s for s in _stand_datei(root).values())
    assert copy.deepcopy(_stand_datei(root))
