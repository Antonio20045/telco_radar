"""Gegenprobe: eine Wartungsseite des Anbieters ist kein Fehler der Auswahl.

Befund 22.11.2026 (data/state/gegenprobe/2026-11-21.jsonl und -22.jsonl): o2 leitete
am Release-Wochenende jede Produktseite auf ``/meta/downtime/release-we/`` um. Der Weg
fand dort keine Ratenkachel und schrieb für 1.478 Bündel „Auswahl nicht gefunden: 24
Monate“ (je Besuch rund 9 bis 21 s, zusammen zwei Läufe), samt Bild der Wartungsseite
als „Versuch“ an jeder Zeile; die Wiederholungsbremse hielt o2 danach zwei Tage fern.
Jetzt ist die Umleitung benannt (``Wartung``): kein Bild, Zeile „nicht gegengeprüft“
mit Grund, der Anbieter ruht für den Rest des Laufs, und am nächsten Tag kommt er
wieder (kein gescheiterter Versuch, keine Bremse).
"""

from __future__ import annotations


from telco_radar import gegenprobe as gp
from telco_radar import gegenprobe_fenster as gf

TAG = "2026-11-22"


def _satz(n: int, anbieter: str = "o2") -> dict:
    return {
        "id": f"buendel--{anbieter}--geraet-{n}-256gb-schwarz--tarif--24m",
        "anbieter": anbieter,
        "sku_id": f"geraet-{n}-256gb-schwarz",
        "tarif_name": "Tarif",
        "laufzeit_monate": 24,
        "quelle_url": f"https://{anbieter}.example/{n}",
        "first_seen": "2026-11-01",
        "tarif_monatlich": 10.0,
        "geraet_monatsrate": 5.0,
        "geraet_zuzahlung": 1.0,
        "anschlusspreis": 0.0,
    }


def test_nach_der_wartung_kommt_o2_am_naechsten_tag_wieder():
    saetze = [_satz(n) for n in range(3)]
    wartung = [
        gp.Ergebnis(
            datum="2026-11-21",
            buendel_id=s["id"],
            anbieter="o2",
            status=gp.NICHT_GEGENGEPRUEFT,
            anlass=gp.ANLASS_FENSTER,
            grund="Shop in Wartung (/meta/downtime/release-we/)",
        )
        for s in saetze
    ]
    wahl = gf.kandidaten(
        TAG, saetze, lambda s: 100.0, gf.Gegenproben(wartung), [], None
    )
    assert [k.faellig for k in wahl] == [True] * 3
    assert all(k.gescheitert_am is None for k in wahl), "Wartung ist kein Fehlversuch"
    assert all(k.anlass == gp.ANLASS_FENSTER for k in wahl)
