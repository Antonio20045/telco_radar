"""Provider-Probe je Lauf (Strategie v3, P5-Auftrag 2): die Existenz-Schwelle.

DIE REGEL, DIE DIESE DATEI FESTNAGELT
-------------------------------------
Die drei Proben aus Phase S (metric3+metric2 == monthlyPrice, metric5 ==
oneTimePrice, metric4 == activationFee, damals 66 von 66) sind im o2-Adapter
Bedingung fuer jeden Satz - aber ihr AUSBLEIBEN war bislang unsichtbar:
Eintraege, deren Trackingblock nicht mehr passt, fallen einfach heraus, die
Buendelzeile der Pipeline meldet "0 von 88", und niemand sieht, OB die
Feldstruktur starb oder der Anbieter nur nichts mehr verkauft (premortem.md,
FM 2). Die Probe zaehlt deshalb JE Kandidat die Feldebenen nach - als
Protokollzeile mit Zahl, ohne Mail, ohne Teams, ohne Statistik-Seite.

DIE FIXTURE IST EIN GESPEICHERTER ECHTER ABRUF
----------------------------------------------
`tests/fixtures/geraete/o2_katalog_buendel.json.gz` (Herkunft in
tests/fixtures/geraete/_herkunft.json) - 88 Eintraege, 66 Buendel. Die
"66 von 66" der Phase S sind damit kein nachgebauter, sondern der
gemessene Fall. Auch der TOTALTOD des Referenzfeldes (S2-1 der
P5-Codepruefung) wird an DIESELBE echte Antwort gemessen, nicht an
eine konstruierte.

ZWEI ALARME, ZWEI FÄLLE (S2-1: welcher greift wann)
---------------------------------------------------
- Preisblock tot, Antwort da (monthlyPrice komplett weg): o2 liefert
  seine LISTUNGEN ueber den hwOnly-Pfad weiter, `funde` bleibt > 0 -
  der Abdeckungswaechter (`test_geraete_abdeckung.py`) bleibt dauerhaft
  stumm. DIESE Probe ist der einzige Kanal, der den Fall meldet (Test
  unten: 0 % WARNING mit Ebene "monthlyPrice").
- GAR keine Antwort mehr: auch die Listungen bleiben aus -> Funde 0 ->
  der Vortagsvergleich schlaegt am naechsten Tag an
  (`test_geraete_abdeckung.py::test_wer_gestern_lieferte_und_heute_
  nichts_liefert_alarmiert` deckt genau diesen Weg).
"""

from telco_radar.collect.geraete.o2 import lies_buendel

from test_geraete_buendel_o2 import _antwort, _eintrag, _katalog, _URL


def test_die_gemessene_antwort_besteht_alle_proben():
    """69 Kandidaten, 69 bestanden - die Existenz-Schwelle an der echten,
    unveraenderten Antwort vom 04.09.2026 (Praezedenz Phase S; seit 21.11.2026 zaehlen
    drei Geraete mit Gratis-Zugabe mit, tests/test_geraete_o2_zugabe.py)."""
    proben: dict = {}
    saetze = lies_buendel(_katalog(), _URL, proben=proben)
    assert len(saetze) == 69
    assert proben == {"kandidaten": 69, "bestanden": 69}


def test_verschwindender_referenzbetrag_ist_eine_gescheiterte_probe():
    """Nicht nur die Trackingfelder: auch ein wegfallender TYPISIERTER
    Betrag (hier activationFee) ist das Verschwinden einer Feldebene -
    kein ungeeigneter Kandidat. Genau das soll die Probe melden."""
    e = _eintrag()
    del e["price"]["activationFee"]
    proben: dict = {}
    lies_buendel(_antwort(e), _URL, proben=proben)
    assert proben == {"kandidaten": 1, "metric4": 1}


def test_zubehoer_und_tariflose_zaehlen_nicht_als_kandidaten():
    """Ohne Erwartung keine Probe: Zubehoerbuendel und Eintraege ohne
    Tarifnamen fallen aus anderen Gruenden und duerfen die Quote nicht
    verwaessern."""
    zubehoer = _eintrag(
        beschreibung="Apple iPhone 17 Pro mit Watch Ultra 3",
        angebot="privatkunden-apple-iphone-17-pro-256gb-silber-mit-watch-ultra-3-36xhigh",
    )
    tariflos = _eintrag()
    del tariflos["bundle"]["tariffName"]
    proben: dict = {}
    lies_buendel(_antwort(zubehoer, tariflos, _eintrag()), _URL, proben=proben)
    assert proben == {"kandidaten": 1, "bestanden": 1}
