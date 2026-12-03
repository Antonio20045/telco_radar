"""1&1: Seitenliste aus dem Rückfall, Kachelname und die kurze Meldung (22.11.2026).

Befund auf der Geräteseite: unter „1&1: 37 von 41 Modellen“ stand ein langer roter
Text mit acht Übersichten, die am 21.11.2026 gestört waren, obwohl die Übersicht von
heute ganz gelesen war; vier Modelle fehlten. Zwei davon (Fairphone 6, Galaxy S26+)
besuchte der Lauf, scheiterten aber am Kanarienwert: die Rückfall-Seitenliste (die
Seiten des letzten Laufs, ohne Kachel) kennt den Namen der Kachel nicht, also galt der
Katalogname („Galaxy S26 Plus“, die Kachel heißt „Samsung Galaxy S26+“).

Alle Daten setzen ihr Datum selbst; kein Netz, keine Uhr.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import test_geraete_buendel_kopf_zeitraum as basis
from bestand_pfad import AUTO_KATALOG, ZUSTAND, verlinke_neben_data
from bs4 import BeautifulSoup
from klickbeispiel import karte, laufe, preis, seite
from test_geraete_browser_fixture import HEUTE as SEITE_HEUTE
from test_geraete_klickbedienung import (
    EINSUNDEINS_KANARIE,
    EINSUNDEINS_KNOEPFE,
    EINSUNDEINS_KOERPER,
    EINSUNDEINS_SKRIPT,
)

from telco_radar import geraete_lauf
from telco_radar.analyze.klick_erfassung import erfassungsgrund
from telco_radar.collect.geraete.klickziele import TAGESDATEI, lade_ziele
from telco_radar.erfassung_seitenliste import SATZ_SEITENLISTE, ist_seitenliste
from telco_radar.geraete_vollstaendigkeit import Signale, baue
from telco_radar.report import geraete_vollstaendigkeit as zeile_seite
from telco_radar.report.html import render_site

GESTERN = "2026-11-21"
UEBERSICHT = "https://mobile.1und1.de/smartphones"
BASIS = "https://mobile.1und1.de"
FAIRPHONE = "fairphone-6"
S26_PLUS = "samsung-galaxy-s26-plus"
IPHONE = "apple-iphone-17"
STOERUNG = "Abruf gestört (HTTP 502)"


def _listung(geraet: str, titel_roh: str, speicher: int, farbe: str, url: str) -> dict:
    return {
        "device_id": geraet,
        "anbieter": "1&1",
        "speicher_gb": speicher,
        "farbe_roh": farbe,
        "titel_roh": titel_roh,
        "quelle_url": url,
        "last_verified": "2026-11-19",
    }


LISTUNGEN = [
    _listung(
        FAIRPHONE,
        "Fairphone Fairphone (Gen. 6) 256 GB forest green",
        256,
        "forest green",
        f"{BASIS}/fairphone-6",
    ),
    _listung(
        S26_PLUS,
        "Samsung Samsung Galaxy S26+ 256 GB cobalt violet",
        256,
        "cobalt violet",
        f"{BASIS}/samsung-galaxy-s26-plus",
    ),
]


def _wurzel(tmp_path: Path, klick: dict, db: list[dict] | None) -> Path:
    root = tmp_path / "r"
    zustand = root / "data" / "state"
    (zustand / "klick").mkdir(parents=True)
    shutil.copy2(ZUSTAND / AUTO_KATALOG, zustand / AUTO_KATALOG)
    verlinke_neben_data(root)
    (zustand / "klick" / "1und1.json").write_text(json.dumps(klick), "utf-8")
    if db is not None:
        text = json.dumps({"listungen": db}, ensure_ascii=False)
        (zustand / "geraete_db.json").write_text(text, "utf-8")
    return root


def _besuch(geraet: str, slug: str) -> dict:
    return {"adresse": f"{BASIS}/{slug}", "geraet": geraet, "speicher_gb": 256}


def _rueckfall() -> dict:
    """Die Datei von gestern: jede Übersicht gestört, nur besuchte Seiten."""
    return {
        "anbieter": "1und1",
        "name": "1&1",
        "datum": GESTERN,
        "seiten": [
            _besuch(FAIRPHONE, "fairphone-6"),
            _besuch(S26_PLUS, "samsung-galaxy-s26-plus"),
            _besuch(IPHONE, "iphone-17"),
        ],
        "uebersichten": [
            {"adresse": UEBERSICHT, "status": "gestoert", "grund": STOERUNG}
        ],
    }


def _ziele(root: Path) -> list:
    ziele = lade_ziele(root, TAGESDATEI, hoechste=None)
    return [z for z in ziele if z.name == "1&1"]


def _seiten(ziele: list) -> dict:
    return {s.geraet: s for z in ziele for s in z.seiten}


def test_rueckfallseite_traegt_den_kachelnamen_aus_dem_bestand(tmp_path):
    ziele = _ziele(_wurzel(tmp_path, _rueckfall(), LISTUNGEN))

    seiten = _seiten(ziele)
    assert set(seiten) == {FAIRPHONE, S26_PLUS, IPHONE}
    assert seiten[S26_PLUS].modell == "Galaxy S26+"
    assert seiten[FAIRPHONE].modell == "(Gen. 6)"
    assert seiten[S26_PLUS].modell_auch == "Galaxy S26 Plus"
    assert seiten[FAIRPHONE].modell_auch == "Fairphone 6"


def test_gegenprobe_ohne_bestandseintrag_bleibt_der_katalogname(tmp_path):
    ziele = _ziele(_wurzel(tmp_path, _rueckfall(), LISTUNGEN))

    iphone = _seiten(ziele)[IPHONE]
    assert iphone.modell == "iPhone 17"
    assert iphone.modell_auch is None
    ohne = _seiten(_ziele(_wurzel(tmp_path / "x", _rueckfall(), None)))
    assert ohne[S26_PLUS].modell == "Galaxy S26 Plus"
    assert ohne[S26_PLUS].modell_auch is None


def test_kachelname_aus_einer_datei_mit_kachel_geht_dem_bestand_vor(tmp_path):
    """Der letzte Lauf, der die Kachel kannte, ist die Geschwisterdatei."""
    tag = {
        "anbieter": "1und1-2",
        "name": "1&1",
        "datum": "2026-11-20",
        "seiten": [],
        "uebersichten": [
            {
                "adresse": UEBERSICHT,
                "status": "gelesen",
                "vollstaendig": True,
                "saetze": [
                    {
                        "art": "liste",
                        "titel": "Samsung Galaxy S26+ 512 GB",
                        "url": f"{BASIS}/samsung-galaxy-s26-plus",
                    }
                ],
            }
        ],
    }
    root = _wurzel(tmp_path, _rueckfall(), LISTUNGEN)
    ordner = root / "data" / "state" / "klick"
    (ordner / "1und1-2.json").write_text(json.dumps(tag), "utf-8")

    seiten = _seiten(_ziele(root))

    assert seiten[S26_PLUS].modell == "Galaxy S26+"


def test_seitenstand_ist_das_datum_der_liste_nicht_der_stoerung(tmp_path):
    ziele = _ziele(_wurzel(tmp_path, _rueckfall(), LISTUNGEN))

    assert {z.seiten_stand["liste"] for z in ziele} == {GESTERN}
    assert all(z.seitengrund for z in ziele)


@pytest.mark.browser
@pytest.mark.parametrize(
    ("modell", "auch", "gelesen"),
    [
        ("Beispielhandy X", "Beispielhandy Y", True),
        ("Beispielhandy Y", "Beispielhandy X", True),
        ("Beispielhandy Y", "Beispielhandy Z", False),
    ],
)
def test_kanarienwert_nimmt_kachelnamen_oder_katalognamen(
    chromium, modell, auch, gelesen
):
    ohne = {"klick": "#zubehoer label:has(#ohne)", "pruefe": "#ohne", "bis": ":checked"}
    k = karte(
        knoepfe=EINSUNDEINS_KNOEPFE,
        vorbereitung=[ohne],
        kanarie=EINSUNDEINS_KANARIE,
    )
    html = seite(EINSUNDEINS_KOERPER, EINSUNDEINS_SKRIPT)

    lauf, _ = laufe(
        chromium, html, _fest_36, k, frist_ms=1000, modell=modell, modell_auch=auch
    )

    assert (lauf.status == "gelesen") is gelesen, lauf.grund
    if not gelesen:
        assert lauf.grund.startswith("Kanarienwert fehlt")
        assert lauf.ergebnisse == []


def _eintrag(**je) -> dict:
    return {
        "anbieter": "1&1",
        "laufstatus": "gelesen",
        "alter_tage": 0,
        "datum": "2026-11-22",
        "seitengrund": "42 Seiten aus den Übersichten (Übersicht … " + STOERUNG + ")",
        "seitenstand": {"liste": GESTERN, "datei": GESTERN},
        **je,
    }


def test_meldung_nennt_den_stand_der_liste_nicht_die_gestrigen_stoerungen():
    satz = erfassungsgrund(_eintrag())

    assert satz == SATZ_SEITENLISTE.format(anbieter="1&1", datum="21.11.2026")
    assert satz == "1&1: Seitenliste vom 21.11.2026"
    assert "502" not in satz and "gestört" not in satz and "Übersicht" not in satz
    assert ist_seitenliste(satz, "1&1")


def test_meldung_ohne_stand_in_alter_datei_bleibt_kurz():
    satz = erfassungsgrund(_eintrag(seitenstand=None))

    assert satz == "1&1: Seitenliste nicht von heute"
    assert ist_seitenliste(satz, "1&1")


def test_gegenprobe_kein_seitengrund_keine_meldung_und_stoerung_bleibt_stoerung():
    assert erfassungsgrund(_eintrag(seitengrund=None)) is None
    gestoert = erfassungsgrund(
        _eintrag(laufstatus="gestoert", grund="Abruf gestört (HTTP 502)")
    )
    assert gestoert == "1&1 nicht erfasst: Lesen gestört (HTTP 502, 22.11.2026)"
    assert not ist_seitenliste(gestoert, "1&1")


LISTE = SATZ_SEITENLISTE.format(anbieter="1&1", datum="21.11.2026")


TAG = "2026-11-21"


def _fest_36(frage: dict) -> dict:
    return {
        "auswahl": {"speicher": frage["speicher"], "tarif": "S", "laufzeit": 36},
        "preis": preis(frage["speicher"], "S", 36, 0.0),
    }


def _soll(*modelle: str) -> dict:
    """Die Liste des Anbieters (``geraete_soll``) mit ``modelle`` im Katalog."""
    return {
        "art": "sitemap",
        "quelle": "https://beispiel.invalid/liste",
        "gleiche_quelle_wie_sammler": False,
        "gezaehlt_um": f"{TAG}T03:00:00+00:00",
        "grund": None,
        "speicher_grund": "keine Speichergrößen",
        "funde": len(modelle),
        "modelle": [
            {
                "schluessel": m,
                "name": m,
                "url": f"https://beispiel.invalid/{m}",
                "im_katalog": True,
                "nur_paket": False,
            }
            for m in modelle
        ],
    }


def _buendel(tag: str) -> dict:
    sku = "apple-iphone-17-pro-256gb-silber"
    return {
        "id": f"buendel--1&1--{sku}--tarif-m--24m",
        "sku_id": sku,
        "anbieter": "1&1",
        "tarif_id": "tarif-m",
        "laufzeit_monate": 24,
        "abgerufen_am": tag,
    }


def _zeile_1und1(vermerk: str) -> dict:
    """Vier Soll-Modelle, die im Ist des Messtags fehlen."""
    soll = {"1&1": _soll(*(f"modell-{n}" for n in range(4)))}
    signale = Signale(erfassung={"1&1": vermerk})
    voll = baue(TAG, f"{TAG}T04:00:00+00:00", [_buendel(TAG)], soll, signale)
    return {z["name"]: z for z in voll["anbieter"]}["1&1"]


def test_lauf_datei_traegt_die_meldung_als_hinweis_nicht_als_ausfall():
    z = _zeile_1und1(LISTE)

    modelle = z["ebenen"]["modelle"]
    assert modelle["luecken_zahl"] > 0
    assert not z["ausfall"]
    assert z["seitenliste"] == f"{LISTE}, 4 Modelle heute nicht gelesen"
    gruende = {lu["grund"] for lu in modelle["luecken"]}
    assert gruende == {"heute nicht gelesen (Seitenliste vom 21.11.2026)"}
    assert z["unbenannt"] == 0


def test_gegenprobe_echte_stoerung_bleibt_ausfall_ohne_hinweis():
    stoerung = "1&1 nicht erfasst: Lesen gestört (HTTP 502, 21.11.2026)"
    z = _zeile_1und1(stoerung)

    assert z["ausfall"] == stoerung
    assert not z.get("seitenliste")
    assert {lu["grund"] for lu in z["ebenen"]["modelle"]["luecken"]} == {stoerung}


def _lauf(tag: str, vermerk: str, mit_luecke: bool) -> dict:
    modelle = ("apple-iphone-17-pro", *(("google-pixel-10",) if mit_luecke else ()))
    soll = {"1&1": _soll(*modelle)}
    signale = Signale(erfassung={"1&1": vermerk})
    voll = baue(tag, f"{tag}T04:00:00+00:00", [_buendel(tag)], soll, signale)
    return {"bilanz": {}, "vollstaendigkeit": voll}


@pytest.fixture(scope="module")
def zustand(tmp_path_factory):
    """Zwei gerenderte Seiten: mit Lücke (Hinweis) und ohne (kein Hinweis)."""
    ergebnis = {}
    for name, luecke in (("mit", True), ("ohne", False)):
        site = basis._baue(tmp_path_factory.mktemp(name))
        state = site.parent / "data" / "state"
        lauf = _lauf(SEITE_HEUTE, LISTE, luecke)
        geraete_lauf.schreibe(state, SEITE_HEUTE, lauf)
        shutil.rmtree(site)
        render_site(site, site.parent / "data" / "reports")
        html = (site / "geraete.html").read_text(encoding="utf-8")
        ergebnis[name] = BeautifulSoup(html, "html.parser").select_one(
            "#vollstaendigkeit"
        )
    return ergebnis


def test_seite_zeigt_einen_kurzen_satz_ohne_rot(zustand):
    li = zustand["mit"].select_one('li.gr-vs-z[data-anbieter="1&1"]')

    hinweis = li.select_one(".gr-vs-hinweis")
    assert hinweis is not None
    assert hinweis.get_text(strip=True) == f"{LISTE}, 1 Modell heute nicht gelesen"
    assert len(hinweis.get_text(strip=True)) < 80
    assert li.select_one(".gr-vs-ausfall") is None
    assert "nicht ganz gelesen" not in li.get_text(" ", strip=True)


def test_gegenprobe_ohne_luecke_kein_hinweis(zustand):
    li = zustand["ohne"].select_one('li.gr-vs-z[data-anbieter="1&1"]')

    assert li.select_one(".gr-vs-hinweis") is None
    assert li.select_one(".gr-vs-ausfall") is None


def test_zeilenanzeige_fuehrt_den_hinweis_getrennt_vom_ausfall():
    lauf = _lauf(SEITE_HEUTE, LISTE, True)
    z = {x["name"]: x for x in zeile_seite.zeilen(lauf, SEITE_HEUTE)["zeilen"]}["1&1"]

    assert z["ausfall"] == ""
    assert z["hinweis"] == f"{LISTE}, 1 Modell heute nicht gelesen"


def _datei(anbieter: str, datum: str, seiten: list[dict]) -> dict:
    return {
        "anbieter": anbieter,
        "name": "1&1",
        "datum": datum,
        "seiten": seiten,
        "uebersichten": [
            {"adresse": UEBERSICHT, "status": "gestoert", "grund": STOERUNG}
        ],
    }


def _wurzel_mit(tmp_path: Path, dateien: dict[str, dict]) -> Path:
    root = _wurzel(tmp_path, dateien.pop("1und1"), None)
    for name, daten in dateien.items():
        (root / "data" / "state" / "klick" / f"{name}.json").write_text(
            json.dumps(daten), "utf-8"
        )
    return root


def test_seitenstand_nennt_das_aelteste_datum_auch_der_geschwisterdatei(tmp_path):
    """Seiten aus der Datei vom 15.11. dürfen nicht „vom 21.11.“ heißen (Prüfer)."""
    root = _wurzel_mit(
        tmp_path,
        {
            "1und1": _datei("1und1", GESTERN, [_besuch(IPHONE, "iphone-17")]),
            "1und1-2": _datei(
                "1und1-2", "2026-11-15", [_besuch(FAIRPHONE, "fairphone-6")]
            ),
        },
    )

    ziele = _ziele(root)

    assert {s.geraet for z in ziele for s in z.seiten} == {IPHONE, FAIRPHONE}
    assert {z.seiten_stand["liste"] for z in ziele} == {"2026-11-15"}


def test_gegenprobe_nicht_benutzte_geschwisterdatei_macht_den_stand_nicht_aelter(
    tmp_path,
):
    """Die Seite der alten Datei steht schon in der neuen: sie wird nicht benutzt."""
    root = _wurzel_mit(
        tmp_path,
        {
            "1und1": _datei("1und1", GESTERN, [_besuch(IPHONE, "iphone-17")]),
            "1und1-2": _datei("1und1-2", "2026-11-15", [_besuch(IPHONE, "iphone-17")]),
        },
    )

    assert {z.seiten_stand["liste"] for z in _ziele(root)} == {GESTERN}


def test_uebersichtsstoerung_von_heute_wird_genannt_nicht_als_liste_vom_vortag():
    satz = erfassungsgrund(
        _eintrag(datum=GESTERN, seitenstand={"liste": GESTERN, "datei": GESTERN})
    )

    assert satz == "1&1: Übersicht heute gestört"
    assert not ist_seitenliste(satz, "1&1")


def test_gegenprobe_liste_vom_vortag_bleibt_der_stand_der_liste():
    satz = erfassungsgrund(_eintrag(datum="2026-11-22"))

    assert satz == "1&1: Seitenliste vom 21.11.2026"


def test_hinweis_zaehlt_nur_modelle_mit_dem_grund_der_seitenliste():
    soll = {"1&1": _soll(*(f"modell-{n}" for n in range(4)))}
    soll["1&1"]["modelle"][0]["im_katalog"] = False
    erfassung = {"1&1": LISTE, "1&1|modell-1": "1&1: Modell heute nicht im Angebot"}
    voll = baue(
        TAG,
        f"{TAG}T04:00:00+00:00",
        [_buendel(TAG)],
        soll,
        Signale(erfassung=erfassung),
    )
    z = {x["name"]: x for x in voll["anbieter"]}["1&1"]

    gruende = {
        lu["schluessel"]: lu["grund"] for lu in z["ebenen"]["modelle"]["luecken"]
    }
    assert z["ebenen"]["modelle"]["luecken_zahl"] == 4
    assert z["seitenliste"] == f"{LISTE}, 2 Modelle heute nicht gelesen"
    assert gruende["modell-1"] == "1&1: Modell heute nicht im Angebot"
    assert gruende["modell-2"] == "heute nicht gelesen (Seitenliste vom 21.11.2026)"


def test_gegenprobe_ohne_modell_mit_dem_grund_der_seitenliste_kein_hinweis():
    soll = {"1&1": _soll("modell-0")}
    soll["1&1"]["modelle"][0]["im_katalog"] = False
    voll = baue(
        TAG,
        f"{TAG}T04:00:00+00:00",
        [_buendel(TAG)],
        soll,
        Signale(erfassung={"1&1": LISTE}),
    )

    assert {x["name"]: x for x in voll["anbieter"]}["1&1"]["seitenliste"] == ""


def _datei_mit_vorrat(datum: str) -> dict:
    daten = _datei("1und1", datum, [_besuch(IPHONE, "iphone-17")])
    daten["uebersichten"][0]["kachelvorrat"] = {
        "datum": "2026-11-20",
        "kacheln": [
            {
                "titel": "Apple iPhone 17 256 GB",
                "speicher_gb": 256,
                "url": f"{BASIS}/iphone-17",
            }
        ],
    }
    return daten


def _satz_zur_datei(root: Path, heute: str) -> tuple[dict, str | None]:
    ziel = _ziele(root)[0]
    eintrag = {
        "anbieter": "1&1",
        "laufstatus": "gelesen",
        "alter_tage": 0,
        "datum": heute,
        "seitengrund": ziel.seitengrund,
        "seitenstand": ziel.seiten_stand,
    }
    return ziel.seiten_stand, erfassungsgrund(eintrag)


def test_heute_gestoerte_uebersicht_wird_auch_mit_altem_vorrat_genannt(tmp_path):
    """Prüfer: der Vorrat vom 20.11. darf die Störung von heute nicht grau machen."""
    root = _wurzel_mit(tmp_path, {"1und1": _datei_mit_vorrat("2026-11-22")})

    stand, satz = _satz_zur_datei(root, "2026-11-22")

    assert stand == {"liste": "2026-11-20", "datei": "2026-11-22"}
    assert satz == "1&1: Übersicht heute gestört"


def test_gegenprobe_gestoerte_uebersicht_von_gestern_mit_altem_vorrat_bleibt_grau(
    tmp_path,
):
    root = _wurzel_mit(tmp_path, {"1und1": _datei_mit_vorrat(GESTERN)})

    stand, satz = _satz_zur_datei(root, "2026-11-22")

    assert stand == {"liste": "2026-11-20", "datei": GESTERN}
    assert satz == "1&1: Seitenliste vom 20.11.2026"
