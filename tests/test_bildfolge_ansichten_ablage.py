"""Ansichten je Position: gemeinsame Streifen im Ansichts-Bogen (23.11.2026).

Befund am 23.11.2026: Vodafone 0 von 576 und 1&1 0 von 980 Preiszeilen hatten einen
vollständigen Beleg (Gerät, Speicher, Tarif, Raten, Preis). Jetzt nimmt der Klick-Lauf
Produktseite und Tarifauswahl auf. Gleiche Bilder (die Produktseite einer Startseite
gilt für alle Tarife) liegen nur einmal als Streifen im Bogen ``…__bogen-ansicht__…``
des Paares; welche Position welchen Streifen nutzt, steht im Klick-Ergebnis
(``bildfolge[i].ansicht``). Ein Upload je Bogen statt je Bild (Ratenlimit des Tokens).
Das Manifest ordnet jeder Position ihre Streifen zu, die Quote zählt sie als
vollständig. Feste Daten, ohne Netz und ohne Uhr.
"""

from __future__ import annotations

import hashlib

import pytest
from beleg_attrappe import AttrappeReleases
from test_belege_je_zeile_ablage import GERAET, HEUTE, beleg

from telco_radar.beleg_ansichten import ANSICHT
from telco_radar.beleg_archiv import lies_releases
from telco_radar.beleg_bildfolge import fremd_zur_kennung
from telco_radar.beleg_bildfolge import normalisiere as normalisiere_bildfolge
from telco_radar.beleg_folgen import Folgeninfo
from telco_radar.beleg_manifest import baue_manifest
from telco_radar.beleg_regeln import (
    KENNUNG_ANSICHT,
    bogen_dateiname,
    datum_der_datei,
    zerlege_bogenname,
)
from telco_radar.report.geraete_zeilenbelege import SCHRITT_ZEIGT, klick_zeigt

PAAR = f"{GERAET}-256__vodafone__{HEUTE.isoformat()}"
TAG = f"belege-{HEUTE.isoformat()}"
SCHRITTE = ("geraet_speicher", "tarif", "laufzeit")


def kurz(n: int) -> str:
    return beleg(n)[:12]


def ident(text: str) -> str:
    """Die Kennung einer Ansicht (zwölf Hex-Zeichen)."""
    return hashlib.sha256(text.encode()).hexdigest()[:12]


GERAET_A, LAUFZEIT_L = ident("geraet"), ident("laufzeit")
TARIF_1, TARIF_2 = ident("tarif1"), ident("tarif2")


def bogen(schritt: str | None, *kennungen: str, breite=556, hoehe=230, paar=PAAR):
    """Name eines Bogens wörtlich nach dem Schema im Kopf von ``beleg_regeln``."""
    kopf = "bogen" if schritt is None else f"bogen-{schritt}"
    if schritt == ANSICHT:
        kennungen = tuple(k[:KENNUNG_ANSICHT] for k in kennungen)
    return f"{paar}__{kopf}__{breite:04x}{hoehe:03x}{''.join(kennungen)}.webp"


def folgen(*positionen: tuple[int, dict[str, str]]) -> dict[str, Folgeninfo]:
    """Das Klick-Ergebnis: Position (16 Zeichen) -> Kennungen ihrer Bilder."""
    return {beleg(n)[:16]: Folgeninfo(ansichten=a) for n, a in positionen}


ZWEI = folgen(
    (1, {"geraet_speicher": GERAET_A, "tarif": TARIF_1, "laufzeit": LAUFZEIT_L}),
    (2, {"geraet_speicher": GERAET_A, "tarif": TARIF_2, "laufzeit": LAUFZEIT_L}),
)
ZWEI_STREIFEN = (GERAET_A, TARIF_1, TARIF_2, LAUFZEIT_L)


def test_der_name_eines_bogens_traegt_seinen_schritt():
    ids = [ident("eins"), ident("zwei")]
    preis = bogen_dateiname(f"{GERAET}-256", "vodafone", HEUTE, 556, 230, ids)
    kurze = [i[:KENNUNG_ANSICHT] for i in ids]
    ansicht = bogen_dateiname(
        f"{GERAET}-256", "vodafone", HEUTE, 556, 230, kurze, ANSICHT
    )
    assert preis == bogen(None, *ids), "der Preisbogen behält seinen Namen"
    assert ansicht == bogen("ansicht", *ids), "Ansichten tragen kürzere Kennungen"
    assert len(ansicht) < len(preis)
    assert zerlege_bogenname(preis).schritt == "preis"
    gelesen = zerlege_bogenname(ansicht)
    assert (gelesen.schritt, gelesen.kennungen) == (ANSICHT, tuple(kurze))
    assert datum_der_datei(ansicht) == HEUTE, "das Datum gilt auch für Ansichten"
    with pytest.raises(ValueError, match="schritt"):
        bogen_dateiname(f"{GERAET}-256", "vodafone", HEUTE, 556, 230, ids, "Tarif!")
    with pytest.raises(ValueError, match="Kennung"):
        bogen_dateiname(f"{GERAET}-256", "vodafone", HEUTE, 556, 230, ids, ANSICHT)


def _position(manifest: dict, nummer: int) -> dict:
    (eintrag,) = [b for b in manifest["belege"] if b["kennung"] == kurz(nummer)]
    return eintrag


def _zeigt(eintrag: dict) -> list[str]:
    folge = normalisiere_bildfolge(eintrag["bildfolge"], eintrag["bildfolge_fehlt"])
    return klick_zeigt(folge)


def _manifest(namen, info=ZWEI):
    return baue_manifest({TAG: namen}, HEUTE, info)


def test_jede_position_hat_alle_vier_ansichten_und_zaehlt_als_vollstaendig():
    """Vorher: nur der Preisstreifen, ``vollstaendig`` nie wahr (0 von 576). Die
    Produktseite und die Ratenwahl sind EIN Streifen für beide Positionen."""
    namen = [bogen(None, kurz(1), kurz(2)), bogen(ANSICHT, *ZWEI_STREIFEN)]
    manifest = _manifest(namen)
    assert manifest["fremd"] == 0
    eins, zwei = _position(manifest, 1), _position(manifest, 2)
    for eintrag in (eins, zwei):
        assert [s["schritt"] for s in eintrag["bildfolge"]] == [*SCHRITTE, "preis"]
        assert eintrag["bildfolge_fehlt"] == []
        assert _zeigt(eintrag) == list(SCHRITT_ZEIGT.values())
    y = {
        n: {s["schritt"]: s["ausschnitt"]["y"] for s in e["bildfolge"]}
        for n, e in ((1, eins), (2, zwei))
    }
    assert y[1]["geraet_speicher"] == y[2]["geraet_speicher"] == 0
    assert y[1]["laufzeit"] == y[2]["laufzeit"] == 3 * 230
    assert y[1]["tarif"] == 230 and y[2]["tarif"] == 2 * 230


def test_fehlt_der_streifen_im_release_ist_der_beleg_nicht_vollstaendig():
    """Gegenprobe: ohne den Streifen der Ratenwahl bleibt die Lücke benannt."""
    namen = [bogen(None, kurz(1)), bogen(ANSICHT, GERAET_A, TARIF_1)]
    eintrag = _position(_manifest(namen), 1)
    assert [s["schritt"] for s in eintrag["bildfolge"]] == [
        "geraet_speicher",
        "tarif",
        "preis",
    ]
    assert eintrag["bildfolge_fehlt"] == ["laufzeit: Bild nicht veröffentlicht"]
    assert len(_zeigt(eintrag)) == 3 != len(SCHRITT_ZEIGT)


def test_ohne_klick_ergebnis_gibt_es_keine_ansicht_aber_den_preisstreifen():
    """Die Zuordnung steht nur im Ergebnis: ohne sie wird nichts geraten."""
    namen = [bogen(None, kurz(1)), bogen(ANSICHT, *ZWEI_STREIFEN)]
    eintrag = _position(_manifest(namen, {}), 1)
    assert "bildfolge" not in eintrag and eintrag["ausschnitt"]["y"] == 0


def test_ein_streifen_gilt_nie_fuer_eine_position_eines_anderen_paares():
    """Gegenprobe zur Fremdzuordnung: das Ergebnis nennt die Kennung, aber der Bogen mit
    dem Streifen gehört einem anderen Gerät; die Position bekommt ihn nicht."""
    fremd = f"{GERAET}-512__vodafone__{HEUTE.isoformat()}"
    namen = [
        bogen(None, kurz(1)),
        bogen(ANSICHT, *ZWEI_STREIFEN, paar=fremd),
        bogen(None, kurz(9), paar=fremd),
    ]
    eintrag = _position(_manifest(namen), 1)
    assert "bildfolge" not in eintrag


def test_ein_geteilter_streifen_gilt_nur_an_seiner_stelle_im_ansichtsbogen():
    url = f"https://github.com/Antonio20045/telco_radar/releases/download/{TAG}/"
    namen = [bogen(None, kurz(1), kurz(2)), bogen(ANSICHT, *ZWEI_STREIFEN)]
    eintrag = _position(_manifest(namen), 2)
    folge = normalisiere_bildfolge(eintrag["bildfolge"], eintrag["bildfolge_fehlt"])
    assert (
        fremd_zur_kennung(eintrag["url"], folge, beleg(2), eintrag["ausschnitt"]) == ""
    )
    falsch = [
        {**s, "ansicht": ident("fremd")} if s["schritt"] == "tarif" else s
        for s in folge
    ]
    assert "nennt die Messung" in fremd_zur_kennung(
        eintrag["url"], falsch, beleg(2), eintrag["ausschnitt"]
    )
    verschoben = [
        {**s, "ausschnitt": {**s["ausschnitt"], "y": 0}}
        if s["schritt"] == "tarif"
        else s
        for s in folge
    ]
    assert "gehört nicht" in fremd_zur_kennung(
        eintrag["url"], verschoben, beleg(2), eintrag["ausschnitt"]
    )
    als_preis = [
        {**s, "url": url + namen[0]} if s["schritt"] == "tarif" else s for s in folge
    ]
    assert "gehört zum Schritt preis" in fremd_zur_kennung(
        eintrag["url"], als_preis, beleg(2), eintrag["ausschnitt"]
    )


def test_das_lesen_nach_namen_findet_auch_den_ansichtsbogen():
    """Seit dem Belegarchiv liest ``beleg_archiv.lies_releases`` die Releases nach
    berechneten Namen, nie die Liste aller; der Ansichtsbogen liegt im Tages-Release
    und kommt mit, das Manifest ordnet seine Streifen der Position zu."""
    namen = [bogen(None, kurz(1), kurz(2)), bogen(ANSICHT, *ZWEI_STREIFEN)]
    gelesen, _, ungelesen = lies_releases(
        AttrappeReleases({TAG: namen}), HEUTE, archiviert=set()
    )
    assert sorted(gelesen[TAG]) == sorted(namen) and ungelesen >= 0
    eintrag = _position(baue_manifest(gelesen, HEUTE, ZWEI), 1)
    assert len(_zeigt(eintrag)) == len(SCHRITT_ZEIGT)
