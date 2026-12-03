"""Gegenprobe-Bild zeigt Gerät, Speicher, Tarif, Raten und den GANZEN Preisbereich.

Befund 22.11.2026: o2 lud 1143 Bilder hoch, die Seite zählte „0 mit Bild“, congstar
83 von 396. Gründe (Live-Messung der Seitenmaße, o2 iPhone 14, congstar iPhone Air):

- o2: Der Preisbereich steckt in einer 2859 px hohen Spalte; nur deren drei
  Beschriftungen kamen ins Bild, die Beträge rechts nicht (Bild bei 1180 px
  abgeschnitten). Die Speicherkachel trägt ein durchsichtiges ``input`` über sich:
  ``elementFromPoint`` traf es, das Merkmal galt als „verdeckt“. Die Ratenkachel liegt
  1600 px unter der Überschrift und fiel aus dem 1900-px-Rechteck.
- congstar: Überschrift (y 158) bis Preiskasten (y 1895) sind 2072 px; das fernste
  Merkmal, das Gerät, fiel heraus (260 von 372 Bildern ohne Gerät).

Die Seiten hier sind nach den gemessenen Rechtecken gebaut (keine echten Anbieterseiten:
deren Stile laden offline nicht), die Bildlogik läuft im echten Chromium.
"""

from __future__ import annotations

import io
from datetime import date

import pytest
from PIL import Image

from telco_radar.beleg_bogen import Kachel, baue_boegen
from telco_radar.beleg_regeln import BOGEN_MAX_HOEHE, bogen_dateiname
from telco_radar.collect.geraete import gegenprobe_bild as bild
from telco_radar.collect.geraete import gegenprobe_wege as wege

ANKER = wege.WEGE["o2"].bild_anker
GELESEN = (
    "Dein Angebot Gerät monatlich: 30,00 € Tarif monatlich: 19,99 € "
    "einmalig gesamt: 47,98 €"
)
ALLE = ["Gerät", "Speicher", "Tarif", "Raten", "Preis"]
ORANGE = (255, 159, 74)
ROT = (200, 0, 0)


def _satz(raten: int = 24) -> dict:
    return {
        "id": f"buendel--o2--apple-iphone-14-128gb-schwarz--o2-mobile-s--{raten}m",
        "sku_id": "apple-iphone-14-128gb-schwarz",
        "tarif_name": "O2 Mobile S mit 15 GB+ (24 Mon.)",
        "laufzeit_monate": raten,
        "geraet_monatsrate": 30.0,
    }


def seite_o2(
    *, titel: bool = True, schalter: str = "label", raten_gewaehlt: int = 24
) -> str:
    """o2-Produktseite nach den Messwerten vom 22.11.2026 (Dokument-Koordinaten):
    Überschrift (120, 209), Speicherkachel (531, 497), Tarif (144, 1085), Ratenkachel
    (144, 2082), Preisspalte 925/309, 411 × 2859 mit der Karte 941/309, 379 × 486.
    ``schalter``: ``label`` = durchsichtiges Eingabefeld der Kachel über ihr (echt),
    ``fremd`` = ein fremdes Eingabefeld, das die Kachel überdeckt."""
    ueber = (
        '<input type="radio" id="s0" name="storage" checked style="position:absolute;'
        'left:0;top:0;width:355px;height:93px;opacity:0;z-index:3;margin:0">'
    )
    if schalter == "fremd":
        ueber = (
            '<input type="text" style="position:absolute;left:0;top:0;width:355px;'
            'height:93px;z-index:3;margin:0;border:0;background:#fff">'
            '<input type="radio" id="s0" name="storage" checked style="opacity:0">'
        )
    h1 = (
        '<h1 style="position:absolute;left:120px;top:209px;width:1200px;height:77px;'
        'margin:0"><span>Apple iPhone 14</span><br><small>Vertrag</small></h1>'
        if titel
        else ""
    )
    return f"""<html><body style="margin:0;font:16px sans-serif;position:relative;
width:1440px;height:3200px;background:#f3f3f5">{h1}
<section style="position:absolute;left:120px;top:309px;width:790px;height:632px;
 background:#fff"><h2 style="margin:12px 24px">1 Dein Gerät</h2>
 <div style="position:absolute;left:411px;top:40px;width:355px;height:60px">
  <span>Farbe: mitternacht</span>
  <label><input type="radio" name="farbe" checked> </label></div>
 <div style="position:absolute;left:411px;top:188px;width:355px;height:125px">
  <span>Speicher:</span>
  <div style="position:absolute;left:0;top:33px;width:355px;height:93px;
   border:2px solid #05f">{ueber}
   <label for="s0"><span>128 GB</span></label>
   <div>ab 49,99 € /Monat</div></div></div></section>
<section style="position:absolute;left:120px;top:1000px;width:790px;height:200px;
 background:#fff"><h2 style="margin:12px 24px">2 Dein Tarif</h2>
 <ul style="position:absolute;left:24px;top:85px;margin:0;padding:0;list-style:none">
  <li><label><input type="radio" name="tarif" checked> <strong>O2 Mobile S</strong>
   15 GB+</label></li>
  <li><label><input type="radio" name="tarif"> <strong>O2 Mobile M</strong>
   30 GB+</label></li></ul></section>
<div style="position:absolute;left:144px;top:1976px;width:741px;height:90px;
 background:#fff"><label><input type="radio" name="payment-plans"
 {"checked" if raten_gewaehlt == 36 else ""}>
 <div>36 Monate</div></label></div>
<div style="position:absolute;left:144px;top:2082px;width:741px;height:92px;
 background:#fff"><label><input type="radio" name="payment-plans"
 {"checked" if raten_gewaehlt == 24 else ""}>
 <div>24 Monate</div></label></div>
<div id="spalte" style="position:absolute;left:925px;top:309px;width:411px;
 height:2859px"><div style="position:absolute;left:16px;top:0;width:379px;
  height:486px;background:#fff"></div>
 <h2 style="position:absolute;left:40px;top:0;margin:24px 0">Dein Angebot</h2>
 <div style="position:absolute;left:40px;top:80px;width:331px;display:flex;
  justify-content:space-between"><span>Gerät monatlich:</span><span>30,00 €</span></div>
 <div style="position:absolute;left:40px;top:104px;width:331px;display:flex;
  justify-content:space-between"><span>Tarif monatlich:</span><span>19,99 €</span></div>
 <div style="position:absolute;left:40px;top:200px;width:331px;display:flex;
  justify-content:space-between"><b>einmalig gesamt:</b>
  <b style="color:rgb(200,0,0);font-size:32px">47,98 €</b></div>
 <div style="position:absolute;left:40px;top:300px;width:331px;height:50px;
  background:rgb(255,159,74)">In den Warenkorb</div></div>
</body></html>"""


def _aufnahme(chromium, html: str, satz: dict | None = None) -> bild.Aufnahme:
    s = chromium.new_page(viewport={"width": 1440, "height": 1000})
    s.set_content(html)
    try:
        return bild.aufnehme(s, satz or _satz(), ANKER, gelesen=GELESEN)
    finally:
        s.close()


def _anzahl_in(
    bild_: Image.Image, farbe: tuple[int, int, int], toleranz: int = 40
) -> int:
    return sum(
        1
        for p in getattr(bild_, "get_flattened_data", bild_.getdata)()
        if all(abs(a - b) <= toleranz for a, b in zip(p, farbe, strict=True))
    )


def _anzahl(png: bytes, farbe: tuple[int, int, int], toleranz: int = 40) -> int:
    return _anzahl_in(Image.open(io.BytesIO(png)).convert("RGB"), farbe, toleranz)


def test_alle_fuenf_merkmale_stehen_im_bild(chromium):
    """Rot vorher: Speicher „verdeckt“ (Eingabefeld der Kachel), Raten und Gerät
    fielen aus dem 1900-px-Rechteck."""
    a = _aufnahme(chromium, seite_o2())
    assert a.bild is not None and a.grund is None
    assert a.ohne == [], a.befund
    assert a.zeigt == ALLE


def test_der_preisbereich_ist_mit_seinen_betraegen_im_bild(chromium):
    """Rot vorher: bei einer seitenhohen Spalte kamen nur die Beschriftungen ins Bild,
    die rechte Spalte mit den Beträgen und der Warenkorb-Knopf nicht."""
    a = _aufnahme(chromium, seite_o2())
    assert _anzahl(a.bild, ROT) >= 150, "Betrag „47,98 €“ fehlt im Bild"
    assert _anzahl(a.bild, ORANGE) >= 500, "Warenkorb-Knopf fehlt im Bild"
    rechts = Image.open(io.BytesIO(a.bild)).convert("RGB")
    rand = rechts.crop((rechts.width - 6, 0, rechts.width, rechts.height))
    assert _anzahl_in(rand, ORANGE) == 0, "Der Knopf läuft über den Bildrand"


def test_das_bild_bleibt_klein(chromium):
    a = _aufnahme(chromium, seite_o2())
    breite, hoehe = Image.open(io.BytesIO(a.bild)).size
    assert breite <= 800
    assert hoehe <= 1100
    assert len(a.bild) <= 80_000


def test_ein_fremdes_eingabefeld_ueber_der_kachel_verdeckt_sie_weiterhin(chromium):
    """Gegenprobe zum Eingabefeld der Kachel: ein Feld, das nicht zur Beschriftung der
    Kachel gehört, deckt sie wirklich zu."""
    a = _aufnahme(chromium, seite_o2(schalter="fremd"))
    assert "Speicher" in a.ohne and "Speicher" not in a.zeigt
    assert a.befund["Speicher"] == "verdeckt"
    assert {"Gerät", "Tarif", "Raten", "Preis"} <= set(a.zeigt)


def test_ohne_ueberschrift_ist_das_geraet_nicht_im_bild(chromium):
    a = _aufnahme(chromium, seite_o2(titel=False))
    assert "Gerät" in a.ohne and "Gerät" not in a.zeigt
    assert {"Speicher", "Tarif", "Raten", "Preis"} <= set(a.zeigt)


def test_eine_andere_ratenzahl_ist_nicht_gezeigt(chromium):
    """Gewählt sind 36 Monate, das Bündel hat 24: kein Beleg für diese Zeile."""
    a = _aufnahme(chromium, seite_o2(raten_gewaehlt=36))
    assert "Raten" in a.ohne and "Raten" not in a.zeigt
    assert {"Gerät", "Speicher", "Tarif", "Preis"} <= set(a.zeigt)


def test_zeigt_nennt_nur_was_im_bild_steht(chromium):
    """Jedes Merkmal in ``zeigt`` hat eine eigene Scheibe, die es ganz enthält."""
    a = _aufnahme(chromium, seite_o2())
    gezeigt = {m for s in a.scheiben for m in s.namen}
    assert set(a.zeigt) <= gezeigt
    preis = next(s for s in a.scheiben if "Preis" in s.namen)
    assert preis.rechteck["x"] + preis.rechteck["w"] >= 1320, "Wertespalte fehlt"


SEITE_CONGSTAR = """<html><body style="margin:0;font:16px sans-serif;width:1440px;
height:6200px;position:relative;background:#111;color:#fff">
<h1 style="position:absolute;left:24px;top:158px;width:463px;height:76px;margin:0;
 text-transform:uppercase;background:#ff0;color:#000">Apple iPhone Air</h1>
<div style="position:absolute;left:24px;top:410px;width:300px;height:60px">
 <span>Speicher: <b>512 GB</b></span><br>
 <button aria-pressed="false"><span>256 GB</span></button>
 <button aria-pressed="true"><span>512 GB</span></button></div>
<div style="position:absolute;left:497px;top:1262px;width:417px;height:185px;
 background:#6cf;color:#000"><label><input type="radio" name="r" checked>
 <b>24 mtl. Zahlungen</b></label><div>Monatliche Kosten 39,00 €</div></div>
<div style="position:absolute;left:64px;top:1739px;width:417px;height:119px;
 background:#6cf;color:#000"><label><input type="radio" name="t" checked>
 <b>15 GB</b> Allnet Flat XS</label></div>
<div style="position:absolute;left:1034px;top:150px;width:382px;height:5800px">
 <p style="margin:0;height:0;overflow:hidden">Sidebar</p>
 <div style="position:sticky;top:150px;width:319px;height:335px;background:#333">
  <p>Monatliche Kosten 54,00 €</p><p>in den ersten 24 Monaten</p>
  <p>Summe einmalig <b>89,00 €</b></p></div></div>
</body></html>"""
ANKER_CONGSTAR = wege.WEGE["congstar"].bild_anker


def test_congstar_ueberschrift_und_haftende_preisspalte_im_selben_bild(chromium):
    """Rot vorher: Überschrift (y 158) bis Preiskasten (y 1895 nach dem Rollen) sind
    2072 px, das Gerät fiel heraus (260 von 372 Bildern ohne Gerät)."""
    satz = {
        "id": "buendel--congstar--apple-iphone-air-512gb-schwarz--allnet-flat-xs--24m",
        "sku_id": "apple-iphone-air-512gb-schwarz",
        "tarif_name": "Allnet Flat XS",
        "laufzeit_monate": 24,
        "geraet_monatsrate": 39.0,
    }
    s = chromium.new_page(viewport={"width": 1440, "height": 1000})
    s.set_content(SEITE_CONGSTAR)
    s.evaluate("window.scrollTo(0, 1713)")
    try:
        a = bild.aufnehme(
            s,
            satz,
            ANKER_CONGSTAR,
            gelesen="Monatliche Kosten 54,00 € Summe einmalig 89,00 €",
        )
    finally:
        s.close()
    assert a.ohne == [], a.befund
    assert a.zeigt == ALLE
    breite, hoehe = Image.open(io.BytesIO(a.bild)).size
    assert breite <= 800 and hoehe <= 1100


def test_der_bogen_nimmt_das_neue_bild_an(chromium, tmp_path):
    """Gegenprobe zu ``_verdeckt``: ein zusammengesetztes Bild ist kein „Kopfband“."""
    a = _aufnahme(chromium, seite_o2())
    datei = tmp_path / "bild.webp"
    datei.write_bytes(a.bild)
    boegen, protokoll = baue_boegen(
        "apple-iphone-14-128gb",
        "o2",
        date(2026, 11, 22),
        [Kachel("0123456789ab", datei, "O2 Mobile S · 24 Raten")],
        tmp_path,
    )
    assert protokoll == [] and len(boegen) == 1


def _kacheln(n: int, hoehe: int, ordner) -> list[Kachel]:
    out = []
    for i in range(n):
        datei = ordner / f"b{i}.png"
        Image.new("RGB", (800, hoehe), "white").save(datei)
        out.append(Kachel(f"{i:012x}", datei, f"Tarif {i} · 24 Raten"))
    return out


def test_die_groessten_bilder_treiben_die_boegen_nicht_ueber_die_grenzen(tmp_path):
    """Streifen im größten erlaubten Maß (800 × 1100): die Höhe des Bogens ist nie der
    Grund für einen weiteren Bogen, nur der Dateiname (200 Zeichen) setzt die Grenze."""
    hoch = bild.HOEHE_BILD_PX
    assert hoch <= 1100
    geraet, anbieter, tag = (
        "samsung-galaxy-s26-ultra-1024gb",
        "congstar",
        date(2026, 11, 22),
    )
    ids = [f"{i:012x}" for i in range(40)]
    je_name = max(
        n for n in range(1, 40) if _name_passt(geraet, anbieter, tag, ids[:n])
    )
    kacheln = _kacheln(je_name + 1, hoch, tmp_path)
    boegen, protokoll = baue_boegen(geraet, anbieter, tag, kacheln, tmp_path)
    assert protokoll == []
    assert [len(b.beleg_ids) for b in boegen] == [je_name, 1]
    streifen = 44 + hoch + 6
    assert je_name * streifen <= BOGEN_MAX_HOEHE


def _name_passt(geraet, anbieter, tag, kennungen) -> bool:
    try:
        bogen_dateiname(geraet, anbieter, tag, 800, 1150, kennungen)
    except ValueError:
        return False
    return True


def test_scheiben_gruppieren_nahes_und_trennen_fernes():

    def kasten(y: int) -> dict:
        return {"x": 100, "y": y, "w": 300, "h": 40}

    gefunden = {
        "preis": {"x": 900, "y": 300, "w": 380, "h": 480},
        "merkmale": {
            "Gerät": kasten(200),
            "Speicher": kasten(260),
            "Tarif": kasten(1000),
            "Raten": kasten(2000),
        },
    }
    gruppen, preis = bild.plane_scheiben(gefunden)
    assert gruppen == [["Gerät", "Speicher"], ["Tarif"], ["Raten"]]
    assert preis == gefunden["preis"]


def test_klein_haelt_die_hoehengrenze(chromium):
    puffer = io.BytesIO()
    Image.new("RGB", (800, 3000), "white").save(puffer, "PNG")
    webp = bild.klein(puffer.getvalue(), bild.HOEHE_BILD_PX)
    assert Image.open(io.BytesIO(webp)).height <= bild.HOEHE_BILD_PX


@pytest.mark.parametrize("raten", [24, 36])
def test_je_ratenzahl_ein_eigenes_bild(chromium, raten):
    a = _aufnahme(chromium, seite_o2(raten_gewaehlt=raten), _satz(raten))
    assert a.zeigt == ALLE


def _mit_fremdem_tarifpreis(html: str) -> str:
    """Die Kachel des anderen Tarifs nennt ihren Monatspreis (o2-Tarifkarten)."""
    return html.replace(
        "30 GB+</label></li>", "30 GB+</label> <span>ab 29,99 € / Monat</span></li>"
    )


def test_fremder_monatspreis_in_einer_kachelscheibe_ist_ein_widerspruch(chromium):
    """Rot vorher: nur die Preisscheibe suchte den Widerspruch; ein fremder
    Monatspreis neben dem Tarif im selben Bild ging durch."""
    a = _aufnahme(chromium, _mit_fremdem_tarifpreis(seite_o2()))
    assert len(a.scheiben) > 1
    assert bild.WIDERSPRUCH in a.ohne, (a.zeigt, a.ohne)
    assert a.befund[bild.WIDERSPRUCH].startswith("ab 29,99")


def test_derselbe_preis_in_der_kachel_ist_kein_widerspruch(chromium):
    """Gegenprobe: der eigene Monatspreis in einer Kachel stört nicht."""
    html = seite_o2().replace(
        "30 GB+</label></li>", "30 GB+</label> <span>47,98 € / Monat</span></li>"
    )
    a = _aufnahme(chromium, html)
    assert bild.WIDERSPRUCH not in a.ohne
    assert a.zeigt == ALLE


def test_montage_traegt_ihre_beschriftung_und_trennlinien(chromium):
    """Rot vorher: 16 px Grau ohne Beschriftung, nichts sagte „zusammengesetzt“."""
    a = _aufnahme(chromium, seite_o2())
    n = len(a.scheiben)
    assert n > 1
    assert a.ausschnitte == n
    px = Image.open(io.BytesIO(a.bild)).convert("RGB")
    unten = px.crop((0, px.height - 20, px.width, px.height))
    dunkel = sum(1 for p in _punkte(unten) if sum(p) < 150)
    hell = sum(1 for p in _punkte(unten) if sum(p) > 600)
    assert dunkel > 0.6 * unten.width * unten.height, "Beschriftungsband fehlt"
    assert hell > 50, "Schrift im Beschriftungsband fehlt"
    schwarz = sum(1 for p in _punkte(px) if sum(p) < 60)
    assert schwarz > px.width, "Trennlinien fehlen"


def _punkte(img: Image.Image):
    return getattr(img, "get_flattened_data", img.getdata)()


def test_ein_einzelbild_hat_keine_beschriftung_und_keine_scheiben(chromium):
    html = """<html><body style="margin:0;font:16px sans-serif;width:1440px;
height:900px;position:relative"><h1 style="position:absolute;left:20px;top:20px;
margin:0">Apple iPhone 14</h1>
<div style="position:absolute;left:20px;top:100px">Speicher: <label><input
 type="radio" name="s" checked> 128 GB</label></div>
<div style="position:absolute;left:20px;top:180px"><label><input type="radio"
 name="t" checked> <strong>O2 Mobile S</strong></label></div>
<div style="position:absolute;left:20px;top:240px"><label><input type="radio"
 name="r" checked> <div>24 Monate</div></label></div>
<div style="position:absolute;left:600px;top:100px;width:411px;height:300px">
<h2>Dein Angebot</h2><div>Gerät monatlich: 30,00 €</div>
<b>einmalig gesamt: 47,98 €</b></div></body></html>"""
    a = _aufnahme(chromium, html)
    assert len(a.scheiben) == 1 and a.ausschnitte == 0


def test_die_zeile_nennt_die_montage():
    from telco_radar import gegenprobe as gp
    from telco_radar.report import geraete_belegbild as belegbild

    e = gp.Ergebnis(
        datum="2026-11-22",
        buendel_id="buendel--o2--apple-iphone-14-128gb-schwarz--x--24m",
        anbieter="o2",
        status=gp.BESTAETIGT,
        anlass=gp.ANLASS_AENDERUNG,
        bild="https://x/y.webp",
        bild_zeigt=ALLE,
        bild_ohne=[],
        bild_scheiben=5,
    )
    assert belegbild.konfig(e)[0]["scheiben"] == 5
    ohne = gp.Ergebnis(**{**e.__dict__, "bild_scheiben": None})
    assert belegbild.konfig(ohne)[0]["scheiben"] is None


def test_lesung_traegt_die_zahl_der_ausschnitte(chromium, monkeypatch):
    from telco_radar.collect.geraete import gegenprobe_browser as gbr

    assert "bild_scheiben" in gbr.Lesung.__dataclass_fields__
    s = chromium.new_page(viewport={"width": 1440, "height": 1000})
    s.set_content(seite_o2())
    try:
        text = "Dein Angebot\n" + GELESEN
        monkeypatch.setattr(bild, "text_von", lambda *_: text)
        monkeypatch.setattr(bild, "sichtbares_html", lambda *_: "")
        les = bild.lesung(s, _satz(), ((ANKER,), ANKER), "", False)
    finally:
        s.close()
    assert les.bild_scheiben and les.bild_scheiben > 1


def test_scheiben_zu_verschiedenen_zustaenden_werden_nicht_zusammengesetzt(chromium):
    """Rot vorher: nach dem Rollen zur Ratenkachel ist die Speicherwahl zurückgenommen;
    das Bild zeigte sie trotzdem als gewählt neben Raten und Preis."""
    html = seite_o2().replace(
        "</body>",
        """<script>addEventListener('scroll', () => { if (scrollY > 1500) {
 document.getElementById('s0').checked = false; } });</script></body>""",
    )
    a = _aufnahme(chromium, html)
    assert "Speicher" in a.ohne and "Speicher" not in a.zeigt
    assert "änderte" in a.befund["Speicher"]
    assert {"Gerät", "Tarif", "Raten", "Preis"} <= set(a.zeigt)


def test_ein_preis_der_sich_waehrend_der_aufnahme_aendert_ist_nicht_gezeigt(chromium):
    html = seite_o2().replace(
        "</body>",
        """<script>addEventListener('scroll', () => { if (scrollY > 1500) {
 document.querySelector('#spalte b[style]').textContent = '99,00 €'; } });
</script></body>""",
    )
    a = _aufnahme(chromium, html)
    assert "Preis" in a.ohne and "Preis" not in a.zeigt


def _bildzeile(scheiben: int | None) -> str:
    from jinja2 import Environment, FileSystemLoader, select_autoescape

    from telco_radar.report import html

    env = Environment(
        loader=FileSystemLoader(html._TEMPLATES), autoescape=select_autoescape()
    )
    macro = env.get_template("_geraete_preisbeleg.html.j2").module.bildzeile
    konfig = {
        "url": "https://x/y.webp",
        "ausschnitt": None,
        "datum": "22.11.2026",
        "art": "Gegenprobe",
        "zeigt": "Gerät, Preis",
        "ohne": "",
        "nur_preis": False,
        "ordnet_zu": True,
        "scheiben": scheiben,
    }
    return str(macro({"konfig": konfig}, "alt"))


def test_die_bildzeile_nennt_die_montage_nur_bei_einer_montage():
    assert "aus 5 Ausschnitten zusammengesetzt" in _bildzeile(5)
    assert "zusammengesetzt" not in _bildzeile(None)
