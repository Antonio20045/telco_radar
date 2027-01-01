"""Gegenprobe: Dauerausfälle verdrängen keine fälligen, prüfbaren Bündel.

Prüferbefund zu PR 200 (21.11.2026): nie gelesene Bündel (``letzte`` leer, jeden
Besuch ``nicht_pruefbar``) standen jede Nacht vor den fälligen Bündeln mit alternder
echter Prüfung; die ersten Besuche scheiterten gleichartig, der Schutzschalter schaltete
den ganzen Anbieter ab, und prüfbare Bündel liefen aus dem 7-Tage-Fenster. Real: 240
1&1-Bündel (``tarifaufschlag_aus_tarifraster``) nennen eine Tarif-Übersicht als Quelle.
Nachprüfung: auch nie geöffnete Bündel (o2, Herleitung überall leer) und ein einzelner
Timeout schoben fällige Bündel hinaus, und „bestätigt, danach gescheitert“ zählte als
überfällig. Seitdem gilt EINE Regel: früheste Frist zuerst (gute Prüfung + 7 Tage,
ohne gute Prüfung erste Anzeige + 7), ein gescheiterter Versuch ändert die Frist nicht,
und „im Fenster“ hängt nur an der letzten guten Prüfung (``gegenprobe_fenster``).
"""

from __future__ import annotations


from telco_radar import gegenprobe as gp
from telco_radar import gegenprobe_bilanz as bz
from telco_radar import gegenprobe_fenster as gf

HEUTE = "2026-11-22"


def _satz(n: int, anbieter: str = "congstar") -> dict:
    return {
        "id": f"buendel--{anbieter}--geraet-{n}-256gb-schwarz--tarif--24m",
        "anbieter": anbieter,
        "sku_id": f"geraet-{n}-256gb-schwarz",
        "tarif_name": "Tarif",
        "laufzeit_monate": 24,
        "quelle_url": f"https://{anbieter}.example/{n}",
        "abgerufen_am": HEUTE,
        "tarif_monatlich": 10.0,
        "geraet_monatsrate": 5.0,
        "geraet_zuzahlung": 1.0,
        "anschlusspreis": 0.0,
    }


def _zeile(satz: dict, datum: str, status: str, grund: str = "") -> gp.Ergebnis:
    if status == gp.NICHT_PRUEFBAR and not grund:
        grund = "Auswahl nicht gefunden: x"
    return gp.Ergebnis(
        datum=datum,
        buendel_id=satz["id"],
        anbieter=satz["anbieter"],
        status=status,
        anlass="fenster",
        grund=grund if grund else None,
        gesamt_gespeichert=bz.gesamt_von(satz),
    )


def test_einmal_gescheitert_rutscht_nicht_hinter_weniger_dringende():
    zufall = _satz(1, "o2")
    andere = [_satz(n, "o2") for n in range(10, 15)]
    zeilen = [
        _zeile(zufall, "2026-11-16", gp.BESTAETIGT),
        _zeile(zufall, "2026-11-21", gp.NICHT_PRUEFBAR, "Timeout beim Laden"),
        *(_zeile(s, "2026-11-17", gp.BESTAETIGT) for s in andere),
    ]
    wahl = gf.kandidaten(
        HEUTE, [zufall, *andere], bz.gesamt_von, gf.Gegenproben(zeilen), []
    )
    erste = [k.buendel_id for k in wahl if k.faellig]
    assert erste[0] == zufall["id"]


def test_bestaetigt_vor_2_tagen_dann_nicht_pruefbar_zaehlt_im_fenster():
    s = _satz(1, "o2")
    proben = gf.Gegenproben(
        [
            _zeile(s, "2026-11-20", gp.BESTAETIGT),
            _zeile(s, "2026-11-21", gp.NICHT_PRUEFBAR, "Timeout beim Laden"),
        ]
    )
    e = bz.zusammenfassung(HEUTE, [s], proben, [])["anbieter"]["o2"]
    assert (e["im_fenster"], e["ueberfaellig"], e["nicht_pruefbar"]) == (1, 0, 0)
    wahl = gf.kandidaten(HEUTE, [s], bz.gesamt_von, proben, [])
    assert [k.faellig for k in wahl] == [False]
