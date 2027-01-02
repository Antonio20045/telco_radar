"""Eine Telekom-Seite, die ihre Raten verschweigt, ist kein Wegfall.

Am 01.01.2027 nannten 466 von 495 Tarifseiten nur die Vollzahlung; die
Tabelle fiel von 1.841 auf 580 Zeilen. Zu Recht ohne Raten ist eine Seite
nur, wenn Gerätepreis minus Tarifrabatt unter 60 € liegt. Die Seiten hier
sind Auszüge echter Antworten vom 01.01.2027.
"""

from __future__ import annotations

import csv
import json
import sys
import time
import types

import pytest

from telco_radar.preise import lesen, telekom, telekom_browser
from telco_radar.preise.abgleich import weiterfuehren

HEUTE = telekom.HEUTE

RATEN_IPHONE_17 = {
    # Stufe: (Anzahlung, Rate, Gesamtpreis, installmentId)
    "12": (99, 71.5, "957\u00a0€", "RTK-9590-12-3"),
    "24": (99, 35.5, "951\u00a0€", "RTK-9590-24-2"),
    "36": (99, 23.5, "945\u00a0€", "RTK-9590-36-1"),
}
RATEN_T_PHONE_3 = {"6": (1, 8, "49\u00a0€", "RTK-490-6-1")}


def _html(
    preis,
    rabatt,
    raten,
    tarif_id="MF_17791",
    tarif_name="MagentaMobil M",
    monatlich=49.95,
):
    euro = float(preis.split()[0].replace(".", "")) if preis else 0.0
    posten = {
        "0": [
            {
                "basePrice": preis,
                "upfrontPrice": 0,
                "recurringPrice": 0,
                "installmentId": "oneTime",
            }
        ]
    }
    summen = [
        {
            "id": "MF_O-1768162-99936805-Price",
            "priceType": "upfrontPrice",
            "actualValue": euro + 39.95,
            "groups": ["device"],
        },
        {
            "id": f"{tarif_id}-MRC-Price",
            "priceType": "recurringFee",
            "actualValue": monatlich,
            "discountedValue": monatlich,
            "groups": ["tariff"],
            "discounts": [],
            "recurringChargeOccurrence": -1,
        },
        {
            "id": f"{tarif_id}-OTC-Price",
            "priceType": "activationFee",
            "actualValue": 39.95,
            "groups": ["tariff"],
        },
    ]
    for stufe, (anzahlung, rate, gesamt, plan) in raten.items():
        posten[stufe] = [
            {
                "basePrice": gesamt,
                "upfrontPrice": anzahlung,
                "recurringPrice": rate,
                "installmentId": plan,
            }
        ]
        summen += [
            {
                "id": f"{plan}_upfront",
                "priceType": "upfrontPrice",
                "actualValue": anzahlung + 39.95,
                "groups": ["device"],
            },
            {
                "id": f"{plan}_recurring",
                "priceType": "recurringFee",
                "discountedValue": round(rate + monatlich, 2),
                "groups": ["device", "tariff"],
                "discounts": [],
            },
        ]
    staat = {
        "productDetailed": {
            "installmentConfiguratorItems": posten,
            "selectedAttributes": [
                {"name": "storage", "label": "256 GB"},
                {"name": "colour", "label": "Lavendel"},
            ],
            "productDetailsData": {
                "contextBar": {"selectedTariff": {"id": tarif_id, "name": tarif_name}},
                # Ohne Tarifrabatt steht hier auf der echten Seite null
                # (T Phone 3, MagentaMobil S).
                "tariff": {
                    "additionalVariantDetails": None
                    if rabatt is None
                    else {
                        "discount": rabatt,
                        "isEligibleForDiscount": True,
                        "name": "tariffBasedDeviceDiscount",
                    }
                },
                "totalPrices": summen,
            },
        }
    }
    return (
        "<html><script>window.__INITIAL_STATE__ = "
        + json.dumps(staat)
        + ";</script></html>"
    )


VOLL = ("1.099\u00a0€", 100, RATEN_IPHONE_17)
OHNE_RATEN = ("1.099\u00a0€", 100, {})


@pytest.mark.parametrize(
    "preis, rabatt, raten, erwartet",
    [
        pytest.param(*OHNE_RATEN, "unvollständig", id="iPhone 17 ohne Raten"),
        pytest.param(
            "149\u00a0€",
            None,
            {},
            "unvollständig",
            id="T Phone 3 mit S, kein Tarifrabatt",
        ),
        pytest.param("160\u00a0€", 100, {}, "unvollständig", id="60 € Rest"),
        pytest.param("", None, {}, "unvollständig", id="gar kein Preis"),
        pytest.param("159\u00a0€", 100, {}, ["12", "24", "36"], id="59 € Rest"),
        pytest.param(
            "149\u00a0€",
            100,
            RATEN_T_PHONE_3,
            ["12", "24", "36"],
            id="T Phone 3 mit M, nur 6 Monate",
        ),
        pytest.param("309\u00a0€", 300, {}, ["12", "24", "36"], id="moto g37 mit XL"),
        pytest.param(
            "239\u00a0€", 300, {}, ["12", "24", "36"], id="Rabatt höher als Gerätepreis"
        ),
        pytest.param(
            "1.099\u00a0€",
            100,
            {s: RATEN_IPHONE_17[s] for s in ("12", "24")},
            ["36"],
            id="nur eine Stufe fehlt",
        ),
    ],
)
def test_ohne_raten_ist_eine_seite_nur_bei_kleinem_rest_vollstaendig(
    preis, rabatt, raten, erwartet
):
    lauf = lesen.Lauf()
    geraet = telekom.Geraet("Gerät", "geraet", "https://example.invalid/")
    try:
        telekom.lies_seite(
            _html(preis, rabatt, raten),
            geraet.url,
            geraet,
            telekom.Tarif("MagentaMobil M", "MF_17791"),
            lauf,
        )
        ergebnis = [
            str(a["laufzeit_monate"])
            for a in lauf.ausgaenge
            if a["ausgang"] == "kein_angebot"
        ]
    except telekom.UnvollstaendigeSeite:
        ergebnis = "unvollständig"
    assert ergebnis == erwartet


# ----------------------------------------------------------------------
# Ganzer Lauf: nur der Browser und die Geräteliste sind nachgebaut
# ----------------------------------------------------------------------


def _antwort(status, text="", **kopf):
    return types.SimpleNamespace(
        status=status,
        headers=kopf,
        body=text.encode,
        frame="Hauptfenster",
        request=types.SimpleNamespace(is_navigation_request=lambda: True),
    )


def _verschwunden():
    raise RuntimeError("Response body is not available: navigated away")


FREMDER_TARIF = "die Seite nennt einen anderen Tarif als den gewählten"


class _Browser:
    """Steht für Playwright, Browser und Seite zugleich.

    Mit `prueft` bringt jeder Abruf erst eine Prüfung (202), nach der sich die
    Seite selbst neu lädt."""

    main_frame = "Hauptfenster"

    def __init__(self, modelle, gesamt, antworten, prueft=False):
        self.prueft, self.melde, self.danach = prueft, {}, None
        self.modelle, self.gesamt = modelle, gesamt
        self.antworten, self.adressen = antworten, []
        self.chromium = self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def launch(self, **_):
        return self

    def new_page(self, user_agent, **_):
        assert user_agent.startswith("TelcoRadar"), "gibt sich als jemand anderes aus"
        return self

    def route(self, *_):
        pass

    def on(self, ereignis, melde):
        self.melde[ereignis] = melde

    def remove_listener(self, ereignis, _):
        del self.melde[ereignis]

    def wait_for_timeout(self, _):
        if self.danach:
            self.melde["response"](self.danach)
            self.danach = None

    def evaluate(self, _, abfrage):
        """Die Geräteliste, zwei Geräte je Seite."""
        ab = abfrage["abfrage"]["page"] * 2
        daten = [
            {
                "name": m,
                "brandSlug": "apple",
                "productSlug": m.lower().replace(" ", "-"),
            }
            for m in self.modelle[ab : ab + 2]
        ]
        return {
            "status": 200,
            "kopfzeilen": {},
            "text": json.dumps({"resultCount": self.gesamt, "data": daten}),
        }

    def goto(self, url, **_):
        antwort = self._seite(url)
        if self.prueft:
            self.danach, antwort = antwort, _antwort(202)
            antwort.body = _verschwunden
        self.melde["response"](antwort)

    def _seite(self, url):
        if "tariffId=" not in url:
            return _antwort(200)
        self.adressen.append(url)
        tarif_id = url.split("tariffId=")[1].split("&")[0]
        nr = self.adressen.count(url) - 1
        inhalt = self.antworten[min(nr, len(self.antworten) - 1)]
        if isinstance(inhalt, types.SimpleNamespace):
            return inhalt
        if inhalt == FREMDER_TARIF:
            inhalt, tarif_id = VOLL, "MF_1"
        return _antwort(
            200, _html(*inhalt, tarif_id=tarif_id, tarif_name=f"Tarif {tarif_id}")
        )


@pytest.fixture
def lies(tmp_path, monkeypatch):
    """Der echte Leser; er schreibt in einen Wegwerfordner und wartet nicht."""
    monkeypatch.setattr(lesen, "TEILE", tmp_path)
    monkeypatch.setattr(time, "sleep", lambda sekunden: None)

    def lauf(modelle, antworten, gesamt=None, prueft=False):
        browser = _Browser(modelle, gesamt or len(modelle), antworten, prueft)
        monkeypatch.setitem(
            sys.modules,
            "playwright.sync_api",
            types.SimpleNamespace(sync_playwright=lambda: browser),
        )
        assert telekom_browser.main() == 0
        with open(tmp_path / "telekom.csv", newline="", encoding="utf-8") as f:
            zeilen = list(csv.DictReader(f))
        bericht = json.loads((tmp_path / "telekom.json").read_text(encoding="utf-8"))
        return zeilen, bericht, browser.adressen

    return lauf


TARIFE = 9  # fünf für alle, vier für junge Kunden


@pytest.mark.parametrize(
    "zuerst",
    [
        pytest.param(OHNE_RATEN, id="Seite ohne Raten"),
        pytest.param(_antwort(503), id="Serverfehler"),
    ],
)
def test_ein_zweiter_versuch_liefert_alle_zeilen(lies, zuerst):
    zeilen, bericht, _ = lies(["Apple iPhone 17"], [zuerst, VOLL])
    je_tarif = {}
    for z in zeilen:
        je_tarif.setdefault(z["tarif_id"], []).append(z["laufzeit_monate"])
    assert len(je_tarif) == TARIFE, je_tarif
    assert all(sorted(v) == ["", "12", "24", "36"] for v in je_tarif.values()), je_tarif
    assert bericht["ausgaenge"] == []


@pytest.mark.parametrize(
    "abwehr",
    [_antwort(202), _antwort(403), _antwort(503, **{"cf-mitigated": "challenge"})],
)
def test_wehrt_der_shop_ab_wird_keine_seite_ein_zweites_mal_geladen(lies, abwehr):
    zeilen, bericht, adressen = lies(["Apple iPhone 17"], [abwehr, VOLL])
    assert zeilen == []
    assert len(adressen) == len(set(adressen))
    assert {a["ausgang"] for a in bericht["ausgaenge"]} == {"blockiert"}


def test_der_preis_eines_anderen_tarifs_wird_nicht_uebernommen(lies):
    zeilen, bericht, _ = lies(["Apple iPhone 17"], [FREMDER_TARIF])
    assert zeilen == []
    # Auch kein Wegfall: über den gewählten Tarif sagt die Seite nichts.
    assert {a["ausgang"] for a in bericht["ausgaenge"]} == {"keine_zeilen"}


def test_dauerhaft_unvollstaendig_ist_kein_wegfall_und_zaehlt_nicht(lies):
    zeilen, bericht, adressen = lies(["Apple iPhone 17"], [OHNE_RATEN])
    assert zeilen == []
    assert len(bericht["ausgaenge"]) == TARIFE, bericht["ausgaenge"]
    assert {a["ausgang"] for a in bericht["ausgaenge"]} == {"keine_zeilen"}
    assert max(adressen.count(a) for a in adressen) == 3


def test_nach_fuenf_unvollstaendigen_seiten_wird_nur_noch_einmal_geladen(lies):
    _, bericht, adressen = lies(
        ["Apple iPhone 17", "Apple iPhone 17 Pro"], [OHNE_RATEN]
    )
    versuche = [adressen.count(a) for a in dict.fromkeys(adressen)]
    assert versuche == [3] * 5 + [1] * (2 * TARIFE - 5)
    assert {a["ausgang"] for a in bericht["ausgaenge"]} == {"keine_zeilen"}


@pytest.mark.parametrize(
    "shop_nennt, bleibt",
    [
        pytest.param(2, 36, id="Liste unvollständig"),
        pytest.param(1, 0, id="Gerät nicht mehr im Shop"),
    ],
)
def test_fehlt_ein_geraet_in_der_liste_entscheidet_die_zahl_des_shops(
    lies, shop_nennt, bleibt
):
    beide = ["Apple iPhone 17", "Apple iPhone 17 Pro"]
    gestern = [z | {"abgerufen_am": "2026-12-31"} for z in lies(beide, [VOLL])[0]]
    heute, bericht, _ = lies(beide[:1], [VOLL], gesamt=shop_nennt)
    alte, _ = weiterfuehren(gestern, heute, bericht, "2027-01-01")
    assert [z["geraet"] for z in alte] == [beide[1]] * bleibt


def test_die_liste_wird_bis_zum_letzten_geraet_gelesen(lies):
    modelle = [f"Apple iPhone {n}" for n in range(5)]
    zeilen, bericht, _ = lies(modelle, [VOLL])
    assert {z["geraet"] for z in zeilen} == set(modelle)
    assert bericht["modelle_soll"] == bericht["modelle_gelesen"] == 5


def test_widerspricht_ein_preis_der_summe_des_shops_gibt_es_keine_zeile(lies):
    raten = RATEN_IPHONE_17 | {"24": (99, 30.0, "951\u00a0€", "RTK-9590-24-2")}
    zeilen, bericht, _ = lies(["Apple iPhone 17"], [("1.099\u00a0€", 100, raten)])
    assert {z["laufzeit_monate"] for z in zeilen} == {"", "12", "36"}
    assert {(a["ausgang"], a["laufzeit_monate"]) for a in bericht["ausgaenge"]} == {
        ("keine_zeilen", 24)
    }


def test_nach_der_pruefung_im_browser_zaehlt_die_neu_geladene_seite(lies):
    """So antwortet die Telekom den Rechnern von GitHub (02.01.2027)."""
    zeilen, bericht, adressen = lies(["Apple iPhone 17"], [VOLL], prueft=True)
    assert len(zeilen) == 4 * TARIFE
    assert bericht["ausgaenge"] == []
    assert len(adressen) == TARIFE


def test_laedt_sich_die_seite_beim_lesen_neu_folgt_ein_zweiter_versuch(lies):
    weg = _antwort(200)
    weg.body = _verschwunden
    zeilen, bericht, _ = lies(["Apple iPhone 17"], [weg, VOLL])
    assert len(zeilen) == 4 * TARIFE
    assert bericht["ausgaenge"] == []
