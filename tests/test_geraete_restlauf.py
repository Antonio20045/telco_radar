"""Restlauf der Gerätemethode: offene Geräte (Fehler 2: auch 0 belegt, ohne
Achsen, mit Fehler), belegte Kombinationen werden übersprungen, Teile passen vor
die Frist ihres Schlüssels, Vollständigkeit zählt beide Läufe."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from scripts import geraete_methode as skript
from scripts import geraete_restlauf as rl
from scripts import geraete_restlauf_messung as rm
from telco_radar.collect import eine_methode_geraet as mg


def _k(gewaehlt: list[str], belegt: bool, geklickt: bool = True) -> dict:
    return {
        "gewaehlt": gewaehlt,
        "geklickt": geklickt,
        "belegt": belegt,
        "werte": {"kasten": f"Kasten {'/'.join(gewaehlt)}"},
    }


def _schreibe(pfad: Path, daten: dict) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(daten, ensure_ascii=False))


def _nachtlauf(wurzel: Path) -> Path:
    """o2: u1 vollständig, u2 angefangen (1 von 3 belegt), u3 nie geöffnet,
    u4 mit Fehler, u5 „1/1 geklickt, 0 belegt, achsen {}“ (so endete ein
    KI-Ausfall), u6 belegt, aber ohne Achsen. 1&1 hat eine Liste, darf aber nie
    in den Plan."""
    _schreibe(
        wurzel / "erkennen_o2_0v1/liste.json",
        {
            "anbieter": "o2",
            "start": "https://o2.test/",
            "datum": "2026-12-06",
            "geraete": ["u1", "u2", "u3", "u4", "u5", "u6"],
        },
    )
    _schreibe(
        wurzel / "erkennen_1-1_0v1/liste.json",
        {"anbieter": "1&1", "start": "https://1und1.test/", "geraete": ["x"]},
    )
    u1 = {"url": "u1", "soll": 2, "kombinationen": [_k(["A"], True), _k(["B"], True)]}
    u2 = {"url": "u2", "soll": 3, "kombinationen": [_k(["A"], True)]}
    u2["kombinationen"].append(_k(["B"], False, geklickt=False))
    u4 = {"url": "u4", "soll": 0, "kombinationen": [], "fehler": "nicht geladen"}
    lauf = {"anbieter": "o2", "ki": {"antworten": {"nvidia:kimi": 30}}}
    u5 = {"url": "u5", "soll": 1, "achsen": {}, "kombinationen": [_k([], False)]}
    u6 = {"url": "u6", "soll": 1, "achsen": {}, "kombinationen": [_k([], True)]}
    lauf["geraete"] = [u1, u2, u4, u5, u6]
    _schreibe(wurzel / "teil_o2_0v2/daten/2026-12-06/o2-teil-0.json", lauf)
    _schreibe(
        wurzel / "teil_o2_0v2/job.json",
        {"art": "teil", "modell": "nvidia:moonshotai/kimi-k3.1-pro", "sekunden": 1800},
    )
    u9 = {"url": "u9", "soll": 3, "kombinationen": [_k(["A"], False)] * 3}
    gemini = {"anbieter": "o2", "ki": {"antworten": {"google:g": 6}}, "geraete": [u9]}
    _schreibe(wurzel / "teil_o2_1v2/daten/2026-12-06/o2-teil-1.json", gemini)
    _schreibe(
        wurzel / "teil_o2_1v2/job.json",
        {"art": "teil", "modell": "nvidia2:mistralai/mistral", "sekunden": 900},
    )
    return wurzel


def test_rest_nimmt_offene_und_unbelegte_geraete_und_merkt_belegte(tmp_path):
    offen = rl.rest(_nachtlauf(tmp_path))
    assert set(offen) == {"o2"}
    urls = [g["url"] for g in offen["o2"]]
    assert urls == ["u2", "u3", "u4", "u5", "u6"]
    u2, u3, _, u5, u6 = offen["o2"]
    assert u2["belegt"] == {("A",): "Kasten A"}
    assert u2["kombis"] == 2
    assert u3["kombis"] == 2
    assert u3["belegt"] == {}
    assert u5["belegt"] == {}
    assert u6["belegt"] == {(): "Kasten "}


def test_wiederholen_fehler_2():
    voll = {"soll": 2, "kombinationen": [_k(["A"], True), _k(["B"], True)]}
    assert not rl.wiederholen(voll)
    assert rl.wiederholen({"soll": 1, "kombinationen": [_k([], False)]})
    assert rl.wiederholen({**voll, "achsen": {}})
    assert rl.wiederholen({**voll, "fehler": "ki_ausfall"})
    assert rl.wiederholen(None)


def test_neue_anbieter_laufen_komplett_neu_und_listen_werden_ergaenzt(tmp_path):
    nacht = _nachtlauf(tmp_path)
    k = {
        "neu": ["o2"],
        "listen": {"o2": {"hinzufuegen": ["u7"], "entfernen": ["u3"]}},
    }
    offen = rl.rest(nacht, k)
    assert [g["url"] for g in offen["o2"]] == ["u1", "u2", "u4", "u5", "u6", "u7"]
    assert all(g["belegt"] == {} for g in offen["o2"])
    ersetzt = rl.listen(
        nacht, {"listen": {"o2": {"ersetzen_alle": True, "hinzufuegen": ["p1"]}}}
    )
    assert ersetzt["o2"]["geraete"] == ["p1"]
    lieferbar = rl.listen(nacht, {"listen": {"o2": {"nicht_lieferbar": ["u1"]}}})
    assert "u1" not in lieferbar["o2"]["geraete"]
    assert lieferbar["o2"]["nicht_lieferbar"] == ["u1"]


def test_vollstaendig_zaehlt_schon_belegte_mit():
    g = {"soll": 3, "schon_belegt": 1, "kombinationen": [_k(["B"], True)] * 2}
    assert rl.vollstaendig(g)
    assert not rl.vollstaendig({**g, "schon_belegt": 0})
    assert not rl.vollstaendig({**g, "fehler": "x"})
    assert not rl.vollstaendig(None)


def test_kennzahlen_nur_aus_kimi_jobs(tmp_path):
    k = rl.kennzahlen(_nachtlauf(tmp_path))
    assert k["antworten_je_minute_gemessen"] == 1.0
    assert k["antworten_je_minute"] == rl.ANTWORTEN_JE_MINUTE
    assert k["je_anbieter"] == {"o2": 5.0}
    ohne = rl.kennzahlen(_nachtlauf(tmp_path), {"o2"})
    assert ohne["je_anbieter"] == {}
    assert ohne["minuten_je_kombination"] == rl.MINUTEN_JE_KOMBINATION


JETZT = datetime(2026, 12, 7, 18, 5, tzinfo=UTC)
K = {"antworten_je_minute": 1.0, "minuten_je_kombination": 1.0, "je_anbieter": {}}


def _g(url: str, kombis: int) -> dict:
    return {"url": url, "kombis": kombis, "belegt": {}}


def test_teile_vorrang_und_jedes_geraet_genau_einmal():
    offen = {
        "expert": [_g(f"e{i}", 1) for i in range(50)],
        "Vodafone": [_g(f"v{i}", 40) for i in range(12)],
        "o2": [_g("o0", 3)],
        "Telekom": [_g("t0", 12)],
        "Riese": [_g("r0", 500)],
    }
    teile = rl.teile_bilden(offen, K)
    gesehen = [u for t in teile for u in t["geraete"]]
    assert sorted(gesehen) == sorted(g["url"] for gs in offen.values() for g in gs)
    assert [t["name"] for t in teile][:1] == ["Telekom"]
    assert {t["name"] for t in teile[1:4]} == {"Vodafone"}
    assert teile[4]["name"] == "o2"
    for t in teile:
        assert t["minuten"] <= rl.ZIEL_MINUTEN or len(t["geraete"]) == 1
    namen = [(t["slug"], t["teilname"]) for t in teile]
    assert len(namen) == len(set(namen))


def _belegung(teile: list[dict], schluessel: str, zeit: datetime) -> int:
    """Wie viele Teile eines Schlüssels laufen laut Plan zu ``zeit``."""
    from datetime import timedelta

    n = 0
    for t in teile:
        if not t["modell"].startswith(f"{schluessel}:"):
            continue
        start = datetime.fromisoformat(t["start_geplant"].replace("Z", "+00:00"))
        ende = start + timedelta(minutes=t["minuten"] + rl.RUESTEN_MINUTEN)
        n += start <= zeit < ende
    return n


def test_verteilen_fristen_fenster_und_hoechstens_drei_je_schluessel():
    offen = {
        "Telekom": [_g(f"t{i}", 30) for i in range(40)],
        "Vodafone": [_g(f"v{i}", 40) for i in range(20)],
        "Medimax": [_g(f"m{i}", 1) for i in range(60)],
    }
    k = {"fenster": {"Medimax": "02:00-08:00"}}
    teile = rl.teile_bilden(offen, K)
    v = rl.verteilen(teile, list(rl.SCHLUESSEL), JETZT, k)
    geplant = [t for b in v["bahnen"].values() for t in b]
    assert len(geplant) + len(v["luecken"]) == len(teile)
    for t in geplant:
        ende = datetime.fromisoformat(t["bis"].replace("Z", "+00:00"))
        start = datetime.fromisoformat(t["start_geplant"].replace("Z", "+00:00"))
        assert (ende - start).total_seconds() / 60 >= t["minuten"] + rl.RUESTEN_MINUTEN
        if t["modell"].startswith("nvidia:"):
            assert t["bis"] == "2026-12-08T01:10:00Z"
        if t["name"] == "Medimax":
            assert t["bahn"].startswith("fenster_")
            assert t["start_geplant"] >= "2026-12-08T02:00:00Z"
            assert t["bis"] == "2026-12-08T08:00:00Z"
            assert t["ab"]
        else:
            assert not t["ab"]
    for s in rl.SCHLUESSEL:
        for stunde in range(18, 32):
            zeit = JETZT.replace(hour=stunde % 24, minute=30)
            if stunde >= 24:
                zeit = zeit.replace(day=8)
            assert _belegung(geplant, s, zeit) <= 3
    assert v["bahnen"]["nvidia"][0]["name"] == "Telekom"


def test_fehlender_schluessel_gibt_seine_teile_an_die_anderen():
    teile = rl.teile_bilden({"o2": [_g(f"o{i}", 10) for i in range(30)]}, K)
    v = rl.verteilen(teile, ["nvidia3"], JETZT, {})
    assert {t["modell"] for b in v["bahnen"].values() for t in b} == {
        f"nvidia3:{rl.KIMI}"
    }
    assert v["bahnen"]["nvidia2"] == []
    voll = rl.teile_bilden({"o2": [_g(f"o{i}", 190) for i in range(30)]}, K)
    v2 = rl.verteilen(voll, ["nvidia"], JETZT, {})
    assert v2["luecken"]
    assert all(t["grund"] == "passt vor keiner Frist" for t in v2["luecken"])


def test_plan_schreibt_listen_erledigt_und_matrix(tmp_path):
    aus = tmp_path / "plan"
    ergebnis = rl.plan(
        _nachtlauf(tmp_path / "nacht"), aus, "abc", ["nvidia", "nvidia3"], JETZT, {}
    )
    assert ergebnis["offen"] == {"o2": 5}
    assert "1&1" not in json.dumps(ergebnis)
    erledigt = skript.lies_erledigt(str(aus / "erledigt" / "o2.json"))
    assert erledigt == {"u2": {("A",): "Kasten A"}, "u6": {(): "Kasten "}}
    for t in ergebnis["teile"]:
        liste = json.loads((aus / "listen" / f"o2-{t['teilname']}.json").read_text())
        assert liste["anbieter"] == "o2"
        assert liste["geraete"] == t["geraete"]
    zeilen = dict(z.split("=", 1) for z in rl.matrix(ergebnis).splitlines())
    assert set(zeilen) == set(rl.bahnen_namen())
    jobs = [j for v in zeilen.values() for j in json.loads(v)]
    assert len(jobs) == len(ergebnis["teile"])
    assert all(j["teil"] == "0/1" and j["bis"] for j in jobs)
    assert {j["modell"].split(":")[0] for j in jobs} <= {"nvidia", "nvidia3"}


class _Seite:
    def screenshot(self, **_k: object) -> None:
        return None


class _Browser:
    seite = _Seite()

    def __init__(self) -> None:
        self.geoeffnet = 0

    def oeffne(self, _url: str) -> bool:
        self.geoeffnet += 1
        return True


def test_geraet_klickt_schon_belegte_kombinationen_nicht(tmp_path, monkeypatch):
    def o(text: str) -> dict:
        return {"text": text, "achse": "tarif", "stufe": 0, "einmal": False, "weg": []}

    geklickt: list[list[str]] = []
    monkeypatch.setattr(mg, "achsen", lambda _b, _ki: {"tarif": [o("S"), o("M")]})

    def klicke(_b, _ki, kombi):
        geklickt.append([x["text"] for x in kombi])
        return True

    def lies(_b, _ki):
        return {"werte": {"kasten": "M 9 €"}, "nicht_belegt": [], "belegt": True}

    monkeypatch.setattr(mg, "klicke_kombi", klicke)
    monkeypatch.setattr(mg, "uebernommen", lambda _b, _k: True)
    monkeypatch.setattr(mg, "lies", lies)
    monkeypatch.setattr(mg, "kasten_finden", lambda _b, _k: None)
    ergebnis: dict = {"url": "u", "soll": 0, "kombinationen": []}
    mg.geraet(
        _Browser(),
        None,
        ergebnis,
        tmp_path,
        99,
        1,
        float("inf"),
        lambda: None,
        erledigt={("S",): "S 5 €"},
    )
    assert geklickt == [["M"]]
    assert ergebnis["soll"] == 2
    assert ergebnis["schon_belegt"] == 1
    assert [k["gewaehlt"] for k in ergebnis["kombinationen"]] == [["M"]]
    assert rl.vollstaendig(ergebnis)


def test_vollstaendigkeit_zaehlt_nachtlauf_und_restlauf_zusammen(tmp_path):
    nacht = _nachtlauf(tmp_path / "nacht")
    rest = tmp_path / "rest"
    _schreibe(
        rest / "rest_o2_r0/daten/2026-12-08/o2.json",
        {
            "anbieter": "o2",
            "geraete": [
                {
                    "url": "u2",
                    "soll": 3,
                    "schon_belegt": 1,
                    "kombinationen": [_k(["B"], True), _k(["C"], False)],
                },
                {"url": "u3", "soll": 2, "kombinationen": [_k(["A"], True)]},
            ],
        },
    )
    (z,) = rm.vollstaendigkeit(nacht, rest)
    assert z["gefunden"] == 6
    assert z["nacht"] == {"durchgeklickt": 3, "soll": 7, "belegt": 4, "ki_ausfall": 0}
    assert z["zusammen"] == {
        "durchgeklickt": 4,
        "soll": 9,
        "belegt": 6,
        "ki_ausfall": 0,
    }
    plan = {"nachtlauf": "abc", "teile": [], "offen": {}, "luecken": []}
    text = rm.vollstaendigkeit_md(nacht, rest, plan)
    zeile = "| o2 | 63 (Katalog /e-shop/, mit nicht lieferbaren) | 6 | 3 → 4 | 7 → 9 "
    assert zeile + "| 4 → 6 | 0 |" in text
    assert "| **Summe** | – | 6 | 3 → 4 | 7 → 9 | 4 → 6 | 0 |" in text


def test_ki_ausfall_steht_als_eigene_spalte(tmp_path):
    nacht = _nachtlauf(tmp_path / "nacht")
    rest = tmp_path / "rest"
    ausfall = {"url": "u3", "soll": 0, "fehler": "ki_ausfall", "kombinationen": []}
    _schreibe(
        rest / "rest_o2_r0/daten/2026-12-08/o2.json",
        {"anbieter": "o2", "ki": {"antworten": {}}, "geraete": [ausfall]},
    )
    _schreibe(
        rest / "rest_o2_r0/job.json",
        {"modell": f"nvidia3:{rl.KIMI}", "sekunden": 600},
    )
    (z,) = rm.vollstaendigkeit(nacht, rest)
    assert z["zusammen"]["ki_ausfall"] == 1
    assert z["zusammen"]["durchgeklickt"] == 3
    zeilen = rm.messung(nacht, rest, {"teile": [], "offen": {}}).splitlines()
    job = next(z for z in zeilen if z.startswith("| rest_o2_r0 |"))
    assert job.endswith("| 0 | 0 | 0 | 0 | 1 |")
    luecke = {"name": "Medimax", "teilname": "r0", "geraete": ["m"], "grund": "x"}
    text = rm.vollstaendigkeit_md(nacht, rest, {"luecken": [luecke]})
    assert "- Medimax r0: 1 Geräte, x" in text
