"""Das Angebot hinter der Preiszeile: Originaltarif, Vergleichsstufe, Young, Schritte.

Befund (Antonio, 23.11.2026): in Stufe L stand „Telekom MagentaMobil S · 90 GB“ (Aktion:
90 statt 30 GB) - nach Datenvolumen richtig, aber ohne zu sagen, dass „L“ unser Maßstab
ist und nicht der Name des Anbieters. Young-Angebote (Feld ``kundengruppe``) sollen als
solche kenntlich sein und nie neben den Standardtarifen verglichen werden. Wo der Link
des Anbieters die Kombination nicht vorwählt, stehen die Auswahlschritte neben dem Link.

Die Fixture rendert die Seite (``render_site``) und liest sie im echten Chromium:
Sichtbarkeit wird an der gerechneten Box gemessen, nie am Attribut. Datum und Preise
sind fest, kein Test hängt vom heutigen Tag ab.
"""

from __future__ import annotations

import contextlib
import functools
import http.server
import json
import pathlib
import socket
import threading

import pytest
import yaml
from tarifleiter_testbestand import mit_leiter

from telco_radar.analyze.geraete_pruefstatus import buendel_zaehlt, satz_zaehlt
from telco_radar.kundengruppe import KUNDENGRUPPE_YOUNG, ist_kundengruppentarif
from telco_radar.report import geraete_notbremse as notbremse
from telco_radar.report import geraete_zeilen_angebot as angebot
from telco_radar.report.geraete_tco_band import alle_karten_je_band
from telco_radar.report.html import render_site
from telco_radar.tco_model import Buendel

HEUTE = "2026-09-11"
KATALOG = {
    "geraete": [
        {
            "hersteller": "Apple",
            "modell": "iPhone 17 Pro",
            "generation": 17,
            "marktstart": "2025-09-19",
            "speicher": [256],
            "segment": "premium",
        }
    ]
}
FARBEN = {"farben": {"schwarz": ["Schwarz"]}}


def _sku(device_id, speicher):
    return f"{device_id}-{speicher}gb-schwarz"


def _listung(anbieter, device_id, speicher, preis):
    return {
        "id": f"{anbieter.lower()}--{_sku(device_id, speicher)}",
        "sku_id": _sku(device_id, speicher),
        "device_id": device_id,
        "anbieter": anbieter,
        "anbieter_typ": "netzbetreiber",
        "netz": anbieter,
        "speicher_gb": speicher,
        "farbe_roh": "Schwarz",
        "farbe_normalisiert": "schwarz",
        "zustand": "neu",
        "first_seen": "2026-08-20",
        "last_verified": HEUTE,
        "status": "aktiv",
        "missed_checks": 0,
        "preis_ohne_vertrag": preis,
        "erstpreis": preis,
        "erstpreis_art": "ohne_vertrag",
        "erstpreis_am": "2026-08-20",
        "quelle_url": f"https://example.de/{anbieter.lower()}/{device_id}",
        "abgerufen_am": HEUTE,
        "verfuegbarkeit": "lieferbar",
        "confidence": "hoch",
        "einstiege": ["https://example.de/liste"],
    }


@contextlib.contextmanager
def _server(site: pathlib.Path):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(site)
    )
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        httpd.shutdown()


DEVICE = "apple-iphone-17-pro"
MODELL = f"{DEVICE}-256"
SKU = _sku(DEVICE, 256)

_QUELLEN = {
    "anbieter": [
        {
            "name": name,
            "typ": "netzbetreiber",
            "rang": rang,
            **({"eigen": True} if name == "Vodafone" else {}),
            "methode": "ldjson",
            "basis_url": f"https://www.{name.lower()}.de",
            "einstiege": [{"url": f"https://www.{name.lower()}.de/handys"}],
        }
        for rang, name in enumerate(("Vodafone", "Telekom", "o2", "congstar", "1&1"), 1)
    ]
}

_ZEILEN = [
    ("Vodafone", "vodafone:leiter-l-mit-smartphone", "Mobil L", 85, 33.0, None, None),
    ("Telekom", "tk:s", "MagentaMobil S", 90, 30.0, None, None),
    ("Telekom", "tk:m", "MagentaMobil M", float("inf"), 30.0, None, None),
    ("Telekom", "tk:l-young", "MagentaMobil L Young", 80, 5.0, "young", None),
    ("congstar", "cs:l", "Allnet Flat L", 80, 36.0, None, None),
    ("1&1", "11:l", "1&1 All-Net-Flat L", 80, 37.0, None, None),
    ("o2", "o2:l", "O2 Mobile L", 80, 38.0, None, None),
    ("o2", "o2:l-young", "O2 Mobile L Young", 80, 6.0, "young", None),
    ("Vodafone", "vodafone:gm-young", "GigaMobil Young L", 80, 7.0, "young", None),
]
_URL = {
    "Vodafone": "https://www.vodafone.de/privat/handys/apple-iphone-17-pro.html",
    "Telekom": "https://www.telekom.de/shop/geraete/apple?tariffId=MF_1&instalmentId=24",
    "congstar": "https://www.congstar.de/geraete/apple/iphone-17-pro/",
    "1&1": "https://mobile.1und1.de/iphone-17-pro?tariffFirst=true",
    "o2": "https://www.o2online.de/shop/smartphone/iphone-17-pro?tarif=l&ratenzahlung=24",
}


def _buendel(zeile) -> dict:
    anbieter, tarif_id, tarif, _gb, rate, gruppe, _alter = zeile
    satz = {
        "id": f"buendel--{anbieter.lower()}--{SKU}--{tarif_id}--24",
        "sku_id": SKU,
        "anbieter": anbieter,
        "tarif_name": tarif,
        "tarif_id": tarif_id,
        "tarif_id_guete": "hoch",
        "tarif_monatlich": 20.0 if gruppe else 30.0,
        "tarif_bindung_monate": 24,
        "geraet_zuzahlung": 1.0,
        "geraet_monatsrate": rate,
        "laufzeit_monate": 24,
        "anschlusspreis": 0.0,
        "zustand": "neu",
        "rabatte": [],
        "quelle_url": _URL[anbieter],
        "abgerufen_am": HEUTE,
        "first_seen": HEUTE,
        "last_verified": HEUTE,
    }
    if gruppe:
        satz["kundengruppe"] = gruppe
    return satz


def _tarif(zeile) -> dict:
    anbieter, tarif_id, tarif, gb, _rate, _g, _a = zeile
    return {
        "anbieter": anbieter,
        "name": tarif,
        "tarif_id": tarif_id,
        "art": "mobilfunk",
        "grundgebuehr": 30.0,
        "laufzeit_monate": 24,
        "datenvolumen_gb": gb,
        "preisphasen": [{"von_monat": 1, "bis_monat": None, "betrag": 30.0}],
        "dokument_url": f"https://example.de/pib/{tarif_id}",
        "abgerufen_am": HEUTE,
        "confidence": {},
        "fundstellen": {},
    }


def _baue(tmp_path: pathlib.Path) -> pathlib.Path:
    root = tmp_path / "baum"
    (root / "config").mkdir(parents=True)
    for name, daten in (
        ("geraete_katalog.yaml", KATALOG),
        ("farben.yaml", FARBEN),
        ("geraete_quellen.yaml", _QUELLEN),
    ):
        (root / "config" / name).write_text(
            yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
    state = root / "data" / "state"
    state.mkdir(parents=True)
    (state / "geraete_db.json").write_text(
        json.dumps(
            {
                "updated": HEUTE,
                "anbieter": {
                    a["name"]: {"laeufe": 4, "funde_gesamt": 1}
                    for a in _QUELLEN["anbieter"]
                },
                "listungen": [_listung("Vodafone", DEVICE, 256, 1199.90)],
            }
        ),
        encoding="utf-8",
    )
    (state / "geraete_preise.jsonl").write_text("", encoding="utf-8")
    (state / "geraete_tco.json").write_text(
        json.dumps(
            {
                "updated": HEUTE,
                "buendel": [_buendel(z) for z in _ZEILEN],
                "sim_only": [],
            }
        ),
        encoding="utf-8",
    )
    tarife = mit_leiter([_tarif(z) for z in _ZEILEN])
    tarife.append(
        {
            **_tarif(("Vodafone", "vodafone:leiter-xl", "x", float("inf"), 0, 0, 0)),
            "name": "Vodafone Mobil XL mit Smartphone",
            "tarif_id": "vodafone:leiter-xl-mit-smartphone",
            "grundgebuehr": 79.93,
        }
    )
    (state / "tarife.jsonl").write_text(
        "\n".join(json.dumps(t) for t in tarife) + "\n", encoding="utf-8"
    )
    reports = root / "data" / "reports"
    reports.mkdir(parents=True)
    (reports / f"{HEUTE}.json").write_text(
        json.dumps(
            {
                "date": HEUTE,
                "language": "de",
                "briefing_md": "## Auf einen Blick\n\n- x\n",
                "stats": {},
                "regions": [],
            }
        ),
        encoding="utf-8",
    )
    (reports / f"{HEUTE}.md").write_text("# B\n", encoding="utf-8")
    site = root / "site"
    render_site(site, reports)
    return site


@pytest.fixture(scope="module")
def basis(tmp_path_factory, chromium):
    site = _baue(tmp_path_factory.mktemp("angebot"))
    with _server(site) as url:
        yield chromium, url


def _seite(basis, breite=1440, band="l"):
    browser, url = basis
    context = browser.new_context(viewport={"width": breite, "height": 900})
    s = context.new_page()
    s.goto(
        f"{url}/geraete.html?modell={MODELL}&band={band}&laufzeit=24",
        wait_until="load",
    )
    s.wait_for_timeout(300)
    return context, s


def _oeffne_belege(s) -> list:
    s.click(".gr-pb-kopf")
    s.wait_for_timeout(150)
    return s.query_selector_all(".gr-pb:not([hidden])")


def _zeile(s, anbieter: str, tarif: str):
    for z in s.query_selector_all(".gr-pb:not([hidden])"):
        if (
            z.get_attribute("data-anbieter") == anbieter
            and tarif in z.query_selector(".gr-pb-tarif").inner_text()
        ):
            return z
    raise AssertionError(f"keine Zeile {anbieter} {tarif}")


def _sichtbar(s, element) -> bool:
    return s.evaluate(
        "el => { const r = el.getBoundingClientRect(); "
        "return getComputedStyle(el).display !== 'none' "
        "&& r.width > 0 && r.height > 0; }",
        element,
    )


def _klappe_auf(s, zeile) -> str:
    zeile.query_selector(".gr-pb-zeile").click()
    s.wait_for_timeout(150)
    return zeile.query_selector(".gr-pb-inhalt").inner_text()


def test_zeile_nennt_originaltarif_mit_volumen_und_die_stufe_getrennt(basis):
    context, s = _seite(basis)
    try:
        _oeffne_belege(s)
        zeile = _zeile(s, "Telekom", "MagentaMobil S")
        text = zeile.query_selector(".gr-pb-tarif").inner_text()
        assert text.startswith("MagentaMobil S · 90 GB"), text
        chip = zeile.query_selector(".gr-ang-stufe")
        assert chip and chip.inner_text() == "Vergleichsstufe L"
        assert _sichtbar(s, chip)
        assert "Vergleichsstufe" not in text.split("·")[0]
    finally:
        context.close()


def test_aufgeklappt_steht_die_zuordnung_zur_stufe(basis):
    context, s = _seite(basis)
    try:
        _oeffne_belege(s)
        inhalt = _klappe_auf(s, _zeile(s, "Telekom", "MagentaMobil S"))
        assert "90 GB → nächstgelegene Vodafone-Stufe L (85 GB)" in inhalt, inhalt
    finally:
        context.close()


def test_unbegrenzt_wird_xl_zugeordnet():
    xl = {"label": "XL", "bereich": "unbegrenzt"}
    assert angebot.stufe_satz(float("inf"), xl) == "unbegrenzt → Vodafone-Stufe XL"


def test_die_zuordnungsregel_nennt_gleichstand_und_fehlendes_volumen():
    stufe = {"label": "L", "bereich": "85 GB"}
    assert angebot.stufe_satz(85, stufe) == "85 GB → Vodafone-Stufe L"
    assert (
        angebot.stufe_satz(90, stufe)
        == "90 GB → nächstgelegene Vodafone-Stufe L (85 GB)"
    )
    assert angebot.stufe_satz(None, stufe) == ""
    assert angebot.stufe_satz(90, None) == ""
    assert angebot.stufe_satz(85, stufe, eigen=True) == ""


def test_young_zeile_ist_gekennzeichnet_und_steht_nach_den_standardzeilen(basis):
    context, s = _seite(basis)
    try:
        _oeffne_belege(s)
        zeilen = s.query_selector_all(".gr-pb:not([hidden])")
        young = [i for i, z in enumerate(zeilen) if z.query_selector(".gr-ang-young")]
        assert len(young) == 3, "alle Young-Zeilen (Telekom, o2, Vodafone) stehen in L"
        mit_stufe = [
            i
            for i, z in enumerate(zeilen)
            if z.get_attribute("data-band") and i not in young
        ]
        assert mit_stufe and max(mit_stufe) < min(young), "Young steht nach den anderen"
        telekom = _zeile(s, "Telekom", "L Young")
        marke = telekom.query_selector(".gr-ang-young")
        assert marke.inner_text() == "Young · unter 28"
        assert _sichtbar(s, marke)
        vf = _zeile(s, "Vodafone", "Young")
        assert vf.query_selector(".gr-ang-young").inner_text() == "Young · unter 28"
        o2 = _zeile(s, "o2", "L Young")
        assert o2.query_selector(".gr-ang-young").inner_text() == "Young · unter 29"
        assert "nicht im Standardvergleich" in _klappe_auf(s, telekom)
    finally:
        context.close()


def test_young_stellt_weder_sieger_noch_delta_noch_kurve(basis):
    """Das Young-Angebot ist mit 5 € Rate das billigste der Stufe. Zählte es, stünde es
    im Satz, die Telekom-Kurve endete auf seinem Preis und Vodafone läge „über“ ihm."""
    context, s = _seite(basis)
    try:
        antwort = s.inner_text("#tafel-tco .gr-zr-antwort")
        assert "Young" not in antwort and "5,00" not in antwort, antwort
        standard = 1.0 + 24 * 30.0 + 24 * 30.0
        young = 1.0 + 24 * 20.0 + 24 * 5.0
        assert young < standard
        zahlen = s.eval_on_selector_all(
            "#tafel-tco svg.gr-zr--breit text.gr-zr-endwert",
            "e => e.map(x => x.textContent)",
        )
        text = " ".join(zahlen).replace(".", "")
        assert f"{round(young)}" not in text, (zahlen, young)
        legende = (
            s.inner_text("#tafel-tco .gr-zr-legende")
            if s.query_selector("#tafel-tco .gr-zr-legende")
            else ""
        )
        assert "Young" not in legende
    finally:
        context.close()


def test_eine_definition_young_zaehlt_nirgends():
    satz = _buendel(_ZEILEN[3])
    assert ist_kundengruppentarif("Telekom", "x", satz["kundengruppe"])
    assert ist_kundengruppentarif("Telekom", "x", " Young ")
    assert not ist_kundengruppentarif("Telekom", "x") and not ist_kundengruppentarif(
        "Telekom", "x", ""
    )
    assert not ist_kundengruppentarif("Telekom", "x", "student")
    assert not satz_zaehlt(satz, HEUTE)
    ohne = {k: v for k, v in satz.items() if k != "kundengruppe"}
    ohne["tarif_name"] = "MagentaMobil L"
    assert satz_zaehlt(ohne, HEUTE), "ohne das Feld ist es ein Standardangebot"
    assert not buendel_zaehlt("", [], HEUTE, None, "Telekom", "x", KUNDENGRUPPE_YOUNG)
    b = Buendel(**{k: v for k, v in satz.items() if k in Buendel.__dataclass_fields__})
    flags = notbremse.felder(b, HEUTE)
    assert flags["nur_kundengruppe"] and not flags["zaehlt"]
    assert not notbremse.zaehlt_am_tag(flags), "auch rückblickend nie im Vergleich"
    assert notbremse.zustand(flags)["kurz"] == "nur unter 28"
    assert notbremse.felder_aus_satz(satz, HEUTE)["nur_kundengruppe"]


def test_band_und_ansichten_nehmen_kein_young_auf():
    karte = {"belastbar": True, "naeherung": False, "gesamt": 100.0, "frisch": True}
    standard = {
        **karte,
        "anbieter": "Telekom",
        "tarif_id": "tk:s",
        "laufzeit": 24,
        "raten_laufzeit": 24,
        "leitzahl_monate": 24,
        "band": "l",
    }
    young = {**standard, "tarif_id": "tk:y", "gesamt": 10.0, "nur_kundengruppe": True}
    je_band = alle_karten_je_band(
        {"karten": [standard, young]}, {"tk:s": "l", "tk:y": "l"}
    )
    assert [k["tarif_id"] for k in je_band["l"]["Telekom"]] == ["tk:s"]


def test_vorwahl_regel_steht_einmal_mit_beleg():
    assert set(angebot.LINK_VORWAHL) >= {
        "telekom",
        "saturn/mediamarkt",
        "o2",
        "vodafone",
        "congstar",
        "1&1",
    }
    assert all(v.beleg for v in angebot.LINK_VORWAHL.values())
    voll = "https://www.telekom.de/shop?tariffId=MF_1&instalmentId=24"
    assert angebot.waehlt_vor("Telekom", url=voll) is True
    assert angebot.waehlt_vor("Telekom", url="https://t.de/x?tariffId=MF_1") is False
    saturn = "https://tarife.mediamarkt.de/x/?tfi=1&ofi=2&hwi=3"
    assert angebot.waehlt_vor("Saturn/MediaMarkt​ · Telekom-Netz", url=saturn) is True
    assert (
        angebot.waehlt_vor("Saturn/MediaMarkt​ · o2-Netz", url="https://m.de/?tfi=1")
        is False
    )
    assert angebot.waehlt_vor("Vodafone", url="https://www.vodafone.de/x.html") is False
    o2 = "https://www.o2online.de/x?tarif=l&ratenzahlung=24"
    assert angebot.waehlt_vor("o2", url=o2) is True
    assert angebot.waehlt_vor("o2", url="https://www.o2online.de/x?tarif=l") is False
    assert angebot.waehlt_vor("o2", young=True, url=o2) is False
    assert angebot.waehlt_vor("Unbekannt", url=voll) is None
    assert angebot.waehlt_vor("Telekom") is None
    assert angebot.auswahl({"anbieter": "Unbekannt", "tarif": "x"}, 256) == ("", [])


def _karte(anbieter, url, **mehr):
    return {
        "anbieter": anbieter,
        "quelle_url": url,
        "tarif": "MagentaMobil XL",
        "raten_laufzeit": 12,
        "buendel_id": "buendel--x--apple-iphone-14-128gb-schwarz--t--12",
        **mehr,
    }


def test_telekom_link_ohne_instalment_id_zeigt_schritte():
    url = "https://www.telekom.de/shop/geraet/apple?tariffId=MF_17785&categoryId=x"
    hinweis, schritte = angebot.auswahl(_karte("Telekom", url), 128)
    assert hinweis == angebot.HINWEIS_TEILWEISE
    assert "12 Raten wählen" in schritte and "Speicher 128 GB wählen" in schritte
    voll = url + "&instalmentId=12"
    assert angebot.auswahl(_karte("Telekom", voll), 128) == ("", [])


def test_saturn_link_nur_mit_tfi_zeigt_schritte():
    nur_tfi = "https://tarife.mediamarkt.de/x/?speicher=256&tfi=abc"
    voll = nur_tfi + "&ogi=1&ofi=2&hwi=3"
    anbieter = "Saturn/MediaMarkt · Vodafone-Netz"
    assert angebot.auswahl(_karte(anbieter, nur_tfi), 256)[1]
    assert angebot.auswahl(_karte(anbieter, voll), 256) == ("", [])


def test_vodafone_young_nennt_die_altersfrage_vor_der_tarifwahl():
    url = "https://www.vodafone.de/privat/handys/x.html"
    karte = _karte("Vodafone", url, nur_kundengruppe=True, tarif="GigaMobil Young L")
    hinweis, schritte = angebot.auswahl(karte, 256)
    assert hinweis == angebot.HINWEIS_NICHTS
    frage = "„Bist Du unter 28?“ mit „Ja“ beantworten"
    assert frage in schritte
    assert schritte.index("„Zur Tarifauswahl“") < schritte.index(frage)
    assert schritte.index(frage) < schritte.index("Tarif GigaMobil Young L wählen")


def test_o2_young_hinweis_nennt_was_der_link_vorwaehlt():
    url = "https://www.o2online.de/x?tarif=l&ratenzahlung=24"
    karte = _karte("o2", url, nur_kundengruppe=True, tarif="O2 Mobile L")
    hinweis, schritte = angebot.auswahl(karte, 256)
    assert hinweis == "Der Link wählt Tarif und Raten vor, nicht die Kundengruppe:"
    assert schritte[0] == "Kundengruppe „Unter 29 Jahre“ wählen"


def test_haendlerkennung_gehoert_nicht_zum_angezeigten_tarifnamen():
    assert angebot.tarif_original("Mobile Unlimited L Promo (86c594)") == (
        "Mobile Unlimited L Promo"
    )
    assert angebot.tarif_original("Mobile Unlimited L Promo") == (
        "Mobile Unlimited L Promo"
    )
    assert angebot.tarif_original("Allnet Flat (Aktion)") == "Allnet Flat (Aktion)"
    gleich = [
        {
            "anbieter": "S",
            "tarif_anzeige": "Promo",
            "raten_laufzeit": 24,
            "monatlich": m,
        }
        for m in (39.99, 49.99)
    ]
    angebot._unterscheide(gleich)
    assert [k["tarif_anzeige"] for k in gleich] == [
        "Promo · 39,99 €/Monat",
        "Promo · 49,99 €/Monat",
    ]
    allein = [{"anbieter": "S", "tarif_anzeige": "Promo", "raten_laufzeit": 24}]
    angebot._unterscheide(allein)
    assert allein[0]["tarif_anzeige"] == "Promo"


def test_young_mit_dem_namen_des_standardtarifs_hat_eine_eigene_id():
    standard = _buendel(_ZEILEN[6])
    young = {**standard, "kundengruppe": "young", "tarif_id": "o2:l-young"}
    feld = Buendel.__dataclass_fields__
    b_std = Buendel(**{k: v for k, v in standard.items() if k in feld})
    b_young = Buendel(**{k: v for k, v in young.items() if k in feld})
    assert b_std.id != b_young.id
    assert b_young.id.endswith("--o2-mobile-l-young--24m")
    assert b_std.id.endswith("--o2-mobile-l--24m")
    assert len(b_young.id.split("--")) == len(b_std.id.split("--"))


def test_ids_mit_young_im_namen_bleiben_unveraendert():
    for zeile in (_ZEILEN[3], _ZEILEN[8]):
        satz = _buendel(zeile)
        feld = Buendel.__dataclass_fields__
        b = Buendel(**{k: v for k, v in satz.items() if k in feld})
        ohne = Buendel(
            **{**{k: v for k, v in satz.items() if k in feld}, "kundengruppe": None}
        )
        assert b.id == ohne.id


@pytest.mark.parametrize(
    ("anbieter", "tarif", "erwartet"),
    [
        (
            "Vodafone",
            "Mobil L",
            [
                "Farbe Schwarz wählen",
                "Speicher 256 GB wählen",
                "Monatsrate „24 Raten“ wählen",
                "„Zur Tarifauswahl“",
                "Tarif Mobil L wählen",
            ],
        ),
        (
            "congstar",
            "Allnet Flat L",
            [
                "Farbe Schwarz wählen",
                "Speicher 256 GB wählen",
                "Zahlung „24 mtl. Zahlungen“ wählen",
                "„Wähle deinen Tarif“",
                "Tarif Allnet Flat L wählen",
            ],
        ),
        (
            "1&1",
            "1&1 All-Net-Flat L",
            [
                "Tarif 1&1 All-Net-Flat L wählen",
                "Farbe Schwarz wählen",
                "Speicher 256 GB wählen",
                "24 Monatsraten wählen",
            ],
        ),
    ],
)
def test_schritte_je_anbieter_stehen_neben_dem_link(basis, anbieter, tarif, erwartet):
    context, s = _seite(basis)
    try:
        _oeffne_belege(s)
        zeile = _zeile(s, anbieter, tarif)
        _klappe_auf(s, zeile)
        quelle = zeile.query_selector(".gr-pb-inhalt dd:has(a[href])")
        assert quelle.query_selector("a[href]"), "der Link steht in derselben Zelle"
        liste = quelle.query_selector("ol.gr-ang-schritte")
        assert liste and _sichtbar(s, liste)
        assert [li.inner_text() for li in liste.query_selector_all("li")] == erwartet
        assert "wählt nichts vor" in quelle.inner_text()
    finally:
        context.close()


def test_wo_der_link_vorwaehlt_stehen_keine_schritte_ausser_o2_young(basis):
    context, s = _seite(basis)
    try:
        _oeffne_belege(s)
        for anbieter, tarif in (("Telekom", "MagentaMobil S"), ("o2", "O2 Mobile L")):
            zeile = _zeile(s, anbieter, tarif)
            _klappe_auf(s, zeile)
            assert not zeile.query_selector("ol.gr-ang-schritte"), (anbieter, tarif)
        zeile = _zeile(s, "o2", "L Young")
        _klappe_auf(s, zeile)
        schritte = [
            li.inner_text() for li in zeile.query_selector_all(".gr-ang-schritte li")
        ]
        assert schritte == [
            "Kundengruppe „Unter 29 Jahre“ wählen",
            "Tarif O2 Mobile L Young mit 24 Raten prüfen",
        ]
    finally:
        context.close()


def test_am_telefon_bleibt_die_zeile_ohne_ueberlauf(basis):
    context, s = _seite(basis, breite=390)
    try:
        _oeffne_belege(s)
        _klappe_auf(s, _zeile(s, "Vodafone", "Mobil L"))
        zu_breit = s.evaluate(
            "() => document.documentElement.scrollWidth "
            "> document.documentElement.clientWidth"
        )
        assert not zu_breit, "kein horizontales Scrollen am Telefon"
    finally:
        context.close()


@pytest.mark.parametrize(
    ("anbieter", "kurz"),
    [
        ("Telekom", "nur unter 28"),
        ("Vodafone", "nur unter 28"),
        ("o2", "nur unter 29"),
        ("congstar", "nur für Young"),
    ],
)
def test_der_zustand_nennt_die_altersgrenze_des_anbieters(anbieter, kurz):
    satz = {**_buendel(_ZEILEN[3]), "anbieter": anbieter}
    flags = notbremse.felder_aus_satz(satz, HEUTE)
    assert notbremse.zustand(flags)["kurz"] == kurz
    if kurz != "nur für Young":
        assert kurz.split()[-1] in notbremse.zustand(flags)["satz"]


def test_young_mit_dem_namen_des_standardtarifs_ersetzt_ihn_nicht_im_angebot():
    from telco_radar.report.geraete_rechnung import (
        angebotsschluessel as angebot_schluessel,
    )

    standard = {"anbieter": "o2", "tarif": "O2 Mobile L", "raten_laufzeit": 24}
    standard["zustand"] = "neu"
    young = {**standard, "nur_kundengruppe": True}
    assert angebot_schluessel(standard) != angebot_schluessel(young)
    assert angebot_schluessel(standard) == angebot_schluessel(dict(standard))
