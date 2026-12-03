"""Vodafone: nur Kombinationen, die die Produktseite verkauft, und die Young-Tarife.

Befund 23.11.2026 (Beleg ``docs/belege/vodafone-36-raten-2311/``, Samsung Galaxy S26
256 GB Black, ``hardwareId`` 57765):

* Die Tarifschnittstelle nennt Mobil XS und S mit 12, 24 und 36 Monaten, die
  Produktseite sagt: „Du kannst Dein Smartphone nicht in 36 Raten zahlen, wenn Du den
  Tarif GigaMobil XS oder S wählst.“ Solche Kombinationen sind kein Bündel
  (Antonio: „gehört nicht in diesen Graphen“). Die Regel wird aus dem Meldungstext
  der Seite gelesen; fehlt er, gilt die zuletzt belegte Regel und der Lauf nennt es.
* Mit ``salesChannel=Online.Young`` liefert dieselbe Schnittstelle die Tarife
  „GigaMobil Young XS“ bis „XL“ (138 bis 142). Die Seite macht 138, 139 und 142
  wählbar (``bntPromoHiddenSubscriptions.young``: 140, 141). Sie werden eigene
  Bündel mit ``kundengruppe: "young"``.

Fixtures: echte Abrufe vom 23.11.2026 (Tarifantworten vollständig; Produktseite und
Tarifübersicht auf Meldungen und Skriptblöcke gekürzt). Kein Netz, keine Uhr.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from bestand_pfad import ZUSTAND

from telco_radar import angebot_ende
from telco_radar.analyze.geraete_pruefstatus import buendel_zaehlt, satz_zaehlt
from telco_radar.analyze.tco_buendel import aus_rohsaetzen
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.collect.geraete import vodafone as vodafone_modul
from telco_radar.collect.geraete import vodafone_raten as raten
from telco_radar.collect.geraete.vodafone import loese_tarifnamen
from telco_radar.collect.geraete.vodafone_sicht import (
    UEBERSICHT,
    junge_tarife,
    regel_nicht_belegt,
)
from telco_radar.collect.geraete.vodafone_young import KUNDENGRUPPE_YOUNG
from telco_radar.report import geraete_laufzeit, geraete_notbremse
from telco_radar.tarif_bezug import Tarifbestand
from telco_radar.tco_model import Buendel, buendel_id
from telco_radar.vodafone_angebot import REGEL_UNBELEGT, UNGEPRUEFT, marke

_FIX = Path(__file__).parent / "fixtures" / "geraete"
_SEITE = "https://www.vodafone.de/privat/handys/samsung-galaxy-s26.html"
_HWID = "57765"
_SKU = "samsung-galaxy-s26-256gb-schwarz"
GESTERN = "2026-11-22"
HEUTE = "2026-11-23"
_STANDARD = {"Mobil XS", "Mobil S", "Mobil M", "Mobil L", "Mobil XL"}
_YOUNG = {
    "GigaMobil Young XS",
    "GigaMobil Young S",
    "GigaMobil Young M",
    "GigaMobil Young L",
    "GigaMobil Young XL",
}


def _text(name: str) -> str:
    return (_FIX / name).read_text(encoding="utf-8")


def _seite() -> str:
    return _text("vodafone_produktseite_s26_20261123.html")


def _uebersicht() -> str:
    return _text("vodafone_tarifuebersicht_20261123.html")


def _ohne_hinweise(seite: str) -> str:
    """Dieselbe Seite ohne die Meldungstexte zu 36 Raten (so sähe das Ende der
    Regel aus)."""
    return seite.replace("nicht in 36 Raten zahlen", "in 36 Raten zahlen")


def _vorschau() -> list[dict]:
    return [
        {
            "quelle": "vodafone_buendel",
            "sku": _HWID,
            "titel": "Samsung Galaxy S26 256 GB Black",
            "url": _SEITE,
            "tarif_name": "",
            "tarif_slug": "vorschau",
            "anbieter": "Vodafone",
            "sku_id": _SKU,
            "zustand": "neu",
            "quelle_url": _SEITE,
        }
    ]


def _hole(
    seite: str | None = None,
    uebersicht: str | None = None,
    young: str | None = None,
    consumer: str | None = None,
):
    """Seiten und Schnittstelle aus den Fixtures; ``None`` heisst Abruf scheitert."""
    seite = _seite() if seite is None else seite
    uebersicht = _uebersicht() if uebersicht is None else uebersicht
    young = (
        _text("vodafone_tarif_hardware_s26_young_20261123.json")
        if young is None
        else young
    )
    consumer = (
        _text("vodafone_tarif_hardware_s26_20261123.json")
        if consumer is None
        else consumer
    )
    aufrufe: list[str] = []

    def hole(url, kopfzeilen=None, **_):
        aufrufe.append(url)
        if url.startswith("https://api.vodafone.de/"):
            if "salesChannel=Online.Young" in url:
                return (200, young) if young else (503, "Last")
            return 200, consumer
        if url == UEBERSICHT:
            return 200, uebersicht
        return 200, seite

    return hole, aufrufe


@pytest.fixture(autouse=True)
def _ohne_wartezeit(monkeypatch):
    monkeypatch.setattr(vodafone_modul, "_TARIF_RATE_LIMIT", 0.0)


def _lauf(**kw) -> tuple[list[dict], list[str]]:
    roh = _vorschau()
    hole, aufrufe = _hole(**kw)
    loese_tarifnamen(hole, {}, roh)
    return roh, aufrufe


def _paare(roh: list[dict], gruppe: str | None = None) -> set[tuple[str, int]]:
    return {
        (s["tarif_name"], s["laufzeit_monate"])
        for s in roh
        if s.get("kundengruppe") == gruppe and s["tarif_name"]
    }


def test_die_schnittstelle_nennt_xs_und_s_mit_36_monaten():
    """Vorbedingung des Befunds: ohne die Regel wären es Bündel. Die Schnittstelle
    selbst trägt kein Merkmal dagegen."""
    antwort = vodafone_modul._buendel_aus_tarifantwort(
        _text("vodafone_tarif_hardware_s26_20261123.json")
    )
    paare = {
        (name, k["financingDuration"])
        for name, k in antwort[_HWID]
        if not name.startswith("FamilyCard")
    }
    assert ("Mobil XS", 36) in paare and ("Mobil S", 36) in paare


def test_der_meldungstext_der_seite_nennt_xs_und_s_ohne_36_raten():
    wortlaut = (
        "Du kannst Dein Smartphone nicht in 36 Raten zahlen, wenn Du den Tarif "
        "GigaMobil XS oder S w&auml;hlst."
    )
    assert wortlaut in _seite()
    assert raten.hinweise(_seite()) == {
        "consumer": frozenset({"XS", "S"}),
        "young": frozenset({"XS", "S"}),
    }
    assert raten.hinweise(_uebersicht()) == {"consumer": frozenset({"XS", "S"})}


def test_gegenprobe_ohne_den_text_liest_niemand_eine_regel():
    assert raten.hinweise(_ohne_hinweise(_seite())) == {}
    assert raten.hinweise("") == {}
    assert raten.hinweise(None) == {}


def test_xs_und_s_gibt_es_nicht_mit_36_raten():
    roh, _ = _lauf()
    standard = _paare(roh)
    for tarif in ("Mobil XS", "Mobil S"):
        assert {(tarif, 12), (tarif, 24)} <= standard
        assert (tarif, 36) not in standard, f"{tarif} mit 36 Raten ist kein Angebot"
    assert {(t, d) for t in ("Mobil XL",) for d in (12, 24, 36)} <= standard
    assert not {"Mobil M", "Mobil L"} & {t for t, _ in standard}


def test_gegenprobe_m_l_xl_behalten_ihre_36_raten_wenn_die_seite_sie_nicht_ausblendet():
    seite = _seite().replace("consumer: ['269',", "consumer: [")
    seite = seite.replace("'270',\n],soho", "],soho")
    roh, _ = _lauf(seite=seite, uebersicht=_uebersicht().replace("'269',", ""))
    standard = _paare(roh)
    assert ("Mobil M", 36) in standard
    assert ("Mobil XS", 36) not in standard


def test_die_regel_wird_aus_dem_text_gelesen_nicht_festgeschrieben():
    """Nennt die Seite nur XS, kommt S mit 36 Raten zurück: die Seite entscheidet."""

    def nur_xs(text: str) -> str:
        return text.replace("XS und S", "XS").replace("XS oder S", "XS")

    roh, _ = _lauf(seite=nur_xs(_seite()), uebersicht=nur_xs(_uebersicht()))
    standard = _paare(roh)
    assert ("Mobil S", 36) in standard
    assert ("Mobil XS", 36) not in standard
    assert not regel_nicht_belegt(roh)


def test_ende_der_regel_faellt_auf_und_wird_nicht_still_geschluckt(caplog):
    """Steht der Text auf keiner Seite, gilt die zuletzt belegte Regel - und Zeilen,
    Protokoll und Laufergebnis sagen, dass sie nicht belegt ist."""
    with caplog.at_level(logging.WARNING, logger=vodafone_modul.log.name):
        roh, _ = _lauf(
            seite=_ohne_hinweise(_seite()), uebersicht=_ohne_hinweise(_uebersicht())
        )
    assert ("Mobil XS", 36) not in _paare(roh)
    assert all(s[REGEL_UNBELEGT] for s in roh)
    assert regel_nicht_belegt(roh) == ["Vodafone"]
    assert "Meldungstext zu 36 Raten nicht auf der Seite" in caplog.text


def test_gegenprobe_mit_text_steht_kein_vermerk_an_den_zeilen():
    roh, _ = _lauf()
    assert not any(REGEL_UNBELEGT in s for s in roh)
    assert regel_nicht_belegt(roh) == []


def test_unlesbare_seiten_heben_die_zuletzt_belegte_sperre_nicht_auf():
    """Ein Ausfall des Seitenlesens macht XS/S mit 36 Raten nicht wieder gültig; die
    Zeilen und das Laufergebnis nennen, dass nichts belegt ist."""
    roh, _ = _lauf(seite="<html></html>", uebersicht="<html></html>")
    standard = _paare(roh)
    assert ("Mobil XS", 36) not in standard and ("Mobil S", 36) not in standard
    assert ("Mobil XS", 24) in standard and ("Mobil XL", 36) in standard
    assert not {"Mobil M", "Mobil L"} & {t for t, _ in standard}
    assert not any(s.get("kundengruppe") for s in roh)
    assert all(s[UNGEPRUEFT] and s[REGEL_UNBELEGT] for s in roh)
    assert regel_nicht_belegt(roh) == ["Vodafone"]
    assert angebot_ende.lesungen(roh) == {}


def test_alte_zeilen_xs_36_zaehlen_nicht_als_aktuell(tmp_path):
    """Die Zeilen vom 22.11. (XS/S mit 36 Raten) sind am 23.11. „nicht mehr im
    Angebot“: das Gerät ist vollständig gelesen und nennt sie nicht (wie M/L)."""
    roh, _ = _lauf()
    zeilen = {
        (t, d): _zeile(t, d)
        for t in ("Mobil XS", "Mobil S", "Mobil XL")
        for d in (12, 24, 36)
    }
    pfad = tmp_path / "state" / "geraete_tco.json"
    tco = TcoDB(pfad)
    tco.upsert_buendel(list(zeilen.values()), GESTERN)
    assert tco.save(GESTERN)
    tco = TcoDB(pfad)
    bilanz = _bilanz(roh)

    markiert = angebot_ende.nach_lauf(tco.buendel(), [bilanz], HEUTE)

    assert markiert == {"Vodafone": 2}
    for schluessel, b in zeilen.items():
        satz = tco.nach_id(b.id)
        if schluessel in {("Mobil XS", 36), ("Mobil S", 36)}:
            assert satz[angebot_ende.FELD] == HEUTE, f"{schluessel} gilt noch"
            assert angebot_ende.ist_nicht_mehr_im_angebot(
                {**satz, "abgerufen_am": GESTERN}
            )
        else:
            assert angebot_ende.FELD not in satz, f"{schluessel} markiert"


def _zeile(tarif: str, laufzeit: int, kundengruppe: str | None = None) -> Buendel:
    return Buendel(
        sku_id=_SKU,
        anbieter="Vodafone",
        tarif_name=tarif,
        tarif_id=f"vodafone:{tarif.lower().replace(' ', '-')}",
        tarif_id_guete="hoch",
        tarif_monatlich=19.95,
        geraet_zuzahlung=1.0,
        geraet_monatsrate=19.5,
        laufzeit_monate=laufzeit,
        anschlusspreis=0.0,
        quelle_url=_SEITE,
        abgerufen_am=GESTERN,
        zustand="neu",
        kundengruppe=kundengruppe,
    )


def _bilanz(roh: list[dict]):
    from types import SimpleNamespace

    return SimpleNamespace(name="Vodafone", status="ok", vollstaendig=True, buendel=roh)


def test_die_seite_macht_young_xs_s_und_xl_waehlbar():
    """``householdPortfolio.subscriptions.young`` 138-142 abzüglich der ausgeblendeten
    ``young: ['140','141']``."""
    assert junge_tarife(_seite()) == frozenset({"138", "139", "142"})
    assert junge_tarife("<html></html>") is None


def test_young_tarife_werden_eigene_buendel_mit_kundengruppe():
    roh, aufrufe = _lauf()
    young = _paare(roh, KUNDENGRUPPE_YOUNG)
    assert {t for t, _ in young} == {
        "GigaMobil Young XS",
        "GigaMobil Young S",
        "GigaMobil Young XL",
    }
    assert {d for t, d in young if t.endswith(" XS") or t.endswith(" S")} == {12, 24}
    assert {d for t, d in young if t.endswith(" XL")} == {12, 24, 36}
    assert all("kundengruppe" not in s for s in roh if s["tarif_name"] in _STANDARD)
    assert all(s["kundengruppe"] == "young" for s in roh if s["tarif_name"] in _YOUNG)
    assert [a for a in aufrufe if not a.startswith("https://api.")] == [
        UEBERSICHT,
        _SEITE,
    ]
    assert sum("salesChannel=Online.Young" in a for a in aufrufe) == 1


def test_young_traegt_aktion_und_preis_danach_mit_beleg():
    roh, _ = _lauf()
    je = {
        (s["tarif_name"], s["laufzeit_monate"]): s for s in roh if s.get("kundengruppe")
    }
    xs = je[("GigaMobil Young XS", 24)]
    assert (xs["tarif_monatlich"], xs["tarif_listenpreis"]) == (14.99, 21.99)
    assert [
        (p["von_monat"], p["bis_monat"], p["betrag"]) for p in xs["tarif_phasen"]
    ] == [
        (1, 24, 14.99),
        (25, None, 21.99),
    ]
    assert "Monat 1-24: 14,99 € statt 21,99 €" in xs["tarif_phasen"][0]["beleg"]
    xl = je[("GigaMobil Young XL", 12)]
    assert [
        (p["von_monat"], p["bis_monat"], p["betrag"]) for p in xl["tarif_phasen"]
    ] == [
        (1, 12, 20.99),
        (13, 24, 29.99),
        (25, None, 71.99),
    ]
    assert xl["geraet_monatsrate"] == 58.5 and xl["geraet_zuzahlung"] == 1.0


def test_young_xs_und_s_gibt_es_nicht_mit_36_raten():
    roh, _ = _lauf()
    young = _paare(roh, KUNDENGRUPPE_YOUNG)
    assert ("GigaMobil Young XS", 36) not in young
    assert ("GigaMobil Young S", 36) not in young
    assert ("GigaMobil Young XL", 36) in young


def test_young_m_und_l_sind_ausgeblendet_und_familycard_ist_keine_young_zeile():
    roh, _ = _lauf()
    namen = {s["tarif_name"] for s in roh if s.get("kundengruppe")}
    assert namen.isdisjoint({"GigaMobil Young M", "GigaMobil Young L"})
    assert not any(n.startswith("FamilyCard") for n in namen)


def test_ohne_lesbare_young_liste_keine_young_zeilen_und_nichts_endet():
    """Die Produktseite ist nicht verständlich: Young bleibt unbekannt, und kein Gerät
    gilt als vollständig gelesen (bestehende Young-Zeilen enden nicht still)."""
    roh, aufrufe = _lauf(seite="<html></html>")
    assert not any(s.get("kundengruppe") for s in roh)
    assert not any("salesChannel=Online.Young" in a for a in aufrufe)
    assert angebot_ende.lesungen(roh) == {}


def test_scheitert_der_young_abruf_gilt_das_geraet_nicht_als_vollstaendig_gelesen():
    gut, _ = _lauf()
    assert set(angebot_ende.lesungen(gut)) == {("Vodafone", _SKU)}
    kaputt = _vorschau()
    hole, _ = _hole(young="")
    loese_tarifnamen(hole, {}, kaputt)
    assert ("Mobil XL", 36) in _paare(kaputt)
    assert not any(s.get("kundengruppe") for s in kaputt)
    assert angebot_ende.lesungen(kaputt) == {}


def test_ein_young_angebot_ohne_young_im_namen_wuerde_standard_ueberschreiben():
    umbenannt = _text("vodafone_tarif_hardware_s26_young_20261123.json").replace(
        "GigaMobil Young XS", "Mobil XS"
    )
    roh, _ = _lauf(young=umbenannt)
    assert {s["tarif_name"] for s in roh if s.get("kundengruppe")} == {
        "GigaMobil Young S",
        "GigaMobil Young XL",
    }


def _buendel(roh: list[dict]) -> list[Buendel]:
    bestand = Tarifbestand.aus_datei(ZUSTAND / "tarife.jsonl")
    bilanz = aus_rohsaetzen(roh, bestand, HEUTE)
    return bilanz.buendel


def test_young_buendel_haben_eigene_schluessel_und_kein_sim_only_blatt():
    roh, _ = _lauf()
    buendel = _buendel(roh)
    ids = [b.id for b in buendel]
    assert len(ids) == len(set(ids)), "zwei Bündel teilen einen Schlüssel"
    young = [b for b in buendel if b.kundengruppe == "young"]
    standard = [b for b in buendel if b.kundengruppe is None]
    assert {b.tarif_name for b in young} == {
        "GigaMobil Young XS",
        "GigaMobil Young S",
        "GigaMobil Young XL",
    }
    assert {b.tarif_name for b in standard} == {"Mobil XS", "Mobil S", "Mobil XL"}
    assert {b.id.split("--")[3] for b in young}.isdisjoint(
        {b.id.split("--")[3] for b in standard}
    )
    assert {b.tarif_id_guete for b in young} == {"nur_mit_geraet"}
    assert buendel_id(_SKU, "Vodafone", "GigaMobil Young XS", 24) in ids


def test_kundengruppe_wird_gespeichert_und_der_standard_bleibt_ohne_feld(tmp_path):
    roh, _ = _lauf()
    buendel = _buendel(roh)
    tco = TcoDB(tmp_path / "state" / "geraete_tco.json")
    tco.upsert_buendel(buendel, HEUTE)
    assert tco.save(HEUTE)
    tco = TcoDB(tmp_path / "state" / "geraete_tco.json")
    for b in buendel:
        satz = tco.nach_id(b.id)
        if b.kundengruppe:
            assert satz["kundengruppe"] == "young"
        else:
            assert "kundengruppe" not in satz


def test_young_zaehlt_nicht_fuer_vergleich_referenz_und_sieger():
    """Der Vergleich nennt Neuvertragspreise für alle; ein Tarif nur für Kunden unter 28
    steht als Zeile da, stellt aber weder Δ noch Referenz noch Sieger."""
    young = ("", [], HEUTE, None, "Vodafone", "GigaMobil Young XS")
    standard = ("", [], HEUTE, None, "Vodafone", "Mobil XS")
    assert buendel_zaehlt(*young) is False
    assert buendel_zaehlt(*standard) is True
    satz = {"anbieter": "Vodafone", "tarif_name": "GigaMobil Young XS"}
    assert satz_zaehlt(satz, HEUTE) is False
    assert satz_zaehlt({**satz, "tarif_name": "Mobil XS"}, HEUTE) is True
    felder = geraete_notbremse.felder_aus_satz(satz, HEUTE)
    assert felder["zaehlt"] is False and felder["nur_kundengruppe"] is True
    assert felder["notbremse"]["kurz"] == "nur unter 28"
    standard_satz = {**satz, "tarif_name": "Mobil XS"}
    assert geraete_notbremse.felder_aus_satz(standard_satz, HEUTE)["notbremse"] is None


def _phasen(roh: list[dict], tarif: str, laufzeit: int) -> list[tuple]:
    satz = next(
        s for s in roh if s["tarif_name"] == tarif and s["laufzeit_monate"] == laufzeit
    )
    return [(p["von_monat"], p["bis_monat"], p["betrag"]) for p in satz["tarif_phasen"]]


def test_bei_36_raten_gilt_nach_monat_24_der_listenpreis_minus_ratenzahlungsrabatt():
    """Mobil XL, 36 Raten: Monat 1-24 31,95 €, Monat 25-36 81,95 - 3,00 = 78,95 €
    (`discount.monetary`: „Ratenzahlungsrabatt: Wird für die Dauer der Ratenzahlung
    gewährt“, -3,00 €), ab Monat 37 der Listenpreis 81,95 €."""
    roh, _ = _lauf()
    assert _phasen(roh, "Mobil XL", 36) == [
        (1, 24, 31.95),
        (25, 36, 78.95),
        (37, None, 81.95),
    ]
    satz = next(
        s for s in roh if s["tarif_name"] == "Mobil XL" and s["laufzeit_monate"] == 36
    )
    assert (
        "laut Antwort: Ratenzahlungsrabatt für die Dauer der Ratenzahlung"
        in (satz["tarif_phasen"][1]["beleg"])
    )


def test_gegenprobe_bei_24_und_12_raten_deckt_die_antwort_den_rabatt_schon_ab():
    roh, _ = _lauf()
    assert _phasen(roh, "Mobil XL", 24) == [(1, 24, 30.45), (25, None, 81.95)]
    assert [p[:2] for p in _phasen(roh, "Mobil XL", 12)] == [
        (1, 12),
        (13, 24),
        (25, None),
    ]


def test_gegenprobe_ohne_ratenzahlungsrabatt_bleibt_es_beim_listenpreis():
    """Mobil XS hat keinen Ratenzahlungsrabatt: ab Monat 25 der Listenpreis."""
    roh, _ = _lauf()
    assert _phasen(roh, "Mobil XS", 24) == [(1, 24, 19.95), (25, None, 31.95)]


def test_young_xl_36_raten_folgt_derselben_regel():
    roh, _ = _lauf()
    assert _phasen(roh, "GigaMobil Young XL", 36) == [
        (1, 24, 26.99),
        (25, 36, 68.99),
        (37, None, 71.99),
    ]


WARTUNG = "<html><body>Wartungsarbeiten</body></html>"


def _nacht(pfad, tag: str, seite: str, uebersicht: str, **kw) -> TcoDB:
    """Ein Lauftag mit den echten Laufklassen: Sammler, Bündel, Speicher, Ende."""
    roh = _vorschau()
    hole, _ = _hole(seite=seite, uebersicht=uebersicht, **kw)
    loese_tarifnamen(hole, {}, roh)
    bestand = Tarifbestand.aus_datei(ZUSTAND / "tarife.jsonl")
    tco = TcoDB(pfad)
    tco.upsert_buendel(aus_rohsaetzen(roh, bestand, tag).buendel, tag)
    angebot_ende.nach_lauf(tco.buendel(), [_bilanz(roh)], tag)
    assert tco.save(tag)
    return TcoDB(pfad)


def _id(tarif: str, laufzeit: int) -> str:
    return buendel_id(_SKU, "Vodafone", tarif, laufzeit)


def test_ausfall_des_seitenlesens_macht_xs_36_nicht_wieder_gueltig(tmp_path):
    """Nacht 1: Seiten lesbar. Nacht 2: Wartungsseite. XS/36 ist auf vodafone.de nicht
    wählbar und wird durch den Ausfall keine zählende Zeile; die übrigen Zeilen
    sagen, dass die Sichtbarkeit heute nicht geprüft ist."""
    pfad = tmp_path / "state" / "geraete_tco.json"
    tco = _nacht(pfad, GESTERN, _seite(), _uebersicht())
    assert tco.nach_id(_id("Mobil XS", 36)) is None
    assert tco.nach_id(_id("Mobil XS", 24)).get("lesungsvermerke") is None

    tco = _nacht(pfad, HEUTE, WARTUNG, WARTUNG)
    assert tco.nach_id(_id("Mobil XS", 36)) is None
    assert tco.nach_id(_id("Mobil S", 36)) is None
    assert tco.nach_id(_id("Mobil XL", 36)) is not None
    satz = tco.nach_id(_id("Mobil XS", 24))
    assert set(satz["lesungsvermerke"]) == {UNGEPRUEFT, REGEL_UNBELEGT}
    felder = geraete_notbremse.felder_aus_satz(satz, HEUTE)
    assert felder["lesung_marke"] == (
        "Sichtbarkeit heute nicht geprüft · Regel zu 36 Raten nicht belegt"
    )


def test_fehlender_regeltext_steht_an_den_gespeicherten_zeilen_und_geht_wieder(
    tmp_path,
):
    pfad = tmp_path / "state" / "geraete_tco.json"
    ohne = _ohne_hinweise
    tco = _nacht(pfad, GESTERN, ohne(_seite()), ohne(_uebersicht()))
    satz = tco.nach_id(_id("Mobil XS", 24))
    assert satz["lesungsvermerke"] == [REGEL_UNBELEGT]
    assert geraete_notbremse.felder_aus_satz(satz, GESTERN)["lesung_marke"] == (
        "Regel zu 36 Raten nicht belegt"
    )
    tco = _nacht(pfad, HEUTE, _seite(), _uebersicht())
    satz = tco.nach_id(_id("Mobil XS", 24))
    assert "lesungsvermerke" not in satz
    assert geraete_notbremse.felder_aus_satz(satz, HEUTE)["lesung_marke"] == ""


def test_marke_nennt_nur_bekannte_vermerke():
    assert marke(()) == "" and marke(None) == ""
    assert marke([UNGEPRUEFT]) == "Sichtbarkeit heute nicht geprüft"
    assert marke(["unbekannt"]) == ""


def test_reicht_die_restzeit_nicht_bleibt_young_aus_und_standard_unberuehrt(
    monkeypatch, caplog
):
    """CLAUDE.md Regel 8: Young rechnet gegen die Restzeit des Jobs. Die Standardtarife
    kommen zuerst und bleiben vollständig; Young wird ausgelassen und gemeldet, kein
    Gerät gilt als vollständig gelesen."""
    from telco_radar.collect.geraete import vodafone_young

    monkeypatch.setattr(vodafone_young, "_frist_reicht_fuer", lambda sekunden: False)
    with caplog.at_level(logging.WARNING, logger=vodafone_modul.log.name):
        roh, aufrufe = _lauf()
    assert not any("salesChannel=Online.Young" in a for a in aufrufe)
    assert not any(s.get("kundengruppe") for s in roh)
    assert _paare(roh) >= {("Mobil XS", 24), ("Mobil XL", 36)}
    assert angebot_ende.lesungen(roh) == {}
    assert "Restzeit des Jobs reicht nicht fuer die Young-Abrufe" in caplog.text


def test_gegenprobe_reicht_die_restzeit_wird_young_geholt():
    roh, aufrufe = _lauf()
    assert any("salesChannel=Online.Young" in a for a in aufrufe)
    assert set(angebot_ende.lesungen(roh)) == {("Vodafone", _SKU)}


def _vf_karte(tarif: str, laufzeit: int, **zusatz) -> dict:
    return {
        "eigen": True,
        "sku_id": _SKU,
        "band": "XS",
        "tarif": tarif,
        "laufzeit": laufzeit,
        "raten_laufzeit": laufzeit,
        **zusatz,
    }


def test_die_seite_sagt_vodafone_bietet_xs_s_nicht_mit_36_raten_an():
    karten = [_vf_karte("Mobil XS", 24), _vf_karte("Mobil S", 12)]
    zustand = geraete_laufzeit._vodafone_bietet_nicht_an(karten, "XS", 36, [])
    assert zustand["kurz"] == geraete_laufzeit.DELTA_VF_NICHT_ANGEBOTEN
    assert zustand["satz"] == (
        "Kein Abstand: Vodafone bietet Mobil S und Mobil XS nicht mit 36 Raten an."
    )


def test_gegenprobe_xl_mit_36_raten_wird_nicht_als_nicht_angeboten_benannt():
    karten = [_vf_karte("Mobil XL", 24, band="XL")]
    assert geraete_laufzeit._vodafone_bietet_nicht_an(karten, "XL", 36, []) is None


def test_ausgeblendete_tarife_heissen_derzeit_nicht_im_angebot():
    weg = _vf_karte("Mobil M", 24, band="M", nicht_mehr_im_angebot=True)
    zustand = geraete_laufzeit._vodafone_bietet_nicht_an([weg], "M", 24, [weg])
    assert zustand["kurz"] == geraete_laufzeit.DELTA_VF_NICHT_IM_ANGEBOT
    noch = _vf_karte("Mobil M", 24, band="M")
    assert geraete_laufzeit._vodafone_bietet_nicht_an([noch], "M", 24, [noch]) is None
