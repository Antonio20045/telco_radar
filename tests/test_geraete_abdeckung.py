"""Der Abdeckungswaechter (Phase P1, Paket C2): faellt ein Anbieter aus,
wird es laut.

WARUM ES DIESE DATEI GIBT
-------------------------
50 Laeufe von `geraete.yml` waren `success` - auch die sechs Tage, an denen
die Telekom keine einzige Zeile geliefert hat. Ein gruener Lauf ohne Daten
ist genau die Fehlerklasse, die CLAUDE.md Regel 9 verbietet: "Faellt eine
Stufe aus, zeigt die Seite das sichtbar an, statt 'nichts gefunden'
vorzutaeuschen."

DIE VIER REGELN, DIE HIER FESTGENAGELT SIND
-------------------------------------------
1. Wer gestern lieferte und heute nichts liefert, loest Alarm aus - nach
   EINEM Tag, nicht nach sieben.
2. Wer mehr als 30 % seiner Zeilen verliert, ebenso. 30 % genau nicht: die
   Schwelle ist echt groesser.
3. "Nicht gelesen" ist kein Ausfall. Ein Anbieter ausserhalb seiner
   Besuchszeit (robots.txt) faellt aus dem Vergleich heraus - er gilt aber
   auch nicht als in Ordnung.
4. Ein Anbieter ohne Vortagsdaten loest nichts aus. Unbekannt ist nicht
   "geliefert" und nicht "ausgefallen".

MODULEBENE ABSICHTLICH OHNE DIE NEUEN NAMEN
-------------------------------------------
Die Importe hier oben gibt es auch im Stand VOR diesem Auftrag. Das ist
Absicht: der Beweis, dass ein Test rot wird, ist nur dann einer, wenn er
mit einer ASSERTION faellt und nicht mit einem ImportError beim Einsammeln.
Die neuen Namen holen sich die Tests dort, wo sie sie brauchen.
"""

import logging

from telco_radar.analyze.geraete_store import GeraeteDB


def _db(tmp_path):
    return GeraeteDB(tmp_path / "geraete_db.json")


def _tag(n: int) -> str:
    """Fixtures setzen ihr Datum selbst (CLAUDE.md Regel 11) - kein
    `date.today()`, nirgends."""
    return f"2026-09-{n:02d}"


def test_wer_gestern_lieferte_und_heute_nichts_liefert_alarmiert(tmp_path):
    from telco_radar.analyze.geraete_store import ALARM_AUSFALL

    db = _db(tmp_path)
    db.protokolliere_lauf("o2", _tag(1), funde=84, vollstaendig=True)
    db.protokolliere_lauf("o2", _tag(2), funde=0, vollstaendig=True)
    alarme = db.ausfall_alarme(heute=_tag(2))
    assert [a.anbieter for a in alarme] == ["o2"]
    assert alarme[0].art == ALARM_AUSFALL
    assert alarme[0].zeilen == 0 and alarme[0].zeilen_vortag == 84
    assert alarme[0].vortag == _tag(1)
    assert alarme[0].kurz == "heute nicht erfasst"
    assert "84" in alarme[0].satz and "01.09.2026" in alarme[0].satz


def test_ein_unveraenderter_tag_alarmiert_nicht(tmp_path):
    """Die Gegenprobe zum Test darueber: derselbe Aufbau, nur mit Zeilen -
    ohne sie wuerde ein Waechter, der immer meldet, hier gruen aussehen."""
    db = _db(tmp_path)
    db.protokolliere_lauf("o2", _tag(1), funde=84, vollstaendig=True)
    db.protokolliere_lauf("o2", _tag(2), funde=84, vollstaendig=True)
    assert db.ausfall_alarme(heute=_tag(2)) == []


def test_die_schwelle_steht_auf_dreissig_prozent():
    from telco_radar.analyze.geraete_store import ABDECKUNG_RUECKGANG

    assert ABDECKUNG_RUECKGANG == 0.30


def _rueckgang(tmp_path, gestern: int, heute: int):
    db = _db(tmp_path)
    db.protokolliere_lauf("congstar", _tag(1), funde=gestern, vollstaendig=True)
    db.protokolliere_lauf("congstar", _tag(2), funde=heute, vollstaendig=True)
    return db.ausfall_alarme(heute=_tag(2))


def test_mehr_als_dreissig_prozent_rueckgang_alarmiert(tmp_path):
    from telco_radar.analyze.geraete_store import ALARM_RUECKGANG

    alarme = _rueckgang(tmp_path, 100, 69)
    assert [a.anbieter for a in alarme] == ["congstar"]
    assert alarme[0].art == ALARM_RUECKGANG
    assert alarme[0].prozent == 31
    assert alarme[0].kurz == "heute unvollständig erfasst"


def test_genau_dreissig_prozent_alarmieren_nicht(tmp_path):
    """Die Grenze ist ECHT groesser. Steht sie auf 0, faellt dieser Test -
    das ist die Mutationsprobe dieser Schwelle."""
    assert _rueckgang(tmp_path, 100, 70) == []


def test_ein_kleiner_rueckgang_alarmiert_nicht(tmp_path):
    """20 % Rueckgang sind Sortimentsrauschen. Auch dieser Test faellt,
    sobald die Schwelle auf 0 sinkt."""
    assert _rueckgang(tmp_path, 100, 80) == []


def test_ein_zuwachs_alarmiert_nicht(tmp_path):
    assert _rueckgang(tmp_path, 100, 140) == []


def test_wer_nicht_gelesen_wurde_ist_kein_ausfall(tmp_path):
    """Medimax und ep.de duerfen laut robots.txt nur zwischen 02:00 und
    08:00 UTC abgerufen werden. Ein Lauf danach fasst sie nicht an - das
    ist eine Luecke, kein Quellentod."""
    from telco_radar.analyze.geraete_store import NICHT_GELESEN

    db = _db(tmp_path)
    db.protokolliere_lauf("Haendler", _tag(1), funde=20, vollstaendig=True)
    db.protokolliere_lauf(
        "Haendler", _tag(2), funde=0, vollstaendig=False, zustand=NICHT_GELESEN
    )
    assert db.ausfall_alarme(heute=_tag(2)) == []


def test_ein_lesefehler_ist_sehr_wohl_ein_ausfall(tmp_path):
    """Die Gegenprobe zum Test darueber, und der Kern dieser Phase: ein
    gescheiterter Abruf ist genau das, was gemeldet werden muss."""
    from telco_radar.analyze.geraete_store import LESEFEHLER

    db = _db(tmp_path)
    db.protokolliere_lauf("Haendler", _tag(1), funde=20, vollstaendig=True)
    db.protokolliere_lauf(
        "Haendler", _tag(2), funde=0, vollstaendig=False, zustand=LESEFEHLER
    )
    alarme = db.ausfall_alarme(heute=_tag(2))
    assert [a.anbieter for a in alarme] == ["Haendler"]
    assert alarme[0].zustand == "lesefehler"


def test_ein_nicht_gelesener_tag_zaehlt_auch_nicht_als_vortag(tmp_path):
    """Unbekannt faellt aus dem Vergleich - auf BEIDEN Seiten. Der Vortag
    ist deshalb der 01., nicht der uebersprungene 02."""
    from telco_radar.analyze.geraete_store import NICHT_GELESEN

    db = _db(tmp_path)
    db.protokolliere_lauf("Haendler", _tag(1), funde=20, vollstaendig=True)
    db.protokolliere_lauf(
        "Haendler", _tag(2), funde=0, vollstaendig=False, zustand=NICHT_GELESEN
    )
    db.protokolliere_lauf("Haendler", _tag(3), funde=0, vollstaendig=True)
    alarme = db.ausfall_alarme(heute=_tag(3))
    assert [(a.anbieter, a.vortag, a.zeilen_vortag) for a in alarme] == [
        ("Haendler", _tag(1), 20)
    ]


def test_ohne_vortagsdaten_kein_alarm(tmp_path):
    db = _db(tmp_path)
    db.protokolliere_lauf("1&1", _tag(1), funde=0, vollstaendig=True)
    assert db.ausfall_alarme(heute=_tag(1)) == []


def test_ein_tag_ohne_messung_ist_kein_alarm(tmp_path):
    """Der Bezugstag selbst fehlt im Journal: der Anbieter war heute nicht
    an der Reihe. Keine Aussage, kein Alarm - und auch keine Entwarnung."""
    db = _db(tmp_path)
    db.protokolliere_lauf("1&1", _tag(1), funde=30, vollstaendig=True)
    assert db.ausfall_alarme(heute=_tag(2)) == []


def test_anhaltende_stille_wiederholt_sich_nicht_taeglich(tmp_path):
    """Tag 2 ist der Alarm. Tag 3 und 4 sind dieselbe, laengst gemeldete
    Stille - ein Waechter, der sie jeden Morgen erneut mailt, schaltet
    sich selbst stumm. Die anhaltende Stille traegt `stille_tage` und die
    Quellenseite."""
    db = _db(tmp_path)
    db.protokolliere_lauf("o2", _tag(1), funde=84, vollstaendig=True)
    for tag in (2, 3, 4):
        db.protokolliere_lauf("o2", _tag(tag), funde=0, vollstaendig=True)
    assert [a.anbieter for a in db.ausfall_alarme(heute=_tag(2))] == ["o2"]
    assert db.ausfall_alarme(heute=_tag(3)) == []
    assert db.ausfall_alarme(heute=_tag(4)) == []
    assert db.stille_tage("o2") == 3


def test_buendel_zaehlen_als_zeilen(tmp_path):
    """Die Telekom liefert ausschliesslich Buendel und keine einzige
    Listung. An `funde` allein gemessen waere sie jeden Tag still - und
    ihr Ausfall an fuenf von 21 Tagen war der Anlass dieser Phase."""
    db = _db(tmp_path)
    db.protokolliere_lauf("Telekom", _tag(1), funde=0, vollstaendig=True, buendel=9)
    assert db.ausfall_alarme(heute=_tag(1)) == []
    db.protokolliere_lauf("Telekom", _tag(2), funde=0, vollstaendig=True, buendel=9)
    assert db.ausfall_alarme(heute=_tag(2)) == []
    db.protokolliere_lauf("Telekom", _tag(3), funde=0, vollstaendig=True, buendel=0)
    alarme = db.ausfall_alarme(heute=_tag(3))
    assert [(a.anbieter, a.zeilen_vortag) for a in alarme] == [("Telekom", 9)]


def test_der_alarm_loest_nichts_aus(tmp_path):
    """Gegenprobe zur Zusicherung: der Alarm veraendert die Listungen
    nicht. Ein aktiver Bestand bleibt aktiv, egal wie still die Quelle
    ist - Altern steht allein auf `mark_stale`/`vollstaendig`."""
    from test_geraete_store import _listung

    db = _db(tmp_path)
    db.upsert([_listung(anbieter="o2")], _tag(1))
    db.protokolliere_lauf("o2", _tag(1), funde=1, vollstaendig=True)
    db.protokolliere_lauf("o2", _tag(2), funde=0, vollstaendig=True)
    assert [a.anbieter for a in db.ausfall_alarme(heute=_tag(2))] == ["o2"]
    eintraege = db.eintraege()
    assert len(eintraege) == 1 and eintraege[0]["status"] == "aktiv"
    assert eintraege[0]["last_verified"] == _tag(1)


def test_nur_begrenzt_auf_den_lauf(tmp_path):
    """Ein nicht mehr konfigurierter Anbieter wird nicht mehr beobachtet."""
    db = _db(tmp_path)
    db.protokolliere_lauf("o2", _tag(1), funde=84, vollstaendig=True)
    db.protokolliere_lauf("o2", _tag(2), funde=0, vollstaendig=True)
    assert db.ausfall_alarme(nur={"Vodafone"}, heute=_tag(2)) == []
    assert [a.anbieter for a in db.ausfall_alarme(nur={"o2"}, heute=_tag(2))] == ["o2"]


def test_der_altbestand_gilt_als_gelesen(tmp_path):
    """Eintraege der Form `[tag, funde]` stammen aus der Zeit vor diesem
    Auftrag. Sie entstanden AUSSCHLIESSLICH fuer vollstaendige Laeufe oder
    Laeufe mit Funden - "gelesen" ist dort eine Ableitung aus der
    damaligen Schreibregel, keine Annahme."""
    import json

    pfad = tmp_path / "geraete_db.json"
    pfad.write_text(
        json.dumps(
            {
                "updated": _tag(2),
                "anbieter": {
                    "o2": {
                        "laeufe": 2,
                        "funde_gesamt": 84,
                        "letzter_fund": _tag(1),
                        "termine": [_tag(1), _tag(2)],
                        "funde_nach_tag": [[_tag(1), 84], [_tag(2), 0]],
                    }
                },
                "listungen": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    db = GeraeteDB(pfad)
    assert [a.anbieter for a in db.ausfall_alarme(heute=_tag(2))] == ["o2"]
    assert db.letzter_messtag() == _tag(2)


def test_der_teiltag_faellt_nicht_aus_dem_vergleich(tmp_path):
    """Ein Teiltag ohne eine einzige Zeile ist ein Ausfall und wird
    gemeldet - anders als der Tag, an dem gar nicht gelesen wurde."""
    from telco_radar.analyze.geraete_store import ALARM_AUSFALL

    db = _db(tmp_path)
    db.protokolliere_lauf("Haendler", _tag(1), funde=20, vollstaendig=True)
    db.protokolliere_lauf(
        "Haendler", _tag(2), funde=0, vollstaendig=False, zustand="teilweise gelesen"
    )
    alarme = db.ausfall_alarme(heute=_tag(2))
    assert [(a.anbieter, a.art) for a in alarme] == [("Haendler", ALARM_AUSFALL)]


def test_ein_teiltag_senkt_die_vergleichsbasis_nicht(tmp_path):
    """DIE ZWEITE HAELFTE DER REGEL. Der Teiltag selbst ist keine Aussage
    ueber die Abdeckung: seine drei Zeilen sind das, was bis zum
    Fensterende durchkam, nicht das Sortiment. Als Vergleichsbasis
    genommen senkte er die Messlatte auf sich selbst - der echte
    Totalausfall am Folgetag faende dann keinen Vergleich mehr, gegen den
    er auffallen koennte (3 statt 100 Zeilen im Alarm, oder bei 0 Zeilen
    am Teiltag gar kein Alarm)."""
    db = _db(tmp_path)
    db.protokolliere_lauf("Haendler", _tag(1), funde=100, vollstaendig=True)
    db.protokolliere_lauf(
        "Haendler", _tag(2), funde=3, vollstaendig=False, zustand="teilweise gelesen"
    )
    db.protokolliere_lauf("Haendler", _tag(3), funde=0, vollstaendig=True)
    alarme = db.ausfall_alarme(heute=_tag(3))
    assert [(a.anbieter, a.vortag, a.zeilen_vortag) for a in alarme] == [
        ("Haendler", _tag(1), 100)
    ]


def test_der_zustand_heisst_genau_so():
    """Die Wortform steht in der Mail, im Protokoll und auf der Seite -
    sie ist Vertrag, kein Zufall."""
    from telco_radar.analyze.geraete_store import TEILGELESEN

    assert TEILGELESEN == "teilweise gelesen"


def test_ein_unlesbarer_messtag_wird_nicht_erfunden(tmp_path, caplog):
    """Ein String im Journal ist kein Messtag. Er wurde bis hierher
    ZEICHENWEISE gelesen ("2026-09-01"[0] -> Tag "2", [1] -> Funde 0) und
    ergab einen erfundenen Eintrag, der sich in jeden Vergleich mischt.
    Laut scheitern statt still Muell erzeugen (Clean Code 5)."""
    import json

    pfad = tmp_path / "geraete_db.json"
    pfad.write_text(
        json.dumps(
            {
                "updated": _tag(2),
                "anbieter": {
                    "o2": {
                        "laeufe": 1,
                        "funde_gesamt": 5,
                        "funde_nach_tag": [
                            "2026-09-01",
                            [_tag(2), 5, "gelesen", 0],
                            {"tag": _tag(3)},
                        ],
                    }
                },
                "listungen": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    db = GeraeteDB(pfad)
    with caplog.at_level(logging.WARNING, logger="telco_radar.analyze.geraete_store"):
        journal = db.messtage("o2")
    assert [(m.tag, m.funde) for m in journal] == [(_tag(2), 5)]
    assert caplog.text.count("unlesbarer Messtag") == 2


def _datum(n: int) -> str:
    """Tag n einer Simulation ab dem 01.09.2026 - auch ueber den
    Monatswechsel hinaus. Fest verankert, kein `date.today()`
    (CLAUDE.md Regel 11)."""
    from datetime import date, timedelta

    return (date(2026, 9, 1) + timedelta(days=n - 1)).isoformat()


def _fuenfundvierzig_tage(tmp_path):
    """Tag 1 vollstaendig mit 100 Zeilen, danach nur noch Teiltage mit drei
    Zeilen - die Lage von medimax.de und ep.de an ihrem Besuchsfenster -,
    und an Tag 45 der echte Totalausfall.

    Gespielt wird Tag fuer Tag, so wie `geraete.yml` schreibt und der
    Versandschritt fragt. Das ist nicht kosmetisch: das Journal ist auf
    `_FUND_HISTORIE_TAGE` gedeckelt, ein spaeter Rueckblick saehe einen
    anderen Ausschnitt als der Tag selbst.

    Zurueck kommt `{Tag: [Alarm, ...]}` - genau die Tage, an denen eine
    Mail hinausgegangen waere.
    """
    from telco_radar.analyze.geraete_store import LESEFEHLER, TEILGELESEN

    db = _db(tmp_path)
    gemeldet = {}
    for n in range(1, 46):
        if n == 1:
            db.protokolliere_lauf("Haendler", _datum(n), funde=100, vollstaendig=True)
        elif n < 45:
            db.protokolliere_lauf(
                "Haendler", _datum(n), funde=3, vollstaendig=False, zustand=TEILGELESEN
            )
        else:
            db.protokolliere_lauf(
                "Haendler", _datum(n), funde=0, vollstaendig=False, zustand=LESEFEHLER
            )
        alarme = db.ausfall_alarme(heute=_datum(n))
        if alarme:
            gemeldet[n] = alarme
    return db, gemeldet


def test_dieselbe_lage_wird_nicht_neunundzwanzig_mal_gemeldet(tmp_path):
    """Jeder dieser Tage IST ein Befund - gemeldet wird er beim
    Zustandswechsel und danach in festem Abstand wieder, nicht taeglich.
    Ein Kanal, der 29 Mails mit demselben Satz schickt, ist nach der
    dritten ein Postfachfilter."""
    _, gemeldet = _fuenfundvierzig_tage(tmp_path)
    assert [n for n in gemeldet if n <= 30] == [2, 6, 13, 20, 27]
    assert len(gemeldet) <= 8


def test_der_waechter_verstummt_nicht_wenn_die_basis_aus_dem_journal_faellt(tmp_path):
    """DIE ZWEITE HAELFTE. Ab Teiltag 31 kennt das Journal keinen
    vollstaendig gelesenen Tag mehr. Ein dauerhaft fehlender Vergleich ist
    selbst eine meldepflichtige Lage und kein Schweigegrund - sonst geht
    der echte Totalausfall an Tag 45 (0 Zeilen, Lesefehler) still
    durch."""
    from telco_radar.analyze.geraete_store import LESEFEHLER

    db, gemeldet = _fuenfundvierzig_tage(tmp_path)
    assert [m.tag for m in db.messtage("Haendler") if m.vergleichsbasis] == []
    spaete = sorted(n for n in gemeldet if n > 30)
    assert spaete
    assert max(b - a for a, b in zip([30] + spaete, spaete + [45])) <= 7
    spaet = gemeldet[spaete[0]][0]
    from telco_radar.analyze.geraete_store import ALARM_OHNE_BASIS

    assert spaet.art == ALARM_OHNE_BASIS
    assert spaet.vortag is None and spaet.zeilen_vortag is None
    assert 45 in gemeldet
    assert gemeldet[45][0].zeilen == 0
    assert gemeldet[45][0].zustand == LESEFEHLER


def test_ein_lesefehler_mit_zeilen_bleibt_die_vergleichsbasis(tmp_path):
    from telco_radar.analyze.geraete_store import LESEFEHLER

    db = _db(tmp_path)
    db.protokolliere_lauf("o2", _tag(1), funde=50, vollstaendig=True)
    db.protokolliere_lauf(
        "o2", _tag(2), funde=100, vollstaendig=False, zustand=LESEFEHLER
    )
    messtag = [m for m in db.messtage("o2") if m.tag == _tag(2)][0]
    assert messtag.beobachtet is True and messtag.vergleichsbasis is True
    db.protokolliere_lauf("o2", _tag(3), funde=0, vollstaendig=True)
    alarme = db.ausfall_alarme(heute=_tag(3))
    assert [(a.vortag, a.zeilen_vortag) for a in alarme] == [(_tag(2), 100)]
