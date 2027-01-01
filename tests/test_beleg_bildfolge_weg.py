"""Die Bildfolge kommt vom Klick-Lauf bis auf die Seite (Schnittstelle #69 -> #70).

Ein Durchlauf mit Fixture ohne Netz: Erfassung (Beleg mit Bildfolge, vier Schritte,
einer fehlt mit Grund) -> Artefakt des Klick-Jobs (``speichere_bilder``) ->
Veröffentlichung im Trockenlauf (Attrappe statt GitHub) -> Manifest
(``belege_manifest.py``) -> Seite (``render_site``). Die Seite zeigt Bilder nur aus
veröffentlichten Dateien, nennt einen fehlenden Schritt mit Grund und zeigt für eine
nicht veröffentlichte Datei kein Bild.
Feste Daten, nie das heutige Datum (CLAUDE.md Regel 7).
"""

from __future__ import annotations

from datetime import date

import pytest
import test_beleg_position as pos

from telco_radar.beleg_bildfolge import (
    ADRESSE_ANFANG,
    fremd_zur_kennung,
    kennung_der_adresse,
)
from telco_radar.beleg_manifest import baue_manifest
from telco_radar.beleg_regeln import (
    dateiname,
    datum_der_datei,
    folge_dateiname,
    ist_sichtbar,
    zerlege_dateiname,
    zerlege_folgename,
)

TAG = pos.TAG
TAGES_RELEASE = f"belege-{pos.HEUTE}"


# Geloescht 12.12.2026: test_seite_zeigt_drei_bilder_in_reihenfolge_und_den_
# fehlenden_schritt pruefte das Ende der Klick-Erfassungspipeline (Bildfolge
# aus Klick-Lauf bis auf die Seite). Die Klick-Methode ist geloescht, die
# Preis-Tabelle traegt keine beleg_id und der Tageslauf erzeugt keine
# Screenshots - es gibt keine Bildfolge mehr, die die Seite zeigen koennte.
# Die Manifest-/Ablage-Tests oben bleiben (sie pruefen die Ablage selbst).


def test_s1_folge_entsteht_nur_aus_bildern_derselben_kennung():
    """Zeitfenster eines zweiten Laufs: das neue Einzelbild (K2) liegt, die Schritte
    der früheren Position (K1) stehen noch. Keine Mischfolge aus K2 und K1."""
    k1, k2 = "1" * 64, "2" * 64
    stand = {
        TAGES_RELEASE: [
            folge_dateiname(pos.MODELL, "o2", TAG, "preis", k2),
            folge_dateiname(pos.MODELL, "o2", TAG, "tarif", k1),
            folge_dateiname(pos.MODELL, "o2", TAG, "laufzeit", k1),
        ]
    }
    (eintrag,) = baue_manifest(stand, TAG, {})["belege"]
    assert "bildfolge" not in eintrag
    assert kennung_der_adresse(eintrag["url"]) == k2[:16]


def _adr(name: str) -> str:
    return f"{ADRESSE_ANFANG}{TAG}/{name}"


def test_s2_ein_fremder_schritt_verwirft_die_ganze_folge():
    eigene = "ab" * 8
    folge = [
        {"url": _adr(folge_dateiname(pos.MODELL, "o2", TAG, s, k)), "schritt": s}
        for s, k in (("tarif", eigene), ("preis", eigene), ("laufzeit", "cd" * 8))
    ]
    einzel = folge[1]["url"]
    assert "laufzeit" in fremd_zur_kennung(einzel, folge, eigene)
    assert fremd_zur_kennung(einzel, folge[:2], eigene) == ""
    assert "gehört zur Messung" in fremd_zur_kennung(einzel, folge[:2], "cd" * 8)
    alt = _adr(dateiname(pos.MODELL, "o2", TAG))
    assert fremd_zur_kennung(alt, [], eigene) == "", "altes Einzelbild: nicht beweisbar"
    ohne_namen = [{"url": _adr("x__y__2026-11-08.webp"), "schritt": "tarif"}]
    assert fremd_zur_kennung(alt, ohne_namen, eigene)


def test_das_folgebild_folgt_dem_fenster_des_einzelbilds_nichts_wird_geloescht():
    """Ältere Folgebilder verlassen die Liste des Manifests (Archiv), werden aber nie
    gelöscht (``raeume_auf`` gibt es nicht mehr)."""
    import telco_radar.beleg_ablage as ablage

    alt = date(2026, 11, 1)
    folge = folge_dateiname(pos.MODELL, "o2", alt, "tarif", "a" * 64)
    assert not hasattr(ablage, "raeume_auf")
    assert datum_der_datei(folge) == alt
    assert not ist_sichtbar("belege-2026-11-10", folge, date(2026, 11, 10))
    assert ist_sichtbar("belege-2026-11-10", folge, date(2026, 11, 5))


def test_folgename_ist_eindeutig_und_nimmt_nur_hex_kennungen():
    name = folge_dateiname("g-1", "o2", TAG, "geraet_speicher", "ab" * 32)
    teile = zerlege_folgename(name)
    assert teile is not None and teile.schritt == "geraet_speicher"
    assert teile.kennung == "ab" * 8 and teile.paar == ("g-1", "o2", TAG.isoformat())
    assert zerlege_dateiname(name) is None
    with pytest.raises(ValueError):
        folge_dateiname("g-1", "o2", TAG, "tarif", "keine-hex-id")
    assert zerlege_folgename(dateiname("g-1", "o2", TAG)) is None
