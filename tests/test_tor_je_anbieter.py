"""Das Tor hält nur zurück, was wirklich nicht sauber gelesen wurde.

Vom 24. bis 29.12.2026 gab es keine neuen Preise, weil 18 von rund 3.500
o2-Zeilen ohne Grund fehlten. Eine solche Zeile wird jetzt mit ihrem alten
Datum weitergeführt, und jeder andere Befund nennt seinen Anbieter.

Das echte Tor läuft durch; nachgebaut sind nur die Abrufe bei den Shops
(Regeln 1 bis 3 und der Neuabruf).
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import sys

import pytest
from preislauf import antwort

TEILE = (pathlib.Path(__file__).resolve().parents[1]
         / "outputs" / "poc-daten" / "teile")
sys.path.insert(0, str(TEILE))
_spec = importlib.util.spec_from_file_location(
    "tor_je_anbieter_test", TEILE / "tor.py")
tor = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tor)

HEUTE, GESTERN = "2026-12-20", "2026-12-19"
VOR_7_TAGEN, VOR_8_TAGEN = "2026-12-13", "2026-12-12"
TARIFWELT = "Saturn/MediaMarkt · o2-Netz"
ANBIETER = {
    "vodafone": ("Vodafone", "https://www.vodafone.de/x"),
    "o2": ("o2", "https://www.o2online.de/x"),
    "telekom": ("Telekom", "https://www.telekom.de/x"),
    "congstar": ("congstar", "https://www.congstar.de/x"),
    "tarifwelt": (TARIFWELT, "https://tarife.mediamarkt.de/x"),
}
PRUEFNAMEN = ("Vodafone", "o2", "Telekom", "congstar", "Tarifwelt")


def _zeile(stamm="telekom", farbe="schwarz", datum=HEUTE, zuzahlung="99.0",
           kundengruppe="Standard"):
    name, url = ANBIETER[stamm]
    zeile = dict.fromkeys(
        ("tarif_id", "netz", "tarif_listenpreis", "tarif_phasen",
         "luecke", "aktionen"), "") | {
        "anbieter": name, "geraet": "Gerät A", "speicher_gb": "256",
        "farbe": farbe, "sku_id": f"geraet-a-256gb-{farbe}",
        "tarif_name": "Tarif M", "kundengruppe": kundengruppe,
        "zahlweise": "Raten 24 Monate", "laufzeit_monate": "24",
        "tarif_bindung_monate": "24", "tarif_monatlich": "49.95",
        "geraet_zuzahlung": zuzahlung, "geraet_monatsrate": "35.5",
        "anschlusspreis": "39.95", "quelle_url": url,
        "abgerufen_am": datum}
    kosten = tor.kosten_ueber(tor._nb._buendel(zeile))
    return zeile | {"gesamtkosten_eur": str(kosten.gesamt),
                    "zeitraum_monate": str(kosten.monate),
                    "monatlich_schnitt_eur": str(kosten.monatlich)}


def _grundstock(datum=HEUTE):
    """Je Anbieter eine Standard- und eine Young-Zeile: ohne Befund."""
    return [_zeile(stamm, kundengruppe=gruppe, datum=datum)
            for stamm in ANBIETER for gruppe in ("Standard", "young")]


def _kein_angebot(zeile):
    return {k: zeile[k] for k in (
        "geraet", "tarif_name", "kundengruppe", "speicher_gb", "farbe",
        "zahlweise", "laufzeit_monate")} | {
        "ausgang": "kein_angebot", "grund": "im Shop nicht mehr angeboten"}


@pytest.fixture
def congstar_seite():
    return antwort("congstar_produkt_iphone17_20260929.html.gz")


@pytest.fixture
def pruefe(tmp_path, monkeypatch):
    def lauf(gestern, heute, ausgaenge=(), ohne_probe=None, aendere=None,
             vodafone_liste=None, congstar_seite=None, echtes_soll=False):
        je_stamm = {s: [z for z in heute if z["anbieter"] == name]
                    for s, (name, _) in ANBIETER.items()}
        teile = {s: {"zeilen": len(z), "zeilen_mit_gesamtkosten": len(z),
                     "young_zeilen": 1, "luecken": {}}
                 for s, z in je_stamm.items()}
        teile["telekom"]["ausgaenge"] = list(ausgaenge)
        teile["vodafone"]["modelle_soll"] = len(vodafone_liste or ())
        namen = {s: n for s, (n, _) in ANBIETER.items()} | {
            "tarifwelt": "MediaMarkt/Saturn Tarifwelt"}
        daten = {
            "tabelle": heute, "teile_csv": je_stamm, "teile_json": teile,
            "zusammenfassung": {
                "zeilen_gesamt": len(heute),
                "zeilen_mit_gesamtkosten": len(heute),
                "anbieter": {namen[s]: dict(t, zaehlbasis="x")
                             for s, t in teile.items()}},
            "versand": {n: {"betrag": 0.0, "quelle": "x", "datum": HEUTE}
                        for n, _ in ANBIETER.values()}}
        if aendere:
            aendere(daten)

        def stichproben(*_):
            for name in PRUEFNAMEN:
                if name != ohne_probe:
                    tor.ok(3, name, "Stichprobe stimmt.")
            tor._schreibe_gegenpruefung()

        def shop(name):
            if name == "Vodafone" and vodafone_liste:
                return lambda url, **_: (200, json.dumps({"data": {
                    "numberOfDevices": len(vodafone_liste), "devices": [
                        {"modelName": n, "virtualItemId": n,
                         "hubpage": {"href": f"/{n}"}} for n in vodafone_liste]}}))
            if name == "congstar" and congstar_seite:
                return lambda url, **_: (200, congstar_seite)
            return lambda url, **_: (403, "gesperrt")

        for feld, wert in {
            "HEUTE": HEUTE, "AUSGABE": tmp_path, "BEFUNDE": [],
            "BERICHT": tmp_path / "bericht.md",
            "ERGEBNIS": tmp_path / "ergebnis.json",
            "lade_tabelle": lambda: daten,
            "_tabelle_gestern": lambda: gestern,
            "_modell_noch_im_soll": (
                tor._modell_noch_im_soll if echtes_soll
                else lambda zeile, live: True),
            "regel1_soll": (
                tor.regel1_soll if vodafone_liste else lambda *_: {}),
            "regel2_zweite_liste": lambda *_: None,
            "regel3_stichproben": stichproben,
            "loch": lambda cfg, quellen, name, **_: shop(name),
        }.items():
            monkeypatch.setattr(tor, feld, wert)
        monkeypatch.setattr(sys, "argv", ["tor.py"])
        code = tor.main()
        ergebnis = json.loads(
            (tmp_path / "ergebnis.json").read_text(encoding="utf-8"))
        return code, ergebnis

    return lauf


def _weiter(ergebnis):
    return [(z["anbieter"], z["farbe"], z["geraet_zuzahlung"],
             z["abgerufen_am"]) for z in ergebnis.get("weitergefuehrt", [])]


def _rot(ergebnis):
    return [b for b in ergebnis["befunde"] if b["art"] == "ROT"]


def _ohne_befund(code, ergebnis):
    assert _rot(ergebnis) == []
    assert (code, ergebnis.get("gescheiterte_anbieter")) == (0, [])


@pytest.mark.parametrize("datum, belegt, erwartet", [
    pytest.param(GESTERN, False, 1, id="ohne Beleg bleibt sie stehen"),
    pytest.param(GESTERN, True, 0, id="belegter Wegfall ist weg"),
    pytest.param(VOR_7_TAGEN, False, 1, id="7 Tage alt bleibt stehen"),
    pytest.param(VOR_8_TAGEN, False, 0, id="8 Tage alt entfällt"),
])
def test_eine_fehlende_zeile_haelt_den_lauf_nicht_auf(
        pruefe, datum, belegt, erwartet):
    fehlend = _zeile(farbe="blau", datum=datum)
    code, ergebnis = pruefe(
        [*_grundstock(GESTERN), fehlend], _grundstock(),
        ausgaenge=[_kein_angebot(fehlend)] if belegt else [])
    _ohne_befund(code, ergebnis)
    assert _weiter(ergebnis) == [("Telekom", "blau", "99.0", datum)] * erwartet
    assert any("Gerät A" in b["text"] for b in ergebnis["befunde"]
               if b["art"] == "LUECKE"), "die Lücke ist nicht benannt"


@pytest.mark.parametrize("datum, erwartet", [
    pytest.param(GESTERN, 1, id="alter Preis bleibt stehen"),
    pytest.param(VOR_8_TAGEN, 0, id="alter Preis zu alt, neuer gilt"),
])
def test_ein_unbestaetigter_preissprung_laesst_den_alten_preis_stehen(
        pruefe, datum, erwartet):
    code, ergebnis = pruefe(
        [*_grundstock(GESTERN), _zeile(farbe="blau", datum=datum)],
        [*_grundstock(), _zeile(farbe="blau", zuzahlung="149.0")])
    _ohne_befund(code, ergebnis)
    assert _weiter(ergebnis) == [("Telekom", "blau", "99.0", datum)] * erwartet


def test_ein_vom_shop_bestaetigter_preissprung_gilt_sofort(pruefe):
    """Die Telekom-Zeilen stimmen alle mit den Summen überein, die der Shop
    selbst nennt."""
    def bestaetigt(daten):
        daten["teile_json"]["telekom"]["summen_probe_zeilen"] = 3

    code, ergebnis = pruefe(
        [*_grundstock(GESTERN), _zeile(farbe="blau", datum=GESTERN)],
        [*_grundstock(), _zeile(farbe="blau", zuzahlung="149.0")],
        aendere=bestaetigt)
    _ohne_befund(code, ergebnis)
    assert _weiter(ergebnis) == []


def _iphone_bei_congstar(**felder):
    """Zeile, die zur gespeicherten Produktseite passt: 19 € Zuzahlung."""
    return _zeile("congstar", **felder) | {
        "geraet": "Apple iPhone 17", "farbe": "white",
        "sku_id": "iphone-17-256gb-white", "tarif_name": "Allnet Flat XS"}


@pytest.mark.parametrize("neuer_preis, bleibt", [
    pytest.param("19.0", 0, id="Produktseite nennt den neuen Preis"),
    pytest.param("29.0", 1, id="Produktseite nennt einen anderen Preis"),
])
def test_bei_einem_preissprung_entscheidet_die_produktseite(
        pruefe, congstar_seite, neuer_preis, bleibt):
    code, ergebnis = pruefe(
        [*_grundstock(GESTERN), _iphone_bei_congstar(datum=GESTERN)],
        [*_grundstock(), _iphone_bei_congstar(zuzahlung=neuer_preis)],
        congstar_seite=congstar_seite)
    _ohne_befund(code, ergebnis)
    assert _weiter(ergebnis) == [("congstar", "white", "99.0", GESTERN)] * bleibt


@pytest.mark.parametrize("raten, bleibt", [("24", 1), ("12", 0)])
def test_ein_angebot_ist_nicht_weg_solange_die_produktseite_es_nennt(
        pruefe, congstar_seite, raten, bleibt):
    """Die Produktseite nennt 24 und 36 Raten."""
    fehlend = _iphone_bei_congstar(datum=GESTERN) | {
        "zahlweise": f"Raten {raten} Monate", "laufzeit_monate": raten}

    def gemeldet(daten):
        daten["teile_json"]["congstar"]["ausgaenge"] = [_kein_angebot(fehlend)]

    code, ergebnis = pruefe(
        [*_grundstock(GESTERN), fehlend], _grundstock(), aendere=gemeldet,
        congstar_seite=congstar_seite)
    _ohne_befund(code, ergebnis)
    assert len(_weiter(ergebnis)) == bleibt


@pytest.mark.parametrize("geraete_im_shop, bleibt", [
    pytest.param(1, 0, id="ganze Liste gelesen"),
    pytest.param(2, 1, id="nur halbe Liste gelesen"),
])
def test_nur_die_ganze_geraeteliste_belegt_dass_ein_geraet_weg_ist(
        pruefe, geraete_im_shop, bleibt):
    def gelesen(daten):
        daten["teile_json"]["telekom"] |= {
            "modelle_liste": ["Gerät A"], "modelle_soll": geraete_im_shop}

    fehlend = _zeile(datum=GESTERN) | {"geraet": "Gerät B"}
    code, ergebnis = pruefe(
        [*_grundstock(GESTERN), fehlend], _grundstock(), aendere=gelesen)
    _ohne_befund(code, ergebnis)
    assert len(_weiter(ergebnis)) == bleibt


@pytest.mark.parametrize("ausgang", ["blockiert", "keine_zeilen", "fehler"])
def test_nicht_gelesen_heisst_nicht_verschwunden(pruefe, ausgang):
    fehlend = _zeile(farbe="blau", datum=GESTERN)
    code, ergebnis = pruefe(
        [*_grundstock(GESTERN), fehlend], _grundstock(),
        ausgaenge=[_kein_angebot(fehlend) | {"ausgang": ausgang}])
    _ohne_befund(code, ergebnis)
    assert _weiter(ergebnis) == [("Telekom", "blau", "99.0", GESTERN)]


def _auswahl(**felder):
    """Was die Produktseite des Geräts heute zur Auswahl stellt."""
    return {"geraet": "Gerät A"} | felder


def _angebot(farbe, monate):
    return {"speicher_gb": 256, "farbe": farbe, "tarif_name": "Tarif M",
            "laufzeit_monate": monate}


BLAU = {"speicher_gb": 256, "farbe": "blau"}
GRUEN = {"speicher_gb": 256, "farbe": "grün"}


@pytest.mark.parametrize("auswahl, bleibt", [
    pytest.param(_auswahl(varianten=[GRUEN]), 0, id="Farbe weg"),
    pytest.param(_auswahl(varianten=[GRUEN], unvollstaendig=True), 1,
                 id="Seite nur halb gelesen"),
    pytest.param(_auswahl(speicher_angeboten=[512]), 0, id="Speicher weg"),
    pytest.param(_auswahl(speicher_angeboten=[512],
                          speicher_nicht_vorraetig=[256]), 0,
                 id="Speicher ausverkauft"),
    pytest.param(_auswahl(varianten=[BLAU], kombinationen=[_angebot("blau", 36)]),
                 0, id="24 Raten weg"),
    pytest.param(_auswahl(varianten=[BLAU], kombinationen=[_angebot("blau", 24)]),
                 1, id="steht noch zur Auswahl"),
])
def test_eine_variante_ist_weg_wenn_die_produktseite_sie_nicht_mehr_nennt(
        pruefe, auswahl, bleibt):
    def gelesen(daten):
        daten["teile_json"]["telekom"]["varianten_je_modell"] = [auswahl]

    fehlend = _zeile(farbe="blau", datum=GESTERN)
    code, ergebnis = pruefe(
        [*_grundstock(GESTERN), fehlend], _grundstock(), aendere=gelesen)
    _ohne_befund(code, ergebnis)
    assert _weiter(ergebnis) == [("Telekom", "blau", "99.0", GESTERN)] * bleibt


@pytest.mark.parametrize("bestand, fehlen, erwartet", [
    pytest.param(100, 69, 69, id="69 Prozent: Einbruch, alle bleiben"),
    pytest.param(100, 19, 0, id="19 Prozent: normaler Verlust"),
    pytest.param(200, 51, 0, id="über 50 Zeilen, aber unter 30 Prozent"),
    pytest.param(10, 7, 0, id="über 30 Prozent, aber wenige Zeilen"),
])
def test_ein_gemeldeter_wegfall_zaehlt_nicht_bei_einem_einbruch(
        pruefe, bestand, fehlen, erwartet):
    farben = [f"farbe{i:03}" for i in range(bestand)]
    gestern = [_zeile(farbe=f, datum=GESTERN) for f in farben]
    code, ergebnis = pruefe(
        [*_grundstock(GESTERN), *gestern],
        [*_grundstock(), *(_zeile(farbe=f) for f in farben[fehlen:])],
        ausgaenge=[_kein_angebot(z) for z in gestern[:fehlen]])
    _ohne_befund(code, ergebnis)
    assert sorted(z["farbe"] for z in ergebnis.get("weitergefuehrt", [])) \
        == farben[:erwartet]
    assert ergebnis["eingebrochen"] == ["telekom"] * bool(erwartet)


def _mit(**felder):
    """Erste Zeile des Anbieters ändern, auch in der Teil-Tabelle."""
    return lambda stamm: lambda daten: daten["teile_csv"][stamm][0].update(
        felder)


def _falsche_zahl(stamm):
    return lambda daten: daten["teile_json"][stamm].update(zeilen=99)


def _kein_versand(stamm):
    return lambda daten: daten["versand"].pop(ANBIETER[stamm][0])


def _doppelt(stamm):
    return lambda daten: daten["teile_csv"][stamm][1].update(
        kundengruppe="Standard")


@pytest.mark.parametrize("stamm", ["o2", "tarifwelt"])
@pytest.mark.parametrize("fehler", [
    pytest.param(_mit(luecke="Anschlusspreis"), id="Regel 4, Lücke trotz Summe"),
    pytest.param(_mit(tarif_listenpreis="-1"), id="Regel 4, negativer Preis"),
    pytest.param(_doppelt, id="Regel 4, doppelte Zeile"),
    pytest.param(_mit(quelle_url=""), id="Regel 5, keine Quelle"),
    pytest.param(_mit(quelle_url="https://example.invalid/x"),
                 id="Regel 5, fremde Quelle"),
    pytest.param(_mit(abgerufen_am=""), id="Regel 5, kein Datum"),
    pytest.param(_mit(abgerufen_am=VOR_8_TAGEN), id="Regel 5, zu alt"),
    pytest.param(_mit(gesamtkosten_eur="1.0"), id="Regel 8, falsche Summe"),
    pytest.param(_falsche_zahl, id="Regel 8, falsche Zeilenzahl"),
    pytest.param(_kein_versand, id="Regel 8, Versand fehlt"),
])
def test_ein_befund_haelt_nur_seinen_anbieter_zurueck(pruefe, fehler, stamm):
    code, ergebnis = pruefe(
        _grundstock(GESTERN), _grundstock(), aendere=fehler(stamm))
    assert ergebnis.get("gescheiterte_anbieter") == [stamm], _rot(ergebnis)
    assert code == 1


@pytest.mark.parametrize("name, stamm", [
    ("o2", "o2"), ("Tarifwelt", "tarifwelt")])
def test_eine_fehlende_stichprobe_haelt_nur_ihren_anbieter_zurueck(
        pruefe, name, stamm):
    code, ergebnis = pruefe(
        _grundstock(GESTERN), _grundstock(), ohne_probe=name)
    assert ergebnis.get("gescheiterte_anbieter") == [stamm], _rot(ergebnis)
    assert code == 1


@pytest.mark.parametrize("liste, scheitert", [
    (["Gerät A"], False), (["Gerät A", "Gerät B"], True)])
def test_ein_geraet_der_shopliste_ohne_zeilen_haelt_den_anbieter_zurueck(
        pruefe, liste, scheitert):
    _, ergebnis = pruefe(
        _grundstock(GESTERN), _grundstock(), vodafone_liste=liste)
    assert ("vodafone" in ergebnis["gescheiterte_anbieter"]) == scheitert, \
        _rot(ergebnis)


@pytest.mark.parametrize("name, slug", [
    ("Samsung Galaxy S26", "galaxy-s26"), ("Xiaomi 15", "15")])
def test_preise_einer_kaputten_geraeteseite_bleiben_stehen(pruefe, name, slug):
    """MediaMarkt und Saturn: Die Seite eines Geräts antwortet heute mit 404."""
    shop = "https://tarife.mediamarkt.de/smartphones/x/"
    iphone = {"geraet": "Apple iPhone 17", "quelle_url": f"{shop}iphone-17/"}

    def tabelle(datum):
        return [z | iphone if z["anbieter"] == TARIFWELT else z
                for z in _grundstock(datum)]

    def nicht_gelesen(daten):
        daten["teile_json"]["tarifwelt"]["je_modell"] = {
            modell: {"zeilen": 0, "luecken_gruende": ["nicht gelesen: HTTP 404"]}
            for modell in tor.MODELL_SLUGS}

    kaputt = _zeile("tarifwelt", datum=GESTERN) | {
        "geraet": name, "quelle_url": f"{shop}{slug}/?speicher=256"}
    _, ergebnis = pruefe([*tabelle(GESTERN), kaputt], tabelle(HEUTE),
                         vodafone_liste=["Gerät A"],
                         aendere=nicht_gelesen, echtes_soll=True)
    assert "tarifwelt" not in ergebnis["gescheiterte_anbieter"], _rot(ergebnis)
    assert [(z["geraet"], z["abgerufen_am"])
            for z in ergebnis["weitergefuehrt"]] == [(name, GESTERN)]


def test_ohne_tabelle_von_gestern_sind_alle_betroffen(pruefe):
    code, ergebnis = pruefe(None, _grundstock())
    assert ergebnis.get("gescheiterte_anbieter") == ["alle"], _rot(ergebnis)
    assert code == 1
