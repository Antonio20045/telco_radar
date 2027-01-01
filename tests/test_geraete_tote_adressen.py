"""Tote Produktadressen in der Quelle sind eine Luecke, kein Totalausfall.

DER BEFUND (gemessen am 22.09.2026)
-----------------------------------
mobilcom-debitel stand in `data/state/geraete_db.json` mit NULL
vollstaendigen Laeufen und ganz ohne `letzter_lauf`, obwohl es seit dem
29.08.2026 an 23 Tagen je 133 Listungen lieferte. Im Lauf 35579982862
(21.09.2026) steht woertlich: "mobilcom-debitel -> fehler, 133 Listungen
aus 36 Produktseiten (210 Preissaetze gelesen) (Einstieg gelesen, aber
unvollstaendig ausgewertet: 36 Produktseiten abgerufen, 133 Listungen)" -
daneben neun Zeilen "uebersprungen (HTTP 404)".

Die Ursache ist keine Sperre und kein Zeitbudget: freenets EIGENE
sitemap.xml fuehrt veraltete Produktadressen. 45 der 383 `<loc>`-Eintraege
trafen die konfigurierten Pfadmuster, neun davon antworteten mit HTTP 404.
Neun tote Adressen kippten damit einen Lauf, der 36 von 45 Seiten gelesen
und 133 Listungen geliefert hat, auf Status `fehler` - der Ausfall-Alarm
hat ihn deshalb nie gemeldet, und sein Bestand alterte nie sauber.

WAS HIER FESTGENAGELT IST
-------------------------
1. Eine tote Produktadresse wird GEZAEHLT und benannt, nicht als Ausfall
   gewertet. Der Lauf bleibt vollstaendig.
2. Die Schwelle ist eine benannte Konstante und greift: zu viele tote
   Adressen sind doch ein unvollstaendiger Lauf - an der Grenze genau.
3. Nur eine ANTWORT des Anbieters (404/410) ist eine tote Adresse. Ein
   Serverfehler, eine robots-Sperre oder ein Netzfehler heissen weiter
   "nicht gelesen" (CLAUDE.md Clean Code 6).
4. Scheitert der EINSTIEG selbst, bleibt es ein Fehler (Clean Code 5).
5. Die Zahl steht im Protokoll und auf der Quellenseite, nicht nur im Log.

Kein Test haengt am heutigen Datum (CLAUDE.md Regel 11); die Fixtures
setzen ihr Datum selbst.
"""


def test_die_schwelle_ist_eine_benannte_konstante():
    from telco_radar.collect.geraete import (
        _MINDESTANTEIL_GELESENER_PRODUKTSEITEN,
    )

    assert _MINDESTANTEIL_GELESENER_PRODUKTSEITEN == 0.75


def test_eine_abweisung_der_abrufschleuse_hat_keinen_statuscode():
    """Der Kern der Unterscheidung, am kleinsten Baustein gemessen.

    Die `Abrufschleuse` wirft, BEVOR ein Abruf hinausgeht - robots-Sperre,
    Besuchsfenster, unlesbare robots.txt. Da hat niemand geantwortet, und
    `status` bleibt `None`. Das Feld und nicht der Meldungstext traegt die
    Unterscheidung; eine Ausnahme ohne Statuscode kann deshalb nie unter
    die toten Adressen geraten (Clean Code 3: kein erfundener Wert).
    """
    from telco_radar.collect.geraete import _TOTE_STATUS, GeraeteAbrufFehler

    exc = GeraeteAbrufFehler("Visit-time 0200-0800, Abruf um 12:00")
    assert exc.status is None
    assert exc.status not in _TOTE_STATUS
