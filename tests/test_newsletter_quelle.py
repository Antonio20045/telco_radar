"""Bericht und Promo-Aktionen werden zu Eintraegen derselben Form."""

import json
from pathlib import Path

import pytest

from telco_radar.newsletter.config import lade_katalog
from telco_radar.newsletter.filters import Filtersatz
from telco_radar.newsletter.quelle import aus_bericht, aus_promo

WURZEL = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def katalog():
    return lade_katalog(WURZEL)


BERICHT = {
    "date": "2026-08-11",
    "regions": {
        "Europa": {
            "highlights": [
                {
                    "headline": "Telekom senkt Preise",
                    "title": "Telekom cuts",
                    "summary": "Die Telekom senkt die Preise um zehn Prozent.",
                    "url": "https://x.test/1",
                    "operator": "Deutsche Telekom",
                    "category": "Tarif/Pricing",
                    "relevance": 3,
                    "ctm_bezug": 3,
                    "source": "Fachpresse",
                    "date": "2026-08-10",
                }
            ]
        },
        "Afrika & Naher Osten": {
            "highlights": [
                {
                    "headline": "MTN baut aus",
                    "summary": "Neue Standorte.",
                    "url": "https://x.test/2",
                    "operator": "kein spezifischer Betreiber",
                    "category": "Netz/Technologie",
                    "relevance": 2,
                    "ctm_bezug": 1,
                    "source": "Fachpresse",
                }
            ]
        },
        "KI-Anbieter": {
            "highlights": [
                {
                    "headline": "Nvidia liefert",
                    "summary": "Neue Chips.",
                    "url": "https://x.test/3",
                    "category": "Sonstiges",
                    "relevance": 2,
                    "ctm_bezug": 1,
                    "source": "Fachpresse",
                }
            ]
        },
    },
}


def test_aus_bericht_uebersetzt_regionen_in_schluessel():
    eintraege = aus_bericht(BERICHT)
    nach_region = {e.titel: e.region for e in eintraege}
    assert nach_region["Telekom senkt Preise"] == "europa"
    assert nach_region["MTN baut aus"] == "afrika-naher-osten"
    assert nach_region["Nvidia liefert"] == "global"


def test_aus_bericht_wirft_die_betreiber_platzhalter_weg():
    """ "kein spezifischer Betreiber" ist als Absender keine Angabe, sondern
    eine Ausrede - dieselbe Regel wie in `_flatten`."""
    nach_titel = {e.titel: e for e in aus_bericht(BERICHT)}
    assert nach_titel["MTN baut aus"].betreiber == ""
    assert nach_titel["Telekom senkt Preise"].betreiber == "Deutsche Telekom"


def test_aus_bericht_gewichtet_wie_die_startseite():
    """Die CTM-Stufe VOR der Prioritaet. Eine Rangfolge, die in der Mail
    anders ausfaellt als auf der Seite, ist eine zweite Wahrheit."""
    nach_titel = {e.titel: e for e in aus_bericht(BERICHT)}
    assert (
        nach_titel["Telekom senkt Preise"].gewicht > nach_titel["MTN baut aus"].gewicht
    )


def test_aus_bericht_nimmt_die_id_aus_der_url():
    """Nicht aus dem Titel: Ueberschriften werden umgeschrieben, Adressen
    nicht - dieselbe Lehre wie im Ereignis-Gedaechtnis und im Geraetekatalog."""
    eins = aus_bericht(BERICHT)[0]
    anders = json.loads(json.dumps(BERICHT))
    for region in anders["regions"].values():
        for h in region["highlights"]:
            h["headline"] = h["headline"].upper() + " (aktualisiert)"
    assert aus_bericht(anders)[0].id == eins.id


def test_aus_bericht_uebernimmt_text_woertlich():
    """Hier entsteht kein Text. Das ist die Bedingung dafuer, dass der
    Renderer-Test in N3 jeden Block im Quell-JSON wiederfindet."""
    eintrag = [e for e in aus_bericht(BERICHT) if e.titel.startswith("Telekom")][0]
    assert eintrag.text == "Die Telekom senkt die Preise um zehn Prozent."


PROMO = [
    {
        "id": "p1",
        "brand": "1&1 Mobilfunk",
        "headline": "Sommer-Special",
        "description": "Preisvorteil für Handyverträge.",
        "status": "aktiv",
        "url": "https://1und1.test/a",
        "score": 60,
        "last_verified": "2026-08-11",
    },
    {
        "id": "p2",
        "brand": "otelo",
        "headline": "Alter Deal",
        "status": "ausgelaufen",
        "url": "https://otelo.test/b",
        "score": 90,
    },
]


def test_aus_promo_haelt_ausgelaufene_aktionen_heraus():
    """Eine Mail, die auf ein abgelaufenes Angebot zeigt, ist schlechter als
    eine ohne diesen Eintrag."""
    eintraege = aus_promo(PROMO)
    assert [e.titel for e in eintraege] == ["Sommer-Special"]
    assert len(aus_promo(PROMO, nur_aktiv=False)) == 2


def test_promo_aktionen_tragen_region_und_ressort():
    """Ohne Region waere jede Aktion fuer jeden Regionsfilter unsichtbar -
    also fuer jeden, der Europa gewaehlt hat."""
    eintrag = aus_promo(PROMO)[0]
    assert eintrag.region == "europa"
    assert eintrag.ressort == "tarife"
    assert eintrag.bereich == "promo"


def test_promo_und_meldungen_stehen_auf_einer_gewichtsskala():
    """Der Promo-Score reicht bis 100, das Meldungsgewicht bis 35. Ungeteilt
    verdraengt jede mittelmaessige Aktion jede Meldung."""
    aktion = aus_promo(PROMO)[0]
    beste_meldung = max(aus_bericht(BERICHT), key=lambda e: e.gewicht)
    assert aktion.gewicht <= beste_meldung.gewicht * 2


def test_beide_quellen_lassen_sich_gemeinsam_filtern(katalog):
    """Der Punkt der ganzen Uebersetzung: EIN Filtersatz ueber beide
    Bereiche."""
    from telco_radar.newsletter.filters import waehle

    alle = aus_bericht(BERICHT) + aus_promo(PROMO)
    nur_promo = waehle(alle, Filtersatz(bereiche=("promo",)), katalog)
    assert {t.eintrag.bereich for t in nur_promo} == {"promo"}
    nur_markt = waehle(alle, Filtersatz(bereiche=("marktrecherche",)), katalog)
    assert {t.eintrag.bereich for t in nur_markt} == {"marktrecherche"}
    assert len(waehle(alle, Filtersatz(), katalog)) == 4


def test_die_ids_der_beiden_quellen_kollidieren_nicht():
    ids = {e.id for e in aus_bericht(BERICHT)} | {e.id for e in aus_promo(PROMO)}
    assert len(ids) == 4
    assert all(i.startswith(("markt:", "promo:")) for i in ids)
