"""Gegenprobe: Schutzschalter je Anbieter, Beleg beim Scheitern, Zeit je Besuch.

Lauf 21.11.2026: 169 1&1-Besuche scheiterten nacheinander an „Auswahl nicht
gefunden: <Speicher>“, je rund 10 s, zusammen rund 60 % der Laufzeit, und ihre Zeilen
hatten weder Seite noch Bild. Eine Fehlerserie sagt aber nichts über die nächste Seite
(dritte Prüfung zu PR 200): den ganzen Anbieter stoppt nur eine Sperre oder eine Serie
von ``SCHUTZ_SERVERFEHLER`` Serverfehlern (gestörter Host), Formfehler nie; die
Wiederholung gescheiterter Seiten begrenzt ``VERDAECHTIG_JE_NACHT``
(``test_gegenprobe_naechte``). Jede Zeile „nicht prüfbar“ nennt Seite und Bild.
"""

from __future__ import annotations


from telco_radar.gegenprobe_reihe import (
    AUS,
    FREI,
    SCHUTZ_SERVERFEHLER,
    Schutzschalter,
    fehlerart,
    ist_serverfehler,
)


def test_fehlerart_ohne_einzelheiten():
    assert fehlerart("Auswahl nicht gefunden: 256 GB") == "Auswahl nicht gefunden"
    assert fehlerart("Auswahl nicht gefunden: 1 TB") == "Auswahl nicht gefunden"
    assert fehlerart("Seite antwortet mit HTTP 502") == "Seite antwortet mit HTTP #"


def test_serverfehler_erkannt_formfehler_nicht():
    assert ist_serverfehler("Seite antwortet mit HTTP 502")
    assert ist_serverfehler("Browser: Page.goto: net::ERR_CONNECTION_RESET at …")
    assert not ist_serverfehler("Browser: Page.goto: Timeout 45000ms exceeded.")
    assert not ist_serverfehler("Auswahl nicht gefunden: 256 GB")
    assert not ist_serverfehler("Browser: Locator.click: Timeout 8000ms exceeded.")


def test_serverfehler_in_folge_stoppen_den_anbieter():
    schutz = Schutzschalter()
    for _ in range(SCHUTZ_SERVERFEHLER - 1):
        schutz.fehler("o2", "Seite antwortet mit HTTP 503")
    assert (schutz.stufe("o2"), schutz.grund("o2")) == (FREI, None)
    schutz.fehler("o2", "Seite antwortet mit HTTP 503")
    assert schutz.stufe("o2") == AUS
    assert "Serverfehler" in (schutz.grund("o2") or "")


def test_formfehler_stoppen_nie_und_unterbrechen_die_serverserie():
    schutz = Schutzschalter(grenze=2)
    for n in range(50):
        schutz.fehler("1-1", f"Auswahl nicht gefunden: {n} GB")
    schutz.fehler("o2", "Seite antwortet mit HTTP 500")
    schutz.fehler("o2", "Auswahl nicht gefunden: 24 Monate")
    schutz.fehler("o2", "Seite antwortet mit HTTP 500")
    schutz.erfolg("o2")
    schutz.fehler("o2", "Seite antwortet mit HTTP 500")
    assert schutz.abgeschaltet() == []


def test_sperre_schaltet_sofort_ab():
    schutz = Schutzschalter()
    schutz.fehler("telekom", "HTTP 403", sofort=True)
    assert schutz.stufe("telekom") == AUS
    assert "Sperre" in (schutz.grund("telekom") or "")
