"""Gegenprobe: jeder Preis von heute ein Bild, Zeit je Anbieter, Teile je Anbieter.

Ziel (Antonio, 22.11.2026): zu jedem Preis von heute ein Screenshot der Anbieterseite.
o2, congstar und Saturn/MediaMarkt haben keinen Klick-Weg, ihr einziges Bild ist die
Gegenprobe. Befund 22.11.: die Gegenprobe besuchte 1.016 von 8.796 Bündeln; Saturn
und congstar waren nicht fällig (7-Tage-Fenster, am 21.11. gelesen), o2 stand in
Wartung (``test_gegenprobe_wartung``). Seitdem gilt für diese drei ein Tagesziel
(``gegenprobe_fenster.TAEGLICH``): morgen wieder fällig, ältestes Bild zuerst.
Reicht ein Job nicht, teilt der Plan den Anbieter in Teile (``gegenprobe_umlauf``).
Alles ohne Netz und ohne Uhr.
"""

from __future__ import annotations

import pytest
from test_beleg_skripte import lade_skript

from telco_radar import gegenprobe as gp
from telco_radar import gegenprobe_fenster as gf
from telco_radar import gegenprobe_umlauf as um
from telco_radar.collect.geraete import gegenprobe_browser as gb

SKRIPT = lade_skript("gegenprobe")
TAG = "2026-11-22"
GESTERN = "2026-11-21"


def _satz(anbieter: str, n: int, seite: str = "") -> dict:
    return {
        "id": f"buendel--{anbieter}--geraet-{n}-128gb-schwarz--tarif--24m",
        "anbieter": anbieter,
        "sku_id": f"geraet-{n}-128gb-schwarz",
        "tarif_name": "Tarif",
        "laufzeit_monate": 24,
        "quelle_url": seite or f"https://{anbieter}.example/{n}",
        "first_seen": "2026-11-01",
        "gesamt": 100.0,
        "tarif_monatlich": 10.0,
        "geraet_monatsrate": 5.0,
        "geraet_zuzahlung": 1.0,
        "anschlusspreis": 0.0,
    }


def _probe(satz: dict, datum: str, status: str = gp.BESTAETIGT) -> gp.Ergebnis:
    return gp.Ergebnis(
        datum=datum,
        buendel_id=satz["id"],
        anbieter=satz["anbieter"],
        status=status,
        anlass=gp.ANLASS_FENSTER,
        gesamt_gespeichert=100.0,
        grund=None if status in gp.GEPRUEFT else "Auswahl nicht gefunden: 24 Monate",
    )


def _kand(saetze, proben, **extra):
    return gf.kandidaten(
        TAG, saetze, lambda s: s["gesamt"], gf.Gegenproben(proben), [], None, **extra
    )


def test_o2_ohne_klickweg_ist_nach_einem_tag_wieder_faellig_telekom_nicht():
    o2, telekom = _satz("o2", 1), _satz("telekom", 1)
    proben = [_probe(o2, GESTERN), _probe(telekom, GESTERN)]
    mit = {
        k.buendel_id: k.faellig
        for k in _kand([o2, telekom], proben, taeglich=gf.TAEGLICH)
    }
    assert mit == {o2["id"]: True, telekom["id"]: False}
    ohne = {k.buendel_id: k.faellig for k in _kand([o2, telekom], proben)}
    assert ohne == {o2["id"]: False, telekom["id"]: False}, "ohne Tagesziel: 7 Tage"


def test_tagesziel_gilt_genau_fuer_anbieter_ohne_klickweg():
    assert (
        frozenset(
            {
                "o2",
                "congstar",
                "saturn-mediamarkt-telekom-netz",
                "saturn-mediamarkt-vodafone-netz",
                "saturn-mediamarkt-o2-netz",
            }
        )
        == gf.TAEGLICH
    )


def test_tagesziel_ordnet_das_aelteste_bild_zuerst():
    saetze = [_satz("congstar", n) for n in range(4)]
    alter = {0: "2026-11-21", 1: "2026-11-18", 2: "2026-11-20", 3: "2026-11-19"}
    proben = [_probe(saetze[n], d) for n, d in alter.items()]
    reihe = [k.buendel_id for k in _kand(saetze, proben, taeglich=gf.TAEGLICH)]
    assert reihe == [saetze[n]["id"] for n in (1, 3, 2, 0)]


def test_tagesziel_wiederholt_gescheiterte_seite_schon_morgen():
    o2, congstar, telekom = _satz("o2", 1), _satz("congstar", 1), _satz("telekom", 1)
    proben = [_probe(s, GESTERN, gp.NICHT_PRUEFBAR) for s in (o2, congstar, telekom)]
    for s in (o2, congstar, telekom):
        proben.append(_probe(s, "2026-11-10"))
    faellig = {
        k.buendel_id: k.faellig
        for k in _kand([o2, congstar, telekom], proben, taeglich=gf.TAEGLICH)
    }
    assert faellig[o2["id"]] and faellig[congstar["id"]]
    assert not faellig[telekom["id"]], "Telekom: Bremse und 7 Tage bleiben"


class _Args:
    aufnehmen = None
    gemessen_um = None


def _lauf(monkeypatch, saetze, dauer: dict[str, float], ende: float):
    """Ein Lauf mit gespielter Uhr: ein Besuch kostet ``dauer[anbieter]`` Sekunden."""
    uhr = [0.0]

    def lies_gruppe(browser, schluessel, gruppe, kennung, vor_laden, aufnehmen):
        uhr[0] += dauer[schluessel]
        for b in gruppe:
            yield b, gb.Lesung(text="", seite=b["quelle_url"])

    monkeypatch.setattr(SKRIPT, "lies_gruppe", lies_gruppe)
    lauf = SKRIPT.Lauf(_Args(), None, saetze, TAG, {}, ende, None)
    lauf.uhr = lambda: uhr[0]
    return lauf


def _sekunden(lauf) -> dict[str, float]:
    return {s: z[1] for s, z in lauf.zeit.items()}


def test_langsamer_anbieter_nimmt_nicht_fast_alle_zeit(monkeypatch):
    """1&1 braucht 60 s je Besuch, congstar 10 s: gleich viele Besuche hieß 86 % der
    Zeit für 1&1. Jetzt bekommt jeder Anbieter ungefähr gleich viele SEKUNDEN."""
    langsam = [_satz("1-1", n) for n in range(100)]
    schnell = [_satz("congstar", n) for n in range(100)]
    saetze = {s["id"]: s for s in langsam + schnell}
    lauf = _lauf(monkeypatch, saetze, {"1-1": 60.0, "congstar": 10.0}, ende=1200.0)
    lauf.alle([[(s["id"], gp.ANLASS_FENSTER)] for s in langsam + schnell])
    sek = _sekunden(lauf)
    assert sek["congstar"] >= 500, sek
    assert sek["1-1"] <= 700, sek


def test_ungenutzte_zeit_geht_an_den_anderen_anbieter(monkeypatch):
    kurz = [_satz("congstar", n) for n in range(3)]
    lang = [_satz("o2", n) for n in range(100)]
    saetze = {s["id"]: s for s in kurz + lang}
    lauf = _lauf(monkeypatch, saetze, {"congstar": 10.0, "o2": 10.0}, ende=500.0)
    lauf.alle([[(s["id"], gp.ANLASS_FENSTER)] for s in kurz + lang])
    sek = _sekunden(lauf)
    assert sek["congstar"] == 30.0
    assert sek["o2"] >= 450.0, "o2 bekommt die Zeit, die congstar nicht braucht"


def test_gleich_schnelle_anbieter_wechseln_sich_wie_zuvor_ab(monkeypatch):
    a = [_satz("congstar", n) for n in range(3)]
    b = [_satz("o2", n) for n in range(3)]
    saetze = {s["id"]: s for s in a + b}
    lauf = _lauf(monkeypatch, saetze, {"congstar": 5.0, "o2": 5.0}, ende=10_000.0)
    reihe = [[(s["id"], gp.ANLASS_FENSTER)] for s in a + b]
    lauf.alle(reihe)
    assert list(lauf.ergebnisse) == [
        a[0]["id"],
        b[0]["id"],
        a[1]["id"],
        b[1]["id"],
        a[2]["id"],
        b[2]["id"],
    ]


def test_teilname_wird_zerlegt():
    assert um.zerlege("o2") == ("o2", 1, 1)
    assert um.zerlege("o2-teil2von3") == ("o2", 2, 3)
    assert um.zerlege("saturn-mediamarkt-teil1von2") == ("saturn-mediamarkt", 1, 2)
    assert um.zerlege("1-1") == ("1-1", 1, 1)


def test_gemischte_teile_in_einem_aufruf_sind_ein_fehler():
    assert um.zerlege_alle(["o2-teil2von3"]) == (["o2"], (2, 3))
    assert um.zerlege_alle(["telekom", "o2"]) == (["telekom", "o2"], (1, 1))
    with pytest.raises(ValueError):
        um.zerlege_alle(["o2-teil1von2", "congstar-teil1von3"])
    with pytest.raises(ValueError):
        um.zerlege("o2-teil4von3")


def test_schluessel_der_jobs_kennt_teilnamen():
    assert gf.schluessel_der_jobs(["saturn-mediamarkt-teil2von2"]) == frozenset(
        f"saturn-mediamarkt-{n}-netz" for n in ("telekom", "vodafone", "o2")
    )
    assert gf.schluessel_der_jobs(["o2-teil1von3"]) == frozenset({"o2"})


def test_teile_sind_lueckenlos_und_ueberschneidungsfrei():
    gruppen = [[(f"b{i}", "x")] for i in range(10)]
    teile = [um.teil_von(gruppen, k, 3) for k in (1, 2, 3)]
    assert sorted(g[0][0] for t in teile for g in t) == sorted(g[0][0] for g in gruppen)
    assert teile[0][0] == gruppen[0] and teile[1][0] == gruppen[1], (
        "Rang bleibt gemischt"
    )
    assert um.teil_von(gruppen, 1, 1) == gruppen


def test_plan_teilt_nur_wenn_ein_job_nicht_reicht():
    frist = 8_910.0
    assert um.jobnamen({"vodafone": 189, "1-1": 155}, frist) == ["1-1", "vodafone"]
    namen = um.jobnamen({"o2": 1_122}, frist)
    n = len(namen)
    assert namen == [f"o2-teil{k}von{n}" for k in range(1, n + 1)]
    assert n * frist * um.AUSLASTUNG >= 1_122 * um.SEKUNDEN_JE_BESUCH["o2"]
    assert (n - 1) * frist * um.AUSLASTUNG < 1_122 * um.SEKUNDEN_JE_BESUCH["o2"]


def test_plan_ohne_faelliges_ist_leer_und_hoechstens_teile_max():
    assert um.jobnamen({}, 8_910.0) == []
    assert um.jobnamen({"o2": 0}, 8_910.0) == []
    assert len(um.jobnamen({"o2": 100_000}, 8_910.0)) == um.TEILE_MAX


def test_plan_aus_dem_bestand_vom_22_11_2026():
    """Seitenbesuche je Job aus ``geraete_tco.json`` vom 22.11.2026 (8.796 angezeigte
    Bündel, ``gegenprobe_wege.seite_von``), Jobfrist 9.000 - 90 s: so viele Jobs je Tag
    braucht ein vollständiger Tagesumlauf (Zahlen im PR)."""
    besuche = {
        "1-1": 155,
        "congstar": 920,
        "o2": 1_122,
        "saturn-mediamarkt": 716,
        "telekom": 844,
        "vodafone": 189,
    }
    je_job: dict[str, int] = {}
    for name in um.jobnamen(besuche, 9_000 - 90):
        job = um.zerlege(name)[0]
        je_job[job] = je_job.get(job, 0) + 1
    assert je_job == {
        "1-1": 1,
        "congstar": 2,
        "o2": 4,
        "saturn-mediamarkt": 2,
        "telekom": 3,
        "vodafone": 1,
    }


def test_tagesziel_nur_fuer_anbieter_die_der_klicklauf_nicht_kennt():
    """``TAEGLICH`` passt zu ``config/klick_tageslauf.yaml``: kein Anbieter dort hat
    das Tagesziel; jeder Anbieter mit Gegenprobe-Weg, der dort fehlt, hat es."""
    from pathlib import Path

    import yaml

    from telco_radar.collect.geraete.gegenprobe_wege import WEGE

    wurzel = Path(__file__).resolve().parent.parent
    daten = yaml.safe_load((wurzel / "config/klick_tageslauf.yaml").read_text("utf-8"))
    klick = {a["schluessel"].split("-")[0] for a in daten["anbieter"]}
    klick = {"1-1" if k == "1und1" else k for k in klick}
    assert not klick & {gf.job_von(k) for k in gf.TAEGLICH}
    ohne_klick = {k for k in WEGE if gf.job_von(k) not in klick}
    assert ohne_klick == set(gf.TAEGLICH)
