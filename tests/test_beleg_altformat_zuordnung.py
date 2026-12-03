"""Bögen im Format von #231 neben dem Ansichtsbogen (PR #232, Prüfer-Befund).

#231 lud Ansichten als ``…__bogen-<schritt>__<12 Zeichen je Position>`` hoch, ein Bogen
je Schritt, ein Streifen je Position. Solche Bögen liegen im Release und bleiben im
Archiv (nichts wird gelöscht): das Manifest ordnet sie der Position weiter zu, ohne dass
das Klick-Ergebnis eine Kennung nennt. Feste Daten, ohne Netz und ohne Uhr.
"""

from __future__ import annotations

from test_belege_je_zeile_ablage import HEUTE, beleg

from telco_radar.beleg_bildfolge import fremd_zur_kennung, normalisiere
from telco_radar.beleg_folgen import Folgeninfo
from telco_radar.beleg_manifest import baue_manifest

PAAR = f"apple-iphone-17-256__vodafone__{HEUTE.isoformat()}"
TAG = f"belege-{HEUTE.isoformat()}"
TEXTE = {"geraet_speicher": "G", "tarif": "T", "laufzeit": "L", "preis": "P"}


def _bogen(kopf: str, *kennungen: str) -> str:
    return f"{PAAR}__{kopf}__{556:04x}{230:03x}{''.join(kennungen)}.webp"


def _eintrag(namen, nummer, info):
    manifest = baue_manifest({TAG: namen}, HEUTE, info)
    (eintrag,) = [b for b in manifest["belege"] if b["kennung"] == beleg(nummer)[:12]]
    return eintrag


def test_jede_position_bekommt_nur_ihren_eigenen_streifen_aus_dem_altformat():
    """Gegenprobe zur Fremdzuordnung: Position 2 hat in den Bögen von #231 keinen
    Streifen und bekommt nie den der Position 1."""
    k1, k2 = beleg(1)[:12], beleg(2)[:12]
    namen = [
        _bogen("bogen", k1, k2),
        _bogen("bogen-geraet-speicher", k1),
        _bogen("bogen-tarif", k1, k2),
        _bogen("bogen-laufzeit", k1),
    ]
    info = {beleg(n)[:16]: Folgeninfo(texte=TEXTE) for n in (1, 2)}
    eins, zwei = _eintrag(namen, 1, info), _eintrag(namen, 2, info)
    assert [s["schritt"] for s in eins["bildfolge"]] == [
        "geraet_speicher",
        "tarif",
        "laufzeit",
        "preis",
    ]
    assert [s["schritt"] for s in zwei["bildfolge"]] == ["tarif", "preis"]
    assert zwei["bildfolge_fehlt"] == [
        "geraet_speicher: Bild nicht veröffentlicht",
        "laufzeit: Bild nicht veröffentlicht",
    ]
    assert {s["schritt"]: s["ausschnitt"]["y"] for s in zwei["bildfolge"]} == {
        "tarif": 230,
        "preis": 230,
    }


def test_der_altbogen_besteht_die_pruefung_der_zeile_und_traegt_keine_ansicht():
    """Die Seite zeigt einen Schritt nur, wenn ``fremd_zur_kennung`` ihn billigt; der
    Streifen im Altbogen gehört der Position selbst, nicht einem geteilten Bild."""
    k1 = beleg(1)[:12]
    namen = [_bogen("bogen", k1), _bogen("bogen-tarif", k1)]
    info = {beleg(1)[:16]: Folgeninfo(texte=TEXTE, ansichten={"tarif": "ab" * 6})}
    eintrag = _eintrag(namen, 1, info)
    tarif = [s for s in eintrag["bildfolge"] if s["schritt"] == "tarif"]
    assert tarif and "ansicht" not in tarif[0], (
        "der Streifen kam nicht aus dem Ansichtsbogen"
    )
    folge = normalisiere(eintrag["bildfolge"], eintrag["bildfolge_fehlt"])
    assert (
        fremd_zur_kennung(eintrag["url"], folge, beleg(1), eintrag["ausschnitt"]) == ""
    )


def test_der_ansichtsbogen_geht_vor_dem_altbogen_und_nennt_seine_kennung():
    k1 = beleg(1)[:12]
    gemeinsam = "ab" * 3
    namen = [
        _bogen("bogen", k1),
        _bogen("bogen-ansicht", gemeinsam),
        _bogen("bogen-tarif", k1),
    ]
    info = {beleg(1)[:16]: Folgeninfo(texte=TEXTE, ansichten={"tarif": gemeinsam * 2})}
    eintrag = _eintrag(namen, 1, info)
    (tarif,) = [s for s in eintrag["bildfolge"] if s["schritt"] == "tarif"]
    assert tarif["ansicht"] == gemeinsam * 2
    assert "bogen-ansicht" in tarif["datei"], "der geteilte Streifen gilt zuerst"


def test_eine_leere_ansicht_ist_keine_kennung_sondern_ein_eigener_streifen():
    """Der Eintrag ohne Kennung (``None``, leer) ist ausdrücklich ein Streifen der
    Position selbst; ein Wert mit Leerraum gilt ohne ihn."""
    basis = "https://github.com/Antonio20045/telco_radar/releases/download"
    datei = f"{basis}/{TAG}/{_bogen('bogen-tarif', beleg(1)[:12])}"
    ausschnitt = {"x": 0, "y": 0, "b": 556, "h": 230, "bw": 556, "bh": 230}

    def folge(ansicht):
        roh = {"datei": datei, "schritt": "tarif", "ausschnitt": ausschnitt}
        return normalisiere([{**roh, "ansicht": ansicht}])

    assert "ansicht" not in folge("")[0]
    assert "ansicht" not in folge(None)[0]
    assert folge(" abc123 ")[0]["ansicht"] == "abc123"
