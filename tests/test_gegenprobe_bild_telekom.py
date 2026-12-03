"""Telekom: das Gegenprobe-Bild zeigt den GANZEN Preis und die Tarifkachel.

Live-Abnahme 24.11.2026 (Bild der Gegenprobe vom 23.11., Release
``gegenprobe-2026-11-23-telekom``, 5 Ausschnitte): rechts stand ein grauer Streifen mit
den Beschriftungen „Einmalige Zahlung“ und „Gesamtpreis monatlich“, die Beträge darunter
waren halb abgeschnitten; der Tarif war eine 20 px hohe Zeile ohne Kachel.

Gründe (Messung der Live-Seite vom 24.11.2026, Dokument-Koordinaten):

- Die Seitenleiste ``aside`` ist 328 × 3861 px hoch und enthält die Tarifkachel
  (y 120, 212 hoch) und die Preiskarte (y 334, 235 hoch). Mit den Ankern „Einmalige
  Zahlung“, „Gesamtpreis monatlich“, „Tarif ändern“ war der kleinste Bereich die ganze
  Leiste; das Bild nahm nur die drei Beschriftungen, die Beträge darunter fielen heraus.
- Der Tarifname liegt in fünf ineinander gesteckten Hüllen gleicher Größe (148 × 20);
  die Kachel des Tarifs war darum nach vier Stufen noch die Zeile selbst.

Die Seite hier ist nach diesen Maßen gebaut (die Anbieterstile laden offline nicht), die
Bildlogik läuft im echten Chromium.
"""

from __future__ import annotations

import io

from PIL import Image

from telco_radar.collect.geraete import gegenprobe_bild as bild
from telco_radar.collect.geraete import gegenprobe_wege as wege

ANKER = wege.WEGE["telekom"].bild_anker
ANKER_VOR_24_11 = ("Einmalige Zahlung", "Gesamtpreis monatlich", "Tarif ändern")
GELESEN = (
    "Einmalige Zahlung 138,95 € inkl. Bereitstellung 39,95 € Gesamtpreis monatlich "
    "73,45 € Tarif ändern 49,95 €"
)
ALLE = ["Gerät", "Speicher", "Tarif", "Raten", "Preis"]
ROT = (200, 0, 0)
BLAU = (0, 80, 255)
ORANGE = (255, 159, 74)

SEITE = """<html><body style="margin:0;font:16px sans-serif;position:relative;
width:1440px;height:4200px;background:#f3f3f5">
<h2 style="position:absolute;left:543px;top:345px;width:433px;height:64px;margin:0">
 Apple iPhone 17</h2>
<section style="position:absolute;left:543px;top:713px;width:433px;height:134px;
 background:#fff"><h3 style="margin:8px">Speichergröße</h3>
 <button role="radio" aria-checked="true" style="width:96px;height:82px">256 GB</button>
 <button role="radio" aria-checked="false" style="width:96px;height:82px">512 GB
 <br>+ 250 €</button></section>
<section style="position:absolute;left:543px;top:1277px;width:433px;height:276px;
 background:#fff">
 <button role="radio" aria-checked="false" style="display:block;width:420px;
  height:80px">1.099 € Einmalpreis</button>
 <button role="radio" aria-checked="{36}" style="display:block;width:420px;
  height:84px">23,50 € mtl. x 36 +99 € Anzahlung</button>
 <button role="radio" aria-checked="false" style="display:block;width:420px;
  height:84px">35,50 € mtl. x 24 +99 € Anzahlung</button></section>
<aside style="position:absolute;left:1072px;top:120px;width:328px;height:3861px">
 <div style="width:328px;height:212px;background:#fff"><div id="step1">
  <section style="width:237px;height:166px;margin-left:74px"><div>
   <div class="mainContent" style="width:237px;height:72px"><small>UNSERE EMPFEHLUNG
    </small>
    <div style="width:237px;height:56px"><div style="width:148px;height:56px">
     <div style="height:36px;background:rgb(0,80,255);color:#fff">Unbegrenzt 49,95 €
     </div>
     <div style="width:148px;height:20px"><button style="width:148px;height:20px;
      border:0;padding:0;background:none"><div style="width:148px;height:20px">
      <div style="width:148px;height:20px"><span>MagentaMobil {tarif}</span></div>
      </div></button></div></div></div></div>
   <div style="height:93px"><div style="width:237px;height:21px;margin-top:72px">
    <button>Tarif ändern</button> <button>Tarif entfernen</button></div></div>
  </div></section></div></div>
 <div style="position:absolute;left:0;top:214px;width:328px;height:235px;
  background:#fff">
  <div style="display:flex;justify-content:space-between;padding:16px 16px 0">
   <div style="text-transform:uppercase;font-size:11px">Einmalige Zahlung</div>
   <div style="text-transform:uppercase;font-size:11px">Gesamtpreis monatlich
   </div></div>
  <div style="display:flex;justify-content:space-between;padding:8px 16px 0;
   font-size:28px;font-weight:bold"><span style="color:rgb(200,0,0)">138,95 €</span>
   <span style="color:rgb(200,0,0)">73,45 €</span></div>
  <div style="padding:0 16px;font-size:12px">inkl. Bereitstellung 39,95 €</div>
  <div style="margin:16px;height:48px;background:rgb(255,159,74)">In den Warenkorb
  </div><div style="padding:0 16px">Preisübersicht anzeigen</div></div>
 <div style="position:absolute;left:0;top:520px;width:328px;height:900px">
  Weitere Hinweise zum Angebot</div>
</aside></body></html>"""


def _seite(raten: int = 36, tarif: str = "M") -> str:
    gewaehlt = "true" if raten == 36 else "false"
    return SEITE.replace("{36}", gewaehlt).replace("{tarif}", tarif)


def _satz(tarif: str = "MagentaMobil M") -> dict:
    return {
        "id": "buendel--telekom--apple-iphone-17-256gb-lavendel--tk-m--36m",
        "sku_id": "apple-iphone-17-256gb-lavendel",
        "tarif_name": tarif,
        "laufzeit_monate": 36,
        "geraet_monatsrate": 23.5,
    }


def _aufnahme(chromium, html: str, anker=ANKER, satz: dict | None = None):
    s = chromium.new_page(viewport={"width": 1440, "height": 1000})
    s.set_content(html)
    try:
        return bild.aufnehme(s, satz or _satz(), anker, gelesen=GELESEN)
    finally:
        s.close()


def _anzahl(png: bytes, farbe: tuple[int, int, int], toleranz: int = 40) -> int:
    img = Image.open(io.BytesIO(png)).convert("RGB")
    daten = getattr(img, "get_flattened_data", img.getdata)()
    return sum(
        1
        for p in daten
        if all(abs(a - b) <= toleranz for a, b in zip(p, farbe, strict=True))
    )


def test_alle_fuenf_merkmale_stehen_im_bild(chromium):
    a = _aufnahme(chromium, _seite())

    assert a.bild is not None and a.grund is None
    assert a.ohne == [], a.befund
    assert a.zeigt == ALLE


def test_der_preis_steht_ganz_im_bild(chromium):
    """Rot vorher: die Beträge (rot) fehlten, es blieben nur die Beschriftungen."""
    a = _aufnahme(chromium, _seite())

    assert _anzahl(a.bild, ROT) >= 250, "Beträge „138,95 €“ und „73,45 €“ fehlen"
    assert _anzahl(a.bild, ORANGE) >= 500, "Warenkorb-Knopf fehlt im Bild"
    preis = next(s for s in a.scheiben if "Preis" in s.namen)
    assert preis.rechteck["h"] >= 150, preis.rechteck


def test_der_tarif_steht_mit_seiner_kachel_im_bild(chromium):
    """Rot vorher: der Tarif war die 20 px hohe Zeile, die Kopfzeile der Kachel
    („Unbegrenzt 49,95 €“, blau) fehlte."""
    a = _aufnahme(chromium, _seite())

    assert _anzahl(a.bild, BLAU) >= 1000, "Kopfzeile der Tarifkachel fehlt im Bild"
    tarif = next(s for s in a.scheiben if "Tarif" in s.namen)
    assert tarif.rechteck["h"] >= 60, tarif.rechteck


def test_gegenprobe_die_alten_anker_schneiden_die_betraege_ab(chromium):
    """Gegenprobe zum Test: mit den Ankern vor dem 24.11.2026 zeigt dieselbe Seite die
    Beträge nicht; der Test misst also, was er behauptet."""
    a = _aufnahme(chromium, _seite(), anker=ANKER_VOR_24_11)

    assert _anzahl(a.bild, ROT) < 50


def test_gegenprobe_ein_anderer_tarif_ist_nicht_gezeigt(chromium):
    """Die Seite zeigt Tarif M, das Bündel hat L: das Bild belegt den Tarif nicht."""
    a = _aufnahme(chromium, _seite(), satz=_satz("MagentaMobil L"))

    assert "Tarif" in a.ohne and "Tarif" not in a.zeigt


def test_gegenprobe_eine_andere_ratenzahl_ist_nicht_gezeigt(chromium):
    a = _aufnahme(chromium, _seite(raten=24))

    assert "Raten" in a.ohne and "Raten" not in a.zeigt
    assert {"Gerät", "Speicher", "Tarif", "Preis"} <= set(a.zeigt)
