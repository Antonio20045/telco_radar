"""Telekom-Übersicht im Browser: Einwilligung und JavaScript-Prüfung eines Nebenabrufs.

Klick-Tageslauf 09.10.2026 13:25 UTC (Actions-Lauf 37936538296, Commit b0f8172f):
MF_17791 und MF_17779 endeten mit „Rückgabedeal-Schalter lässt sich nicht ausschalten:
Locator.click: Timeout 15000ms exceeded“, denn über dem Schalter lag die
Einwilligungsabfrage, die nur der Klick-Crawler der Produktseiten ablehnte. MF_17785
endete gestört mit „HTTP 202 auf …/legalnote-replacer/build/p-befae207.js“: das Tor der
Übersicht hatte keinen Beobachter, also ging die JavaScript-Prüfung des Nebenabrufs
nicht durch ``klicksperre.Pruefung`` wie auf Produktseiten (Entscheidung Antonio
08.10.2026, eine Prüfung je Seite). Eine zweite 202 derselben Seite beendet den Lauf
weiter. Der Lauf 37951203094 (15:22 UTC) lehnte dann „Weiter ohne Gerät“ ab, einen
Shop-Knopf unter der Abfrage (Erkundung b335c6ec: ``#rejectAll`` heißt „Nur
erforderliche“); „weiter ohne“ zählt nur noch mit Zustimmung, Einwilligung, Cookies
oder Akzeptieren. Im Lauf 37972947069 (18:24 UTC) kam MF_17791 durch, MF_17779 endete
mit einer zweiten Prüfung (Skript, dann ``/opt-in/cookie.php``) in einem frischen
Kontext; die Übersichten behalten jetzt Cookies und Speicher wie ein Browser, der
weiterklickt (``klickkontext.Browserzustand``). Ein lokaler Server auf 127.0.0.1
liefert BEISPIEL-Seiten, von Hand geschrieben, und die abgeleitete Listenantwort aus
``test_klick_uebersicht_liste``.
"""

from __future__ import annotations


from telco_radar.collect.geraete.klickproben import EINWILLIGUNG_AB


def test_weiter_ohne_geraet_ist_keine_einwilligung():
    assert EINWILLIGUNG_AB.search("Weiter ohne Gerät") is None
    assert EINWILLIGUNG_AB.search("Weiter ohne Zustimmung") is not None
    assert EINWILLIGUNG_AB.search("Nur erforderliche") is not None
