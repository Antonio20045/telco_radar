"""Zeitreihe: „nicht im Angebot“ ist eine Aussage, „nicht gemessen“ eine Lücke.

Befund der Live-Abnahme 24.11.2026 zum Galaxy S26 256 GB, Vodafone, Mobil M und L:
Vodafone blendet die Stufen seit 22.11. aus (`nicht_mehr_im_angebot_am`, Black Week).
Die Seite schrieb „Vodafone seit 22.11. nicht gemessen“ und zeigte in der Legende
weiter „zuletzt 1.516 €“. Richtig: gelesen wurde, das Angebot war weg, also „nicht im
Angebot seit 22.11.“ ohne Preis. Ohne Lesung bleibt es „nicht gemessen“ (Clean Code 4
und 6).
"""

from __future__ import annotations

import json
import re

import test_geraete_zeitreihe_ansicht as basis

from telco_radar.geraete_config import lade_katalog, lade_quellen
from telco_radar.report import geraete_view, geraete_zeitreihe

HEUTE = basis.HEUTE
LETZTER_ABRUF = "2026-09-14"
SEIT = "2026-09-16"
BLOECKE = ("fenster_html", "legende_html")


def _paar(tmp_path, feld: str | None) -> dict:
    root, state = basis.baue(tmp_path)
    datei = state / "geraete_tco.json"
    d = json.loads(datei.read_text("utf-8"))
    for b in d["buendel"]:
        if b["anbieter"] == "Vodafone":
            b["abgerufen_am"] = LETZTER_ABRUF
            if feld:
                b[feld] = SEIT
    datei.write_text(json.dumps(d), "utf-8")
    g = geraete_view.aufbereiten(
        state, lade_quellen(root), lade_katalog(root), heute=HEUTE
    )
    a = geraete_zeitreihe.aufbereiten(state, g["tco"], heute=HEUTE)
    return next(
        p
        for p in a["paare"]
        if p["modell"] == "apple-iphone-17-pro-256"
        and p["band"] == "xs"
        and p["laufzeit"] == 24
    )


def _eintrag(html: str, anbieter: str) -> str:
    """Der Legendeneintrag des Anbieters (`<span><i …></i>Name …</span>`)."""
    treffer = re.search(
        rf"<span><i style='[^']*'></i>{anbieter}\b.*?</span>(?=<span|</div>)", html
    )
    assert treffer, f"kein Legendeneintrag für {anbieter}"
    return treffer.group(0)


def test_ausgeblendetes_angebot_heisst_nicht_im_angebot_ohne_preis(tmp_path):
    paar = _paar(tmp_path, "nicht_mehr_im_angebot_am")
    assert "Vodafone" in paar["anbieter"], "Voraussetzung: Linie mit echten Punkten"
    for name in BLOECKE:
        html = paar[name]
        eintrag = _eintrag(html, "Vodafone")
        assert "nicht im Angebot seit 16.9." in eintrag, (name, eintrag)
        assert "€" not in eintrag, f"{name}: Preis neben ausgeblendetem Angebot"
        assert "zuletzt" not in eintrag
    satz = paar["fenster_html"]
    assert not re.search(r"Vodafone[^;.]*nicht gemessen", satz), (
        "ein gelesenes, ausgeblendetes Angebot ist nicht „nicht gemessen“"
    )
    assert re.search(r"Vodafone[^;]*nicht im Angebot[^;]*14\.9\.", satz)


def test_alle_fenster_tragen_dieselbe_aussage(tmp_path):
    paar = _paar(tmp_path, "nicht_mehr_im_angebot_am")
    fenster = [paar["fenster_html"]] + [w["html"] for w in paar["fenster_weitere"]]
    belegt = [h for h in fenster if "Vodafone" in h]
    assert belegt
    for html in belegt:
        assert "nicht im Angebot seit 16.9." in html
        assert "zuletzt 26 €" not in html


def test_gegenprobe_ohne_marke_bleibt_die_zahl_und_die_luecke(tmp_path):
    paar = _paar(tmp_path, None)
    eintrag = _eintrag(paar["legende_html"], "Vodafone")
    assert "zuletzt" in eintrag and "€" in eintrag
    assert "nicht im Angebot" not in paar["fenster_html"]
    assert re.search(r"Vodafone seit 15\.9\. nicht gemessen", paar["fenster_html"])


def test_nicht_gelesen_bleibt_nicht_gemessen_auch_mit_lieferbar_marke(tmp_path):
    """„Nicht lieferbar“ ist eine andere Aussage und wird hier nicht umgedeutet."""
    paar = _paar(tmp_path, "nicht_lieferbar_am")
    assert "nicht im Angebot" not in paar["fenster_html"]


def _endwerte(svg: str) -> list[str]:
    return re.findall(r"gr-zr-endwert'[^>]*>([^<]*)<", svg)


def test_das_etikett_am_kurvenende_nennt_keinen_preis_mehr(tmp_path):
    """Am rechten Bildrand stand „Vodafone 1.498 €“ ohne Datum: ein Preis, den es nicht
    mehr gibt. Jetzt „nicht im Angebot“ und „seit <Tag>“; die anderen Anbieter behalten
    ihren Endwert."""
    paar = _paar(tmp_path, "nicht_mehr_im_angebot_am")
    breit = paar["svg_breit"]
    assert "seit 16.9." in _endwerte(breit)
    assert re.search(r"gr-zr-mon'[^>]*>nicht im Angebot<", breit)
    anzahl = len(re.findall(r"gr-zr-name", breit))
    assert len(_endwerte(breit)) == anzahl, "jeder Anbieter hat genau eine Zeile"
    assert any("€" in w for w in _endwerte(breit)), (
        "andere Anbieter behalten ihren Preis"
    )
    assert "nicht im Angebot" not in paar["svg_schmal"], "schmal trägt die Legende"
    assert "seit 16.9." in paar["legende_html"]


def test_gegenprobe_etikett_ohne_marke_zeigt_den_preis(tmp_path):
    paar = _paar(tmp_path, None)
    assert not any(w.startswith("seit") for w in _endwerte(paar["svg_breit"]))
    assert "nicht im Angebot" not in paar["svg_breit"]
