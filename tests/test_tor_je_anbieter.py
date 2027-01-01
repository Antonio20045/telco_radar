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
def pruefe(tmp_path, monkeypatch):
    def lauf(gestern, heute, ausgaenge=(), ohne_probe=None, aendere=None):
        je_stamm = {s: [z for z in heute if z["anbieter"] == name]
                    for s, (name, _) in ANBIETER.items()}
        teile = {s: {"zeilen": len(z), "zeilen_mit_gesamtkosten": len(z),
                     "young_zeilen": 1, "luecken": {}}
                 for s, z in je_stamm.items()}
        teile["telekom"]["ausgaenge"] = list(ausgaenge)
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

        for feld, wert in {
            "HEUTE": HEUTE, "AUSGABE": tmp_path, "BEFUNDE": [],
            "BERICHT": tmp_path / "bericht.md",
            "ERGEBNIS": tmp_path / "ergebnis.json",
            "lade_tabelle": lambda: daten,
            "_tabelle_gestern": lambda: gestern,
            "_modell_noch_im_soll": lambda zeile, live: True,
            "regel1_soll": lambda *_: {},
            "regel2_zweite_liste": lambda *_: None,
            "regel3_stichproben": stichproben,
            "loch": lambda *_, **__: lambda url, **___: (403, "gesperrt"),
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


def test_ohne_tabelle_von_gestern_sind_alle_betroffen(pruefe):
    code, ergebnis = pruefe(None, _grundstock())
    assert ergebnis.get("gescheiterte_anbieter") == ["alle"], _rot(ergebnis)
    assert code == 1
