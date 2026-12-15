"""Tor-Befunde Lauf #8 (14.12.2026, 9 ROT): congstar iPhone 17e.

Alle 9 Befunde betrafen ein Gerät: Regel 2 (Übersicht 32, Sitemap
33, nur Sitemap: apple-iphone-17e) und Regel 7 (8× je 3 Zeilen
verschwunden bei Allnet Flat XS/S/M/L und je Flex).

Ursache, live belegt 15.12.2026: Das iPhone 17e ist bei congstar
aus dem Verkauf genommen. Die Übersicht /geraete/ nennt es nicht
mehr, die Produktseite antwortet mit HTTP 200 und einer
„Error 404"-Seite ohne Bündelantwort (55 KB; iPhone 17 zum
Vergleich 799 KB mit 16 Bündeln aus demselben Leser). Nur die
Sitemap (devices.xml) nennt es noch - sie ist veraltet, der Leser
liest zu Recht keine Zeilen.

Das Tor konnte das nicht einordnen: Regel 2 meldete den
Listen-Widerspruch ROT, Regel 7 sah das Modell noch im
Sitemap-Soll und meldete die verschwundenen Zeilen ROT. Jetzt
gilt allgemein: Ein Sitemap-Gerät ohne Übersichtseintrag, dessen
Produktseite im Neuabruf kein Angebot liefert (geprüft mit
demselben Leser wie der Lauf), ist ein belegter Verkaufswegfall
und steht als benannte Lücke in Regel 2 und 7 - täglich frisch
geprüft. Steht das Gerät wieder in der Übersicht oder liefert die
Seite Preise, bleibt das Fehlen ROT. Kein Netz in den Tests:
Abruf und Leser-Antwort sind Attrappen.
"""

from __future__ import annotations

import importlib.util
import pathlib

WURZEL = pathlib.Path(__file__).resolve().parents[1]
TEILE = WURZEL / "outputs" / "poc-daten" / "teile"


def _lade_tor():
    spec = importlib.util.spec_from_file_location(
        "tor_congstar_wegfall_test", TEILE / "tor.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


tor = _lade_tor()

URL_17 = "https://www.congstar.de/geraete/apple/apple-iphone-17/"
URL_17E = "https://www.congstar.de/geraete/apple/apple-iphone-17e/"


def _uebersicht_html(urls: list[str]) -> str:
    links = "".join(
        f'<a href="{u.removeprefix("https://www.congstar.de")}'
        f'?deviceVariantId=1">Gerät</a>' for u in urls)
    return f"<html><body>{links}</body></html>"


def _attrappe(monkeypatch, uebersicht_urls: list[str],
              seiten: dict[str, tuple[int, str]]):
    """loch-Attrappe: Übersicht + Produktseiten aus der Vorgabe.

    Die Produktseite trägt den Marker ANGEBOT, wenn sie Bündel
    liefert; die Leser-Attrappe wirft sonst denselben Fehler wie
    der echte Leser auf der „Error 404"-Seite."""
    antworten = {tor.UEBERSICHT_CONGSTAR:
                 (200, _uebersicht_html(uebersicht_urls))}
    antworten.update(seiten)

    def hole(url, **kwargs):
        return antworten[url]

    monkeypatch.setattr(tor, "loch",
                        lambda http_cfg, quellen, name, timeout=None: hole)

    def lies_buendel(text, url=""):
        if "ANGEBOT" in (text or ""):
            return [{"tarif_name": "Allnet Flat XS"}]
        raise tor.congstar.KeineBuendelantwort(
            "congstar-Seite ohne Buendelantwort")

    monkeypatch.setattr(tor.congstar, "lies_buendel", lies_buendel)


# ----------------------------------------------------------------------
# Beleg-Prüfung selbst
# ----------------------------------------------------------------------

def test_wegfall_belegt_ohne_uebersicht_und_ohne_angebot(monkeypatch):
    _attrappe(monkeypatch, [URL_17], {URL_17E: (200, "Error 404")})
    beleg = tor._congstar_verkaufswegfall(URL_17E, {}, {}, {})
    assert beleg is not None
    assert "nicht in der Übersicht" in beleg
    assert "Produktseite ohne Angebot" in beleg


def test_wegfall_belegt_bei_http_404(monkeypatch):
    _attrappe(monkeypatch, [URL_17], {URL_17E: (404, "")})
    assert tor._congstar_verkaufswegfall(URL_17E, {}, {}, {}) is not None


def test_kein_wegfall_wenn_geraet_wieder_in_uebersicht(monkeypatch):
    # Negativfall: Gerät steht (wieder) in der Übersicht, aber keine
    # Zeilen - das ist ein Fehler, keine Lücke.
    _attrappe(monkeypatch, [URL_17, URL_17E],
              {URL_17E: (200, "Error 404")})
    assert tor._congstar_verkaufswegfall(URL_17E, {}, {}, {}) is None


def test_kein_wegfall_wenn_seite_preise_liefert(monkeypatch):
    # Negativfall: Produktseite liefert Bündel, aber keine Zeilen -
    # der Leser hätte sie lesen müssen, ROT statt Lücke.
    _attrappe(monkeypatch, [URL_17], {URL_17E: (200, "ANGEBOT")})
    assert tor._congstar_verkaufswegfall(URL_17E, {}, {}, {}) is None


def test_kein_wegfall_bei_blockade(monkeypatch):
    # Negativfall: Abruf blockiert (403) belegt nichts.
    _attrappe(monkeypatch, [URL_17], {URL_17E: (403, "blocked")})
    assert tor._congstar_verkaufswegfall(URL_17E, {}, {}, {}) is None


# ----------------------------------------------------------------------
# Regel 7: verschwundene Zeilen des weggefallenen Geräts
# ----------------------------------------------------------------------

def _zeile(geraet: str, tarif: str, laufzeit: str, url: str) -> dict:
    return {
        "anbieter": "congstar",
        "geraet": geraet,
        "speicher_gb": "256",
        "farbe": "black",
        "tarif_name": tarif,
        "zahlweise": f"Raten {laufzeit} Monate",
        "laufzeit_monate": laufzeit,
        "kundengruppe": "",
        "tarif_monatlich": "15.0",
        "geraet_zuzahlung": "19.0",
        "geraet_monatsrate": "29.25",
        "anschlusspreis": "15.0",
        "gesamtkosten_eur": "1100.99",
        "quelle_url": url,
    }


def _cg_json(ausgang=None, grund=None):
    """congstar.json, wie der Leser des Laufs sie schreibt."""
    eintrag = {"url": URL_17E, "grund": grund or f"{URL_17E}: x"}
    if ausgang is not None:
        eintrag["ausgang"] = ausgang
    return {"congstar": {"modelle_ohne_zeilen": [eintrag]}}


def _regel7(monkeypatch, uebersicht_urls, seiten, teile_json=None):
    _attrappe(monkeypatch, uebersicht_urls, seiten)
    tor.BEFUNDE.clear()
    gestern = [_zeile("Apple iPhone 17e", tarif, lz, URL_17E)
               for tarif in ("Allnet Flat XS", "Allnet Flat XS Flex")
               for lz in ("24", "36")]
    heute = [_zeile("Apple iPhone 17", tarif, lz, URL_17)
             for tarif in ("Allnet Flat XS", "Allnet Flat XS Flex")
             for lz in ("24", "36")]
    monkeypatch.setattr(tor, "_tabelle_gestern", lambda: gestern)
    live = {"congstar": {"soll_urls": {URL_17, URL_17E}}}
    tor.regel7_gestern({"tabelle": heute,
                        "teile_json": teile_json or {},
                        "teile_csv": {}}, live, {}, {},
                       ohne_abruf=False)
    return list(tor.BEFUNDE)


def test_regel7_wegfall_ist_benannte_luecke(monkeypatch):
    befunde = _regel7(monkeypatch, [URL_17], {URL_17E: (200, "Error 404")})
    assert not [b for b in befunde if b["art"] == "ROT"], befunde
    luecken = [b for b in befunde if b["art"] == "LUECKE"
               and "aus dem Verkauf genommen" in b["text"]]
    assert len(luecken) == 2  # je Tarif eine Gruppe
    assert all("Apple iPhone 17e" in b["text"] for b in luecken)


def test_regel7_geraet_wieder_in_uebersicht_bleibt_rot(monkeypatch):
    befunde = _regel7(monkeypatch, [URL_17, URL_17E],
                      {URL_17E: (200, "Error 404")})
    assert [b for b in befunde if b["art"] == "ROT"], befunde


def test_regel7_seite_liefert_preise_bleibt_rot(monkeypatch):
    befunde = _regel7(monkeypatch, [URL_17], {URL_17E: (200, "ANGEBOT")})
    assert [b for b in befunde if b["art"] == "ROT"], befunde


# ----------------------------------------------------------------------
# Regel 2: Übersicht gegen Sitemap
# ----------------------------------------------------------------------

def _regel2_congstar(monkeypatch, uebersicht_urls, seiten,
                     teile_json=None):
    # Die übrigen Anbieter laufen gegen die Attrappe ins Leere
    # (KeyError -> ROT bei ihnen); gezählt werden nur congstar-
    # Befunde der Regel 2.
    _attrappe(monkeypatch, uebersicht_urls, seiten)
    tor.BEFUNDE.clear()
    live = {"congstar": {"soll_urls": {URL_17, URL_17E}}}
    tor.regel2_zweite_liste({"teile_json": teile_json or {},
                             "teile_csv": {}},
                            {}, {}, live, ohne_abruf=False)
    return [b for b in tor.BEFUNDE
            if b["regel"] == 2 and b["anbieter"] == "congstar"]


def test_regel2_wegfall_ist_benannte_luecke(monkeypatch):
    befunde = _regel2_congstar(monkeypatch, [URL_17],
                               {URL_17E: (200, "Error 404")})
    assert not [b for b in befunde if b["art"] == "ROT"], befunde
    luecken = [b for b in befunde if b["art"] == "LUECKE"]
    assert len(luecken) == 1
    assert URL_17E in luecken[0]["text"]
    assert "aus dem Verkauf genommen, belegt" in luecken[0]["text"]


def test_regel2_sitemap_geraet_mit_angebot_bleibt_rot(monkeypatch):
    befunde = _regel2_congstar(monkeypatch, [URL_17],
                               {URL_17E: (200, "ANGEBOT")})
    assert [b for b in befunde if b["art"] == "ROT"], befunde


def test_regel2_nur_uebersicht_bleibt_rot(monkeypatch):
    # Gerät nur in der Übersicht: der Leser liest die Sitemap, das
    # Modell fehlte still - ROT, auch wenn ein anderes weggefallen
    # ist.
    url_neu = "https://www.congstar.de/geraete/apple/apple-iphone-18/"
    befunde = _regel2_congstar(monkeypatch, [URL_17, url_neu],
                               {URL_17E: (200, "Error 404")})
    assert [b for b in befunde if b["art"] == "ROT"], befunde


# ----------------------------------------------------------------------
# Lauf #10 (15.12.2026): Leser belegt, Neuabruf blockiert
# ----------------------------------------------------------------------
# Der Leser des Laufs hatte das 17e frisch als „keine
# Buendelantwort" gefuehrt (Regel 1: benannte Luecke), aber der
# Neuabruf des Tors lieferte keinen Beleg mehr - Regel 2 meldete
# „nur Sitemap ohne Verkaufswegfall-Beleg", 9 ROT. Jetzt ist der
# Leser-Ausgang des Laufs der Beleg; der Neuabruf bestaetigt nur
# und vetoet bei eigener Blockade nicht.

def test_lauf_beleg_traegt_bei_blockiertem_neuabruf(monkeypatch):
    # Positivfall wie Lauf #10: Übersicht 32 (hier: nur iPhone 17),
    # Sitemap mit 17e, Leser „kein_angebot", Neuabruf 403.
    _attrappe(monkeypatch, [URL_17], {URL_17E: (403, "blocked")})
    daten = {"teile_json": _cg_json(ausgang="kein_angebot")}
    beleg = tor._congstar_verkaufswegfall(URL_17E, {}, {}, {}, daten)
    assert beleg is not None
    assert "Leser des Laufs" in beleg
    assert "Neuabruf nicht prüfbar" in beleg


def test_lauf_beleg_aus_altem_grund_ohne_ausgang_feld(monkeypatch):
    # congstar.json aus Lauf #10 kennt kein ausgang-Feld; der Grund
    # endet eindeutig auf „keine Buendelantwort".
    _attrappe(monkeypatch, [URL_17], {URL_17E: (403, "blocked")})
    grund = (f"{URL_17E}: congstar-Seite weder mit "
             "prefetchedPlansWithDevicesPrices (Produktseite) noch "
             "mit prefetchedPlan.variants (Tarifseite) - "
             "keine Buendelantwort")
    daten = {"teile_json": _cg_json(grund=grund)}
    assert tor._congstar_verkaufswegfall(
        URL_17E, {}, {}, {}, daten) is not None


def test_lauf_beleg_und_neuabruf_bestaetigt(monkeypatch):
    _attrappe(monkeypatch, [URL_17], {URL_17E: (200, "Error 404")})
    daten = {"teile_json": _cg_json(ausgang="kein_angebot")}
    beleg = tor._congstar_verkaufswegfall(URL_17E, {}, {}, {}, daten)
    assert beleg is not None
    assert "Leser des Laufs und Neuabruf" in beleg


def test_neuabruf_mit_preisen_widerspricht_lauf_beleg(monkeypatch):
    # Negativfall: Seite liefert im Neuabruf wieder Preise - das
    # Fehlen in der Tabelle ist ein Fehler, keine Lücke.
    _attrappe(monkeypatch, [URL_17], {URL_17E: (200, "ANGEBOT")})
    daten = {"teile_json": _cg_json(ausgang="kein_angebot")}
    assert tor._congstar_verkaufswegfall(
        URL_17E, {}, {}, {}, daten) is None


def test_leser_blockiert_bleibt_rot_trotz_neuabruf(monkeypatch):
    # Negativfall: Leser blockiert - Blockade belegt nichts, auch
    # wenn der Neuabruf „kein Angebot" zeigt.
    _attrappe(monkeypatch, [URL_17], {URL_17E: (200, "Error 404")})
    daten = {"teile_json": _cg_json(ausgang="blockiert")}
    assert tor._congstar_verkaufswegfall(
        URL_17E, {}, {}, {}, daten) is None


def test_leser_keine_zeilen_bleibt_rot(monkeypatch):
    # Negativfall: Pläne da, aber keine Zeilen gelesen - Angebot
    # nicht widerlegt.
    _attrappe(monkeypatch, [URL_17], {URL_17E: (200, "Error 404")})
    daten = {"teile_json": _cg_json(ausgang="keine_zeilen")}
    assert tor._congstar_verkaufswegfall(
        URL_17E, {}, {}, {}, daten) is None


def test_leser_fehler_bleibt_rot(monkeypatch):
    _attrappe(monkeypatch, [URL_17], {URL_17E: (200, "Error 404")})
    daten = {"teile_json": _cg_json(ausgang="fehler")}
    assert tor._congstar_verkaufswegfall(
        URL_17E, {}, {}, {}, daten) is None


def test_lauf_beleg_aber_geraet_wieder_in_uebersicht(monkeypatch):
    # Negativfall: wieder in der Übersicht ohne Zeilen bleibt ROT,
    # auch mit altem Leser-Ausgang.
    _attrappe(monkeypatch, [URL_17, URL_17E],
              {URL_17E: (403, "blocked")})
    daten = {"teile_json": _cg_json(ausgang="kein_angebot")}
    assert tor._congstar_verkaufswegfall(
        URL_17E, {}, {}, {}, daten) is None


def test_regel2_lauf10_ist_benannte_luecke(monkeypatch):
    befunde = _regel2_congstar(
        monkeypatch, [URL_17], {URL_17E: (403, "blocked")},
        teile_json=_cg_json(ausgang="kein_angebot"))
    assert not [b for b in befunde if b["art"] == "ROT"], befunde
    luecken = [b for b in befunde if b["art"] == "LUECKE"]
    assert len(luecken) == 1
    assert "aus dem Verkauf genommen, belegt" in luecken[0]["text"]


def test_regel2_leser_blockiert_bleibt_rot(monkeypatch):
    befunde = _regel2_congstar(
        monkeypatch, [URL_17], {URL_17E: (403, "blocked")},
        teile_json=_cg_json(ausgang="blockiert"))
    assert [b for b in befunde if b["art"] == "ROT"], befunde


def test_regel7_lauf10_ist_benannte_luecke(monkeypatch):
    befunde = _regel7(
        monkeypatch, [URL_17], {URL_17E: (403, "blocked")},
        teile_json=_cg_json(ausgang="kein_angebot"))
    assert not [b for b in befunde if b["art"] == "ROT"], befunde
    luecken = [b for b in befunde if b["art"] == "LUECKE"
               and "aus dem Verkauf genommen" in b["text"]]
    assert len(luecken) == 2


def test_regel7_leser_blockiert_bleibt_rot(monkeypatch):
    befunde = _regel7(
        monkeypatch, [URL_17], {URL_17E: (403, "blocked")},
        teile_json=_cg_json(ausgang="blockiert"))
    assert [b for b in befunde if b["art"] == "ROT"], befunde


def test_leser_ausgang_alte_gruende_streng():
    # Ohne ausgang-Feld zaehlen nur eindeutige Grund-Enden.
    faelle = {
        f"{URL_17E}: HTTP 404": "kein_angebot",
        f"{URL_17E}: HTTP 403": "blockiert",
        f"{URL_17E}: HTTP 429": "blockiert",
        f"{URL_17E}: keine Buendel gelesen": "keine_zeilen",
        f"{URL_17E}: congstar-Seite ohne Next.js-Flight-Nutzlast "
        "(self.__next_f)": "fehler",
        f"{URL_17E}: HTTP 500": "fehler",
    }
    for grund, erwartet in faelle.items():
        daten = {"teile_json": _cg_json(grund=grund)}
        assert tor._congstar_leser_ausgang(URL_17E, daten) == erwartet, grund
    assert tor._congstar_leser_ausgang(URL_17E, {"teile_json": {}}) is None
    assert tor._congstar_leser_ausgang(URL_17E, None) is None
