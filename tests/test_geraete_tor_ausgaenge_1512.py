"""Tor-Befunde Lauf #12 (15.12.2026, 13 ROT, alle Regel 7).

Drei Geräte, ein Muster: Der Wegfall sass unterhalb der
Modellebene, der Leser führte aber nur Modell-Ausgänge oder
Freitext - Regel 7 konnte nichts einordnen.

1. Telekom motorola signature 27 (je 1 Zeile S/M/L/XL Young):
   Kein Young- und kein Modellwegfall. Die Shop-Vorgabe wechselte
   von 512 GB auf 256 GB; 512 GB steht nicht einmal mehr
   deaktiviert in der Speichergruppe (live 15.12.2026, Liste 55
   von 55, alle 9 Tarifseiten HTTP 200, nur 256 GB enabled).
   Der Leser warf das Varianten-Inventar weg, die Preis-Paarung
   rettete nur eindeutige Zeilen.
2. congstar Google Pixel 11 Pro XL (24 Zeilen): Modell bleibt in
   Sitemap und Übersicht (32 von 32), Produktseite liefert 16
   Bündel - aber nur 256 GB fog; 512 GB obsidian ist weg. Die
   Modell-Wegfall-Regel (#19/#20) griff nicht, weil das Modell
   geführt wird und Preise liefert.
3. o2 Apple iPhone 16 Pro (gebraucht), 1 Zeile: Modell und Tarif
   live vollständig da (18 von 18 Zeilen in der Einzelprüfung);
   im Lauf wurde eine angebotene Kombination still verworfen,
   ohne strukturierten Ausgang war das nachträglich nicht
   zuzuordnen.

Reparatur allgemein: Die Leser führen strukturierte Ausgänge je
Kombination (`ausgaenge`), ein Varianten-Inventar
(`varianten_je_modell`) und ihre Geräteliste (`modelle_liste`).
Regel 7 macht daraus nur bei frisch gemessenem `kein_angebot` /
`nicht_in_liste` eine benannte Lücke; `blockiert`,
`keine_zeilen` und `fehler` bleiben ROT, ebenso ein Neuabruf,
der die Kombination wieder mit Preisen zeigt. Kein Netz in den
Tests: Abrufe sind Attrappen.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys

WURZEL = pathlib.Path(__file__).resolve().parents[1]
TEILE = WURZEL / "outputs" / "poc-daten" / "teile"
sys.path.insert(0, str(WURZEL / "src"))
sys.path.insert(0, str(TEILE))


def _lade(name: str, datei: str):
    spec = importlib.util.spec_from_file_location(name, TEILE / datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


tor = _lade("tor_ausgaenge_test", "tor.py")


def _zeile(anbieter, geraet, speicher, farbe, tarif, laufzeit="24",
           kundengruppe="Standard", url="https://example.invalid/x",
           preis="10.0"):
    return {
        "anbieter": anbieter, "geraet": geraet,
        "speicher_gb": str(speicher), "farbe": farbe,
        "tarif_name": tarif,
        "zahlweise": f"Raten {laufzeit} Monate",
        "laufzeit_monate": str(laufzeit),
        "kundengruppe": kundengruppe,
        "tarif_monatlich": preis, "geraet_zuzahlung": "1.0",
        "geraet_monatsrate": "20.0", "anschlusspreis": "39.99",
        "gesamtkosten_eur": "900.0", "quelle_url": url,
    }


def _regel7(monkeypatch, gestern, heute, teile_json, antworten=None):
    tor.BEFUNDE.clear()
    monkeypatch.setattr(tor, "_tabelle_gestern", lambda: gestern)
    monkeypatch.setattr(tor, "_modell_noch_im_soll",
                        lambda zeile, live: True)
    antworten = antworten or {}

    def hole(url, **kwargs):
        return antworten[url]

    monkeypatch.setattr(
        tor, "loch",
        lambda http_cfg, quellen, name, timeout=None: hole)
    tor.regel7_gestern(
        {"tabelle": heute, "teile_json": teile_json, "teile_csv": {}},
        {}, {}, {}, ohne_abruf=False)
    return list(tor.BEFUNDE)


def _rot(befunde):
    return [b for b in befunde if b["art"] == "ROT"]


def _luecken(befunde, textteil):
    return [b for b in befunde if b["art"] == "LUECKE"
            and textteil in b["text"]]


# ----------------------------------------------------------------------
# Telekom: Variantenwechsel aus dem Inventar
# ----------------------------------------------------------------------

def _telekom_fall(inventar):
    gestern = [_zeile("Telekom", "motorola signature 27", 512,
                      "olive", "MagentaMobil S Young",
                      kundengruppe="young")]
    heute = [_zeile("Telekom", "motorola signature 27", 256,
                    "olive", "MagentaMobil S Young",
                    kundengruppe="young", preis="24.95")]
    teile = {"telekom": {"varianten_je_modell": [inventar]}}
    return gestern, heute, teile


def test_telekom_variantenwechsel_ist_benannte_luecke(monkeypatch):
    gestern, heute, teile = _telekom_fall({
        "geraet": "motorola signature 27",
        "tarif_name": "MagentaMobil S Young", "kundengruppe": "young",
        "speicher_ausgewaehlt": 256, "speicher_angeboten": [256],
        "speicher_nicht_vorraetig": []})
    befunde = _regel7(monkeypatch, gestern, heute, teile)
    assert not _rot(befunde), befunde
    assert _luecken(befunde, "belegter Wegfall")
    assert _luecken(befunde, "512 GB steht nicht mehr")


def test_telekom_variante_noch_vorgabe_ohne_zeile_bleibt_rot(monkeypatch):
    # Negativfall: 512 GB ist noch die Shop-Vorgabe, Zeile fehlt -
    # Leserlücke, keine Lücke.
    gestern, heute, teile = _telekom_fall({
        "geraet": "motorola signature 27",
        "tarif_name": "MagentaMobil S Young", "kundengruppe": "young",
        "speicher_ausgewaehlt": 512, "speicher_angeboten": [512],
        "speicher_nicht_vorraetig": []})
    befunde = _regel7(monkeypatch, gestern, heute, teile)
    assert _rot(befunde), befunde


def test_telekom_ausgang_kein_angebot_ist_luecke(monkeypatch):
    gestern = [_zeile("Telekom", "Gerät A", 256, "schwarz",
                      "MagentaMobil M", laufzeit="36")]
    heute = [_zeile("Telekom", "Gerät A", 256, "schwarz",
                    "MagentaMobil M", laufzeit="24")]
    teile = {"telekom": {"ausgaenge": [{
        "geraet": "Gerät A", "tarif_name": "MagentaMobil M",
        "kundengruppe": "Standard", "speicher_gb": 256,
        "farbe": "schwarz", "zahlweise": "Raten 36 Monate",
        "laufzeit_monate": "36", "ausgang": "kein_angebot",
        "grund": "Ratenstufe 36 fehlt in der Produktantwort"}]}}
    befunde = _regel7(monkeypatch, gestern, heute, teile)
    assert not _rot(befunde), befunde
    assert _luecken(befunde, "Ratenstufe 36 fehlt")


def test_telekom_ausgang_blockiert_bleibt_rot(monkeypatch):
    gestern = [_zeile("Telekom", "Gerät A", 256, "schwarz",
                      "MagentaMobil M")]
    teile = {"telekom": {"ausgaenge": [{
        "geraet": "Gerät A", "tarif_name": "MagentaMobil M",
        "kundengruppe": "Standard", "ausgang": "blockiert",
        "grund": "HTTP 403"}]}}
    befunde = _regel7(monkeypatch, gestern, [], teile)
    rot = _rot(befunde)
    assert rot and "blockiert" in rot[0]["text"], befunde


def test_telekom_ausgang_keine_zeilen_bleibt_rot(monkeypatch):
    gestern = [_zeile("Telekom", "Gerät A", 256, "schwarz",
                      "MagentaMobil M")]
    teile = {"telekom": {"ausgaenge": [{
        "geraet": "Gerät A", "tarif_name": "MagentaMobil M",
        "kundengruppe": "Standard", "speicher_gb": 256,
        "farbe": "schwarz", "zahlweise": "Raten 24 Monate",
        "laufzeit_monate": "24", "ausgang": "keine_zeilen",
        "grund": "Summen-Probe geht nicht auf"}]}}
    befunde = _regel7(monkeypatch, gestern, [], teile)
    rot = _rot(befunde)
    assert rot and "keine_zeilen" in rot[0]["text"], befunde


# ----------------------------------------------------------------------
# congstar: Variantenwegfall bei bleibendem Modell
# ----------------------------------------------------------------------

URL_PIXEL = "https://www.congstar.de/geraete/google/google-pixel-11-pro-xl/"


def _congstar_fall(monkeypatch, neuabruf_speicher, status=200):
    gestern = [_zeile("congstar", "Google Pixel 11 Pro XL", 512,
                      "obsidian", "Allnet Flat M", url=URL_PIXEL)]
    heute = [_zeile("congstar", "Google Pixel 11 Pro XL", 256,
                    "fog", "Allnet Flat M", url=URL_PIXEL,
                    preis="35.0")]
    teile = {"congstar": {"varianten_je_modell": [{
        "geraet": "Google Pixel 11 Pro XL", "url": URL_PIXEL,
        "speicher_angeboten": [256],
        "varianten": [{"speicher_gb": 256, "farbe": "fog"}]}]}}

    def lies_buendel(text, url=""):
        # Satzform wie der echte Leser: Variante, Tarif, Laufzeit.
        return [{"speicher_gb": s,
                 "farbe": "fog" if s == 256 else "obsidian",
                 "tarif_name": "Allnet Flat M",
                 "laufzeit_monate": 24,
                 "einmalzahlung_mit_tarif": 999.0}
                for s in neuabruf_speicher]

    monkeypatch.setattr(tor.congstar, "lies_buendel", lies_buendel)
    # Übersicht führt das Modell weiter: kein Modellwegfall.
    monkeypatch.setattr(
        tor, "_congstar_verkaufswegfall",
        lambda url, http_cfg, quellen, live, daten=None: None)
    return _regel7(monkeypatch, gestern, heute, teile,
                   {URL_PIXEL: (status, "seite")})


def test_congstar_variantenwegfall_ist_benannte_luecke(monkeypatch):
    befunde = _congstar_fall(monkeypatch, [256])
    assert not _rot(befunde), befunde
    assert _luecken(befunde, "512 GB obsidian steht nicht mehr")


def test_congstar_variante_im_neuabruf_widerspricht_rot(monkeypatch):
    # Negativfall: Neuabruf liefert die 512-GB-Variante noch mit
    # Preisen - das Fehlen in der Tabelle ist ein Fehler.
    befunde = _congstar_fall(monkeypatch, [256, 512])
    rot = _rot(befunde)
    assert rot and "Neuabruf" in rot[0]["text"], befunde


def test_congstar_blockierter_neuabruf_vetoet_lauf_beleg_nicht(
        monkeypatch):
    befunde = _congstar_fall(monkeypatch, [256], status=403)
    assert not _rot(befunde), befunde
    assert _luecken(befunde, "belegter Wegfall")


# ----------------------------------------------------------------------
# o2: Tarifoption-Ausgang mit Neuabruf-Gegenprobe
# ----------------------------------------------------------------------

URL_O2 = "https://www.o2online.de/e-shop/apple/details"
TARIF_O2 = "O2 Mobile on Demand M Plus mit 50 GB+ (24 Mon.)"


def _o2_fall(monkeypatch, ausgang, optionen, status=200):
    gestern = [_zeile("o2", "Apple iPhone 16 Pro (gebraucht)", 128,
                      "titan schwarz", TARIF_O2, url=URL_O2)]
    heute = [_zeile("o2", "Apple iPhone 16 Pro (gebraucht)", 128,
                    "titan schwarz", "O2 Mobile S", url=URL_O2,
                    preis="19.99")]
    teile = {"o2": {"ausgaenge": [{
        "geraet": "Apple iPhone 16 Pro (gebraucht)",
        "tarif_name": TARIF_O2, "kundengruppe": "Standard",
        "speicher_gb": 128, "farbe": "titan schwarz",
        "zahlweise": "Raten 24 Monate", "laufzeit_monate": 24,
        "ausgang": ausgang, "grund": "Testgrund"}]}}
    monkeypatch.setattr(
        tor.o2, "lies_konfiguration",
        lambda text: {"tariff": {"tariffOptions": optionen}})
    return _regel7(monkeypatch, gestern, heute, teile,
                   {URL_O2: (status, "seite")})


def test_o2_kein_angebot_bestaetigt_ist_luecke(monkeypatch):
    befunde = _o2_fall(monkeypatch, "kein_angebot", [
        {"displayValue": "O₂ Mobile on Demand M Plus mit 50 GB+",
         "disabled": True},
        {"displayValue": "O₂ Mobile S", "disabled": False}])
    assert not _rot(befunde), befunde
    assert _luecken(befunde, "belegter Wegfall")


def test_o2_kein_angebot_aber_neuabruf_aktiv_bleibt_rot(monkeypatch):
    # Negativfall: Option im Neuabruf aktiviert mit Preisen.
    befunde = _o2_fall(monkeypatch, "kein_angebot", [
        {"displayValue": "O₂ Mobile on Demand M Plus mit 50 GB+",
         "disabled": False}])
    rot = _rot(befunde)
    assert rot and "Neuabruf" in rot[0]["text"], befunde


def test_o2_keine_zeilen_bleibt_rot(monkeypatch):
    # Der Lauf-#12-Fall: angebotene Kombination verworfen.
    befunde = _o2_fall(monkeypatch, "keine_zeilen", [
        {"displayValue": "O₂ Mobile on Demand M Plus mit 50 GB+",
         "disabled": False}])
    rot = _rot(befunde)
    assert rot and "keine_zeilen" in rot[0]["text"], befunde


def test_o2_blockiert_bleibt_rot(monkeypatch):
    befunde = _o2_fall(monkeypatch, "blockiert", [], status=403)
    rot = _rot(befunde)
    assert rot and "blockiert" in rot[0]["text"], befunde


# ----------------------------------------------------------------------
# Geräteliste des Laufs
# ----------------------------------------------------------------------

def test_nicht_in_liste_ist_luecke_nur_bei_voller_liste(monkeypatch):
    gestern = [_zeile("o2", "Gerät Weg", 128, "schwarz", "O2 Mobile S")]
    heute = [_zeile("o2", "Gerät Da", 128, "schwarz", "O2 Mobile S",
                    preis="19.99")]
    voll = {"o2": {"modelle_soll": 1, "modelle_liste": ["Gerät Da"]}}
    befunde = _regel7(monkeypatch, gestern, heute, voll)
    assert not _rot(befunde), befunde
    assert _luecken(befunde, "nicht in der Geräteliste")
    # Teilliste (Länge != Soll) belegt nichts.
    teil = {"o2": {"modelle_soll": 71, "modelle_liste": ["Gerät Da"]}}
    befunde = _regel7(monkeypatch, gestern, heute, teil)
    assert _rot(befunde), befunde


def test_widerspruechliche_ausgaenge_bleiben_rot(monkeypatch):
    gestern = [_zeile("Telekom", "Gerät A", 256, "schwarz",
                      "MagentaMobil M")]
    eintrag = {"geraet": "Gerät A", "tarif_name": "MagentaMobil M",
               "kundengruppe": "Standard", "speicher_gb": 256,
               "farbe": "schwarz", "zahlweise": "Raten 24 Monate",
               "laufzeit_monate": "24", "grund": "x"}
    teile = {"telekom": {"ausgaenge": [
        {**eintrag, "ausgang": "kein_angebot"},
        {**eintrag, "ausgang": "blockiert"}]}}
    befunde = _regel7(monkeypatch, gestern, [], teile)
    rot = _rot(befunde)
    assert rot and "widersprüchliche" in rot[0]["text"], befunde


# ----------------------------------------------------------------------
# Leser: Ausgänge und Inventar entstehen wirklich
# ----------------------------------------------------------------------

def test_telekom_leser_fuehrt_inventar_und_ausgaenge(monkeypatch):
    telekom_lauf = _lade("telekom_lauf_ausgaenge_test",
                         "telekom_lauf.py")
    staat = {"productDetailed": {
        "selectedAttributes": [
            {"name": "storage", "label": "256 GB"},
            {"name": "colour", "label": "Olive"}],
        # Günstiges Gerät: Die Seite nennt zu Recht keine Raten.
        "installmentConfiguratorItems": {"0": [{"basePrice": "49\u00a0€"}]},
        "productDetailsData": {
            "contextBar": {"selectedTariff": {
                "id": "MF_1", "name": "MagentaMobil S Young"}},
            "groups": {
                "storage": [{"label": "256 GB", "enabled": True}],
                "colour": [{"label": "Olive", "enabled": True},
                           {"label": "Grau", "enabled": False}]},
            "totalPrices": [
                {"id": "MF_1-MRC-Price", "priceType": "recurringFee",
                 "discountedValue": 24.95}],
        }}}
    monkeypatch.setattr(telekom_lauf.telekom, "zustand",
                        lambda html: staat)
    lauf = telekom_lauf.Lauf("Test")
    zeilen = telekom_lauf._telekom_seite(
        "<html/>", "https://example.invalid/", "MF_1", "S Young",
        lauf, "motorola signature 27", "motorola-signature-27")
    assert zeilen == []
    assert lauf.varianten[0]["speicher_angeboten"] == [256]
    assert lauf.varianten[0]["speicher_ausgewaehlt"] == 256
    assert lauf.varianten[0]["farben_nicht_vorraetig"] == ["Grau"]
    assert {a["zahlweise"] for a in lauf.ausgaenge
            if a["ausgang"] == "kein_angebot"} == {
        "Raten 12 Monate", "Raten 24 Monate", "Raten 36 Monate"}


def test_telekom_luecken_praefix_trennt_modelle():
    browser = _lade("telekom_browser_ausgaenge_test",
                    "telekom_browser.py")
    assert browser._ist_modell_luecke(
        "Telekom motorola signature 27 S Young: x",
        "motorola signature 27")
    assert not browser._ist_modell_luecke(
        "Telekom motorola signature 27 S Young: x",
        "motorola signature")
    assert browser._ist_young_luecke(
        "Telekom motorola signature 27 S Young: x",
        "motorola signature 27")
    # Standard- und Young-Einträge ersetzen einander nicht.
    alt = [{"geraet": "A", "kundengruppe": "Standard",
            "ausgang": "fehler"},
           {"geraet": "A", "kundengruppe": "young",
            "ausgang": "fehler"}]
    frisch = [{"geraet": "A", "kundengruppe": "young",
               "ausgang": "kein_angebot"}]
    final = browser.eintraege_zusammenfuehren(alt, frisch, {"A"}, True)
    assert {e["kundengruppe"] for e in final} == {"Standard", "young"}
    assert [e for e in final
            if e["kundengruppe"] == "young"][0]["ausgang"] == \
        "kein_angebot"


def test_congstar_leser_fuehrt_varianten_inventar():
    congstar_lauf = _lade("congstar_lauf_ausgaenge_test",
                          "congstar_lauf.py")
    roh = [{"titel": "Google Pixel 11 Pro XL 256 GB fog",
            "speicher_gb": 256, "farbe": "fog",
            "tarif_name": "Allnet Flat M", "laufzeit_monate": 24}]
    inventar = congstar_lauf.varianten_inventar(roh, URL_PIXEL)
    assert inventar["speicher_angeboten"] == [256]
    assert inventar["varianten"] == [
        {"speicher_gb": 256, "farbe": "fog"}]
    assert inventar["kombinationen"][0]["tarif_name"] == \
        "Allnet Flat M"


def test_o2_leser_fuehrt_ausgang_je_option():
    from telco_radar.collect.geraete import o2

    pv = {
        "hardware": {"offerName":
                     "privatkunden-apple-iphone-16-pro-128gb-"
                     "titan-schwarz-erneuert-b-24xhigh"},
        "tariff": {
            "tariffOptions": [
                {"displayValue": "O₂ Mobile S", "disabled": True},
                {"displayValue": "O₂ Mobile M", "disabled": False,
                 "selected": True, "monthlyCharges": "38.99"}],
            "tariffDurationOptions": [
                {"displayValue": "Monate 24", "selected": True}]},
    }
    basis = {"strukturierter_name": "Apple iPhone 16 Pro (gebraucht)"}
    zaehler: dict = {}
    # Ohne bestandene Probe (_gemessen scheitert an der Attrappe)
    # ist die angebotene Option eine Leserlücke, die deaktivierte
    # ein belegter Wegfall - beides namentlich, nicht nur gezählt.
    o2.saetze_aus_konfiguration(pv, basis, None, URL_O2, zaehler)
    ausgaenge = {(a["tarif_name"], a["ausgang"])
                 for a in zaehler["ausgaenge"]}
    assert ("O₂ Mobile S (24 Mon.)", "kein_angebot") in ausgaenge
    assert ("O₂ Mobile M (24 Mon.)", "keine_zeilen") in ausgaenge
    assert all(a["speicher_gb"] == 128
               for a in zaehler["ausgaenge"])
    assert all(a["laufzeit_monate"] == 24
               for a in zaehler["ausgaenge"])
