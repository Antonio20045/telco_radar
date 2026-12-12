"""Katalog D auf der TCO-Tafel (QA-Befunde S2, S4, S12 vom 04.09.2026).

Dieselbe Fixture wie `test_geraete_tco_zustand._baue` (geraete_db.json,
geraete_tco.json, tarife.jsonl, geraete_preise.jsonl, drei Konfigdateien in
tmp_path). Gemessen wird am gerenderten HTML, weil die Woerter dort stehen.

Gelöscht am 12.12.2026, der Referenz-Test
(`test_die_referenzzeile_behauptet_keine_36_monate`; die o2-Terminologie
decken die übrigen Zeilen-Tests dieser Datei ab):
„Referenzrechnung aus SIM-only-Tarif und Barpreis ist ein Artefakt der
alten Klick-Methode; die Preis-Tabelle misst Vodafone-Bündel direkt und
trägt keine SIM-only-Referenzen – fehlt ein Vodafone-Bündel, steht die
benannte Fehllücke statt einer Näherung.“

Gelöscht am 12.12.2026, der 1&1-Dauer-Test
(`test_die_buendelkarte_nennt_die_wahre_dauer_und_die_richtigen_raten`):
„1&1 mit ungeteiltem Monatsbetrag für Tarif und Gerät gehört nicht zu den
sechs Anbietern der Preis-Tabelle; die Tabelle führt Tarif und Geräterate
getrennt, eine solche Zeile entsteht nicht mehr.“
"""

from __future__ import annotations

from bs4 import BeautifulSoup
from test_geraete_tco_zustand import _baue, _modell, lager, vorlage_text

from telco_radar.report import geraete_tco_grafik as grafik
from telco_radar.report import geraete_tco_karten as karten


def test_der_hersteller_steht_nicht_zweimal_im_titel():
    assert karten.titel("Xiaomi", "Xiaomi 17 512 GB") == "Xiaomi 17 512 GB"
    assert (
        karten.titel("Nothing", "Nothing Phone (3) 256 GB")
        == "Nothing Phone (3) 256 GB"
    )
    assert karten.titel("Apple", "iPhone 15 128 GB") == "Apple iPhone 15 128 GB"
    assert karten.titel("", "iPhone 15 128 GB") == "iPhone 15 128 GB"
    assert _modell()["titel"] == "Apple iPhone 15 128 GB"


def test_das_euro_delta_steht_am_g1_balken():
    """S4 / C.1: dieselbe Zahl wie auf der Karte, in der Grafik."""
    modell = _modell()
    neu = next(
        k for k in modell["karten"] if k["anbieter"] == "o2" and k["zustand"] == "neu"
    )
    svg = grafik.balken(modell)
    assert neu["delta"]["guenstiger"]
    erwartet = (
        f'<tspan class="gr-g1-delta">−{grafik.euro(neu["delta"]["abstand"])}</tspan>'
    )
    assert erwartet in svg
    assert svg.count("gr-g1-delta") == 1


def test_die_tafel_spricht_katalog_d(tmp_path):
    """Seit 10.10.2026 steht die Bündelliste nicht mehr auf der Seite; die
    Zeilen prüft das Fragment, ihren Modellnamen trägt sein Startmodell."""
    s = _baue(tmp_path)
    tafel = s.select_one("#tafel-tco")
    antwort = tafel.select_one(".gr-zr-antwort")
    assert antwort is not None, "der Antwort-Satz fehlt"
    assert "Kosten über 24 Monate" in " ".join(
        antwort.get_text(" ", strip=True).split()
    )
    kopie = BeautifulSoup(str(tafel), "html.parser")
    for d in kopie.select("details.gr-zr-rechnung"):
        d.decompose()
    tafel_text = kopie.get_text(" ")
    assert (
        "Kosten über 24 Monate" in tafel_text
        and "TCO-24" not in tafel_text
        and "TCO-36" not in tafel_text
        and "Gesamtkosten" not in tafel_text
    )
    assert tafel.select_one("#gr-bnd-titel") is None
    assert tafel.select_one("select[data-sortiere]") is None
    assert tafel.select_one("select[data-anbieterfilter]") is None
    zeilen = lager(tmp_path)
    modell_id = zeilen["data-modell"]
    zeile = s.select_one(f'tr[data-modell="{modell_id}"]')
    assert zeile is not None and zeile["data-s-geraet"] == "Apple iPhone 15 128 GB"
    zellen = zeilen.select("#gr-bndliste .gr-bnd-tco")
    assert zellen, "das Startmodell trägt keine Bündelzeile"
    for zelle in zellen:
        text = zelle.get_text(" ", strip=True)
        assert "€" in text and "Kosten über 24 Monate" in text, text
    o2 = zeilen.select_one('.gr-bnd[data-anbieter="o2"][data-zustand="neu"]')
    bau = vorlage_text(o2.select_one(".gr-kk-bau"))
    assert "720,00 € in 24 Raten à 30,00 €" in bau
    assert "(0 %)" not in vorlage_text(tafel)
    assert "(0 %)" not in vorlage_text(zeilen)


def test_die_buendelkarte_nennt_einmalzahlung_und_bereitstellung(tmp_path):
    """S2-C (09.09.2026), gerettet am 12.12.2026: die BAU-Zeile nennt die
    Geräte-Einmalzahlung und den Anschlusspreis als eigene Posten hinter
    dem Monatsbetrag, klein und in derselben Zeile, kein Redesign. Der
    Test hing an der 1&1-Karte; die Preis-Tabelle führt Tarif und
    Geräterate aber getrennt und kennt keine 1&1-Zeile mehr. Dieselbe
    Benennung („Gerät einmalig … · Anschlusspreis …") trägt der
    Getrennt-Zweig der Vorlage, und die o2-Fixture liefert beide Werte
    (Zuzahlung 1,00 €, Anschlusspreis 39,99 €, beide Spalten der
    Tabelle) - geprüft wird jetzt die o2-Zeile.

    Die Leitzahl rechnet BEIDE mit - sonst wäre die Zahl neben der Zeile
    eine zweite Rechnung für dieselbe Karte: 24 x 14,99 Tarif + 24 x
    30,00 Rate + 1,00 + 39,99 = 1.120,75 € Kosten über 24 Monate.

    Seit 10.10.2026 steht die Bündelliste nicht mehr auf der Seite; geprüft
    wird das Fragment.
    """
    _baue(tmp_path)
    o2 = lager(tmp_path).select_one('.gr-bnd[data-anbieter="o2"][data-zustand="neu"]')
    assert o2 is not None, "die Fixture muss die o2-Zeile liefern"
    bau = vorlage_text(o2.select_one(".gr-kk-bau"))
    assert bau == (
        "monatlich 14,99 € · "
        "Gerät einmalig 1,00 € · "
        "720,00 € in 24 Raten à 30,00 € · "
        "Anschlusspreis 39,99 €"
    )
    text = vorlage_text(o2)
    assert "1.120,75 € Kosten über 24 Monate" in text
    assert "Kosten über 36 Monate" not in text


def test_nur_der_barpreis_traegt_das_ohne_vertrag_etikett(tmp_path):
    """28.09.2026: mobil fehlt der Spaltenkopf, deshalb steht vor dem
    Gerätepreis ohne Vertrag sein Name (CSS an `gr-bnd-bar--wert`). Eine
    Finanzierungssumme darf diese Klasse nicht tragen, sonst läse man
    „ohne Vertrag 613,00 € Finanzierung gesamt".

    Seit 10.10.2026 steht die Bündelliste nicht mehr auf der Seite; geprüft
    wird das Fragment.
    """
    _baue(tmp_path)
    zellen = lager(tmp_path).select(".gr-bnd .gr-bnd-bar")
    fin = [z for z in zellen if "Finanzierung gesamt" in z.get_text()]
    bar = [
        z
        for z in zellen
        if "Finanzierung gesamt" not in z.get_text()
        and z.get_text(strip=True).endswith("€")
    ]
    assert fin and bar, [z.get_text(" ", strip=True) for z in zellen]
    assert all("gr-bnd-bar--wert" not in z["class"] for z in fin)
    assert all("gr-bnd-bar--wert" in z["class"] for z in bar)
