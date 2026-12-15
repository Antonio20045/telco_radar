"""Tarifwelt-Ausschlussliste: lieferbar, bewusst noch nicht aufgenommen.

Entscheidung 11.12.2026: Die Nachmessung (Sitemap gegen MODELL_SLUGS)
fand 8 lieferbare Modelle ohne Listeneintrag. Sie bleiben erst mal
draussen (AUSGESCHLOSSEN in tarifwelt_modelle, keine Zeilen, keine
Katalog-Handeintraege). Das Tor (Regel 2) meldet sie als benannte
Luecke mit Namen und Grund statt ROT, prueft sie aber taeglich frisch:
Aendert sich ihre Grundlage (nicht mehr lieferbar, Uebersicht nicht
lesbar, aus der Sitemap verschwunden), heisst es ROT. Ein neues
lieferbares Sitemap-Modell, das weder in der Liste noch auf der
Ausschlussliste steht, bleibt ROT - keine stille Luecke. Kein Netz:
die Einordnung ist eine reine Funktion, die Uebersichten sind Fixtures
in der Form von tarifwelt_uebersicht.lies_uebersicht.

Bestandswechsel 14./15.12.2026: Redmi Note 14 Pro Plus war am
14.12. belegt nicht lieferbar (256 GB, alle drei Farben
available:false) und am 15.12. wieder lieferbar (Frost Blue
available:true, Midnight Black und Lavender Purple weiter false;
Lauf #11 meldete es ROT, weil es am 14.12. von der Ausschlussliste
genommen worden war). Die Lieferbarkeit ist Bestand und wechselt
taeglich; die Ausschluss-Entscheidung gilt fuer das Modell. Die
Einordnung traegt darum beide Zustaende als benannte Luecke -
ausgeschlossen lieferbar wie ausgeschlossen belegt nicht
lieferbar. ROT bleibt: Uebersicht nicht lesbar, aus der Sitemap
verschwunden, unbekannt lieferbar.
"""

from __future__ import annotations

import importlib.util
import pathlib

from telco_radar.collect.geraete.tarifwelt_modelle import (
    AUSGESCHLOSSEN,
    AUSSCHLUSS_GRUND,
    MODELL_SLUGS,
)
from telco_radar.geraete_model import device_id

WURZEL = pathlib.Path(__file__).resolve().parents[1]


def _lade_tor():
    pfad = WURZEL / "outputs" / "poc-daten" / "teile" / "tor.py"
    spec = importlib.util.spec_from_file_location("tor_ausschluss_test", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


tor = _lade_tor()
einordnen = tor._tarifwelt_fehlende_einordnen

# Die 8 Modelle der Entscheidung 11.12.2026 (Schluessel wie in
# MODELL_SLUGS: device_id aus Hersteller und Katalogname).
ERWARTET = {
    "samsung-galaxy-a18",
    "xiaomi-18-pro",
    "xiaomi-18-pro-max",
    "xiaomi-redmi-17-5g",
    "xiaomi-redmi-note-14-pro",
    "xiaomi-redmi-note-14-pro-5g",
    "xiaomi-redmi-note-14-pro-plus",
    "xiaomi-redmi-note-17-5g",
}

LIEFERBAR = (200, {
    "je_speicher": {128: {"ogi": "g", "ofi": "o", "hwi": "h"}},
    "nicht_lieferbar": [],
    "belegt_nicht_lieferbar": [],
})
BELEGT_NICHT = (200, {
    "je_speicher": {},
    "nicht_lieferbar": [128],
    "belegt_nicht_lieferbar": [128],
})
UNKLAR = (200, {
    "je_speicher": {},
    "nicht_lieferbar": [128],
    "belegt_nicht_lieferbar": [],
})
NICHT_LESBAR = (500, None)


def test_die_acht_modelle_der_entscheidung_sind_ausgeschlossen():
    assert set(AUSGESCHLOSSEN) == ERWARTET
    assert "11.12.2026" in AUSSCHLUSS_GRUND


def test_redmi_note_14_pro_plus_traegt_beide_bestaende():
    # 14.12.2026 alle Farben available:false, 15.12.2026 Frost Blue
    # wieder true: beide Zustaende sind benannte Luecke, kein ROT,
    # und das Modell bleibt auf der Ausschlussliste der
    # Entscheidung 11.12.2026 statt taeglich zu kippen.
    assert "xiaomi-redmi-note-14-pro-plus" in AUSGESCHLOSSEN
    assert "xiaomi-redmi-note-14-pro-plus" not in MODELL_SLUGS
    modell = ("xiaomi", "redmi-note-14-pro-plus-5g")
    ausgeschlossen = {(e[2], e[3]) for e in AUSGESCHLOSSEN.values()}
    nicht = einordnen([modell], ausgeschlossen,
                      ausgeschlossen | {modell},
                      {modell: BELEGT_NICHT})
    assert nicht["ausgeschlossen_nicht_lieferbar"] == [
        (*modell, "belegt nicht lieferbar")]
    assert nicht["ausgeschlossen_veraendert"] == []
    assert nicht["lieferbar_fehlt"] == []
    lieferbar = einordnen([modell], ausgeschlossen,
                          ausgeschlossen | {modell},
                          {modell: LIEFERBAR})
    assert lieferbar["ausgeschlossen_lieferbar"] == [(*modell, "")]
    assert lieferbar["ausgeschlossen_veraendert"] == []
    assert lieferbar["lieferbar_fehlt"] == []


def test_ausgeschlossene_stehen_nicht_in_der_modellliste():
    assert not (set(AUSGESCHLOSSEN) & set(MODELL_SLUGS))
    paare_liste = {(e[2], e[3]) for e in MODELL_SLUGS.values()}
    paare_ausschluss = {(e[2], e[3]) for e in AUSGESCHLOSSEN.values()}
    assert not (paare_liste & paare_ausschluss)


def test_ausgeschlossene_schluessel_sind_katalog_ids():
    # Gleiche Schluesselform wie MODELL_SLUGS, damit Aufnehmen ein
    # Verschieben ist. Keine Katalog-Mitgliedschaft: Handeintraege
    # gibt es bewusst noch nicht.
    for schluessel, eintrag in AUSGESCHLOSSEN.items():
        assert device_id(eintrag[0], eintrag[1]) == schluessel


def test_slugs_bleiben_eindeutig():
    slugs = [e[3] for e in MODELL_SLUGS.values()]
    slugs += [e[3] for e in AUSGESCHLOSSEN.values()]
    assert len(slugs) == len(set(slugs))


def test_ausgeschlossen_lieferbar_ist_benannte_luecke_kein_rot():
    modell = ("samsung", "galaxy-a18")
    ergebnis = einordnen([modell], {modell}, {modell},
                         {modell: LIEFERBAR})
    assert ergebnis["ausgeschlossen_lieferbar"] == [(*modell, "")]
    assert ergebnis["lieferbar_fehlt"] == []
    assert ergebnis["ausgeschlossen_veraendert"] == []


def test_unbekannt_lieferbar_bleibt_rot():
    modell = ("xiaomi", "redmi-99-5g")
    ergebnis = einordnen([modell], set(), {modell},
                         {modell: LIEFERBAR})
    assert ergebnis["lieferbar_fehlt"] == [(*modell, "")]
    assert ergebnis["ausgeschlossen_lieferbar"] == []


def test_unbekannt_belegt_nicht_lieferbar_ist_luecke():
    modell = ("xiaomi", "redmi-99-5g")
    ergebnis = einordnen([modell], set(), {modell},
                         {modell: BELEGT_NICHT})
    assert ergebnis["nicht_lieferbar"] == [(*modell, "")]
    assert ergebnis["lieferbar_fehlt"] == []


def test_unbekannt_uebersicht_nicht_lesbar_bleibt_rot():
    modell = ("xiaomi", "redmi-99-5g")
    ergebnis = einordnen([modell], set(), {modell},
                         {modell: NICHT_LESBAR})
    assert ergebnis["lieferbar_fehlt"] == [
        (*modell, "Übersicht nicht lesbar, HTTP 500")]


def test_unbekannt_unklar_bleibt_rot():
    # Stufe ohne lieferbare Farbe, aber nicht ausdruecklich
    # available:false belegt: nicht gelesen ist nicht "nicht
    # lieferbar" - ROT statt Luecke.
    modell = ("xiaomi", "redmi-99-5g")
    ergebnis = einordnen([modell], set(), {modell},
                         {modell: UNKLAR})
    assert len(ergebnis["lieferbar_fehlt"]) == 1
    assert ergebnis["nicht_lieferbar"] == []


def test_ausgeschlossen_nicht_lieferbar_ist_benannte_luecke():
    # Bestandswechsel ist keine Entscheidungsaenderung: benannte
    # Luecke mit Zustand statt ROT (sonst kippt die Liste taeglich).
    modell = ("samsung", "galaxy-a18")
    ergebnis = einordnen([modell], {modell}, {modell},
                         {modell: BELEGT_NICHT})
    assert ergebnis["ausgeschlossen_nicht_lieferbar"] == [
        (*modell, "belegt nicht lieferbar")]
    assert ergebnis["ausgeschlossen_veraendert"] == []
    assert ergebnis["ausgeschlossen_lieferbar"] == []
    assert ergebnis["nicht_lieferbar"] == []


def test_ausgeschlossen_unklar_bleibt_rot():
    # Negativfall: Stufe ohne ausdruecklich available:false belegt
    # ist nicht "belegt nicht lieferbar" - ROT statt Luecke.
    modell = ("samsung", "galaxy-a18")
    ergebnis = einordnen([modell], {modell}, {modell},
                         {modell: UNKLAR})
    assert len(ergebnis["ausgeschlossen_veraendert"]) == 1
    assert ergebnis["ausgeschlossen_nicht_lieferbar"] == []


def test_ausgeschlossen_uebersicht_nicht_lesbar_wird_rot():
    modell = ("samsung", "galaxy-a18")
    ergebnis = einordnen([modell], {modell}, {modell},
                         {modell: NICHT_LESBAR})
    assert ergebnis["ausgeschlossen_veraendert"] == [
        (*modell, "Übersicht nicht lesbar, HTTP 500")]


def test_ausgeschlossen_aus_sitemap_verschwunden_wird_rot():
    modell = ("samsung", "galaxy-a18")
    ergebnis = einordnen([], {modell}, set(), {})
    assert ergebnis["ausgeschlossen_veraendert"] == [
        (*modell, "steht nicht mehr in der Sitemap")]


def test_gemischte_einordnung_zaehlt_alle():
    # Je ein Modell je Kategorie plus ein veralteter Ausschluss:
    # nichts geht still verloren, die Summe stimmt.
    a = ("samsung", "galaxy-a18")        # ausgeschlossen, lieferbar
    b = ("xiaomi", "redmi-99-5g")        # unbekannt, lieferbar -> ROT
    c = ("xiaomi", "redmi-98")           # unbekannt, belegt nicht
    d = ("xiaomi", "18-pro")             # ausgeschlossen, nicht mehr
    e = ("xiaomi", "18-pro-max")         # ausgeschlossen, Sitemap weg
    fehlende = [a, b, c, d]
    ausgeschlossen = {a, d, e}
    sitemap = {a, b, c, d}
    uebersichten = {a: LIEFERBAR, b: LIEFERBAR, c: BELEGT_NICHT,
                    d: BELEGT_NICHT}
    ergebnis = einordnen(fehlende, ausgeschlossen, sitemap,
                         uebersichten)
    assert [x[:2] for x in ergebnis["ausgeschlossen_lieferbar"]] == [a]
    assert [x[:2] for x in ergebnis["lieferbar_fehlt"]] == [b]
    assert [x[:2] for x in ergebnis["nicht_lieferbar"]] == [c]
    assert [x[:2] for x in
            ergebnis["ausgeschlossen_nicht_lieferbar"]] == [d]
    assert [x[:2] for x in
            ergebnis["ausgeschlossen_veraendert"]] == [e]
    gesamt = sum(len(v) for v in ergebnis.values())
    assert gesamt == len(fehlende) + 1  # +1 veralteter Ausschluss
