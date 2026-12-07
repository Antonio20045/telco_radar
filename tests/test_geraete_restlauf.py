"""Restlauf der Gerätemethode: nur offene Geräte, belegte Kombinationen werden
übersprungen, Teile passen ins Zeitfenster, Vollständigkeit zählt beide Läufe."""

from __future__ import annotations

import json
from pathlib import Path

from scripts import geraete_methode as skript
from scripts import geraete_restlauf as rl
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
    u4 mit Fehler. 1&1 hat eine Liste, darf aber nie in den Plan."""
    _schreibe(
        wurzel / "erkennen_o2_0v1/liste.json",
        {
            "anbieter": "o2",
            "start": "https://o2.test/",
            "datum": "2026-12-06",
            "geraete": ["u1", "u2", "u3", "u4"],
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
    lauf["geraete"] = [u1, u2, u4]
    _schreibe(wurzel / "teil_o2_0v2/daten/2026-12-06/o2-teil-0.json", lauf)
    _schreibe(
        wurzel / "teil_o2_0v2/job.json",
        {"art": "teil", "modell": "nvidia:moonshotai/kimi", "sekunden": 1800},
    )
    u9 = {"url": "u9", "soll": 3, "kombinationen": [_k(["A"], False)] * 3}
    gemini = {"anbieter": "o2", "ki": {"antworten": {"google:g": 6}}, "geraete": [u9]}
    _schreibe(wurzel / "teil_o2_1v2/daten/2026-12-06/o2-teil-1.json", gemini)
    _schreibe(
        wurzel / "teil_o2_1v2/job.json",
        {"art": "teil", "modell": "nvidia2:mistralai/mistral", "sekunden": 900},
    )
    return wurzel


def test_rest_nimmt_nur_offene_geraete_und_merkt_belegte(tmp_path):
    offen = rl.rest(_nachtlauf(tmp_path))
    assert set(offen) == {"o2"}
    urls = [g["url"] for g in offen["o2"]]
    assert urls == ["u2", "u3", "u4"]
    u2, u3, _ = offen["o2"]
    assert u2["belegt"] == {("A",): "Kasten A"}
    assert u2["kombis"] == 2
    assert u3["kombis"] == 3
    assert u3["belegt"] == {}


def test_vollstaendig_zaehlt_schon_belegte_mit():
    g = {"soll": 3, "schon_belegt": 1, "kombinationen": [_k(["B"], True)] * 2}
    assert rl.vollstaendig(g)
    assert not rl.vollstaendig({**g, "schon_belegt": 0})
    assert not rl.vollstaendig({**g, "fehler": "x"})
    assert not rl.vollstaendig(None)


def test_kennzahlen_aus_dem_nachtlauf(tmp_path):
    k = rl.kennzahlen(_nachtlauf(tmp_path))
    assert k["kimi"]["antworten_je_minute"] == 1.0
    assert k["kimi"]["minuten_je_kombination"] == 7.5
    assert k["gemini"]["antworten_je_minute"] == 0.4
    assert k["gemini"]["minuten_je_kombination"] == 5.0


def test_teile_passen_ins_zeitfenster_und_jeder_geraet_genau_einmal():
    k = {
        "kimi": {"antworten_je_minute": 1.0, "minuten_je_kombination": 1.0},
        "gemini": {"antworten_je_minute": 0.5, "minuten_je_kombination": 2.0},
    }

    def g(url: str, kombis: int) -> dict:
        return {"url": url, "kombis": kombis, "belegt": {}}

    offen = {
        "Vodafone": [g(f"v{i}", 40) for i in range(12)],
        "expert": [g(f"e{i}", 1) for i in range(50)],
        "Riese": [g("r0", 500)],
    }
    teile = rl.schneiden(offen, k)
    gesehen = [u for t in teile for u in t["geraete"]]
    assert sorted(gesehen) == sorted(g["url"] for gs in offen.values() for g in gs)
    for t in teile:
        assert t["minuten"] <= rl.ZIEL_MINUTEN or len(t["geraete"]) == 1
        assert t["modell"] == rl.MODELL[t["bahn"]]
    namen = [(t["slug"], t["teilname"]) for t in teile]
    assert len(namen) == len(set(namen))
    assert {t["bahn"] for t in teile} == {"kimi", "gemini"}
    kimi = [t["name"] for t in teile if t["bahn"] == "kimi"]
    assert len(set(kimi[:3])) == min(3, len(set(kimi)))


def test_plan_schreibt_listen_erledigt_und_matrix(tmp_path):
    aus = tmp_path / "plan"
    ergebnis = rl.plan(_nachtlauf(tmp_path / "nacht"), aus, "abc")
    assert ergebnis["offen"] == {"o2": 3}
    assert "1&1" not in json.dumps(ergebnis)
    erledigt = skript.lies_erledigt(str(aus / "erledigt" / "o2.json"))
    assert erledigt == {"u2": {("A",): "Kasten A"}}
    for t in ergebnis["teile"]:
        liste = json.loads((aus / "listen" / f"o2-{t['teilname']}.json").read_text())
        assert liste["anbieter"] == "o2"
        assert liste["geraete"] == t["geraete"]
    zeilen = dict(z.split("=", 1) for z in rl.matrix(ergebnis).splitlines())
    jobs = json.loads(zeilen["kimi"]) + json.loads(zeilen["gemini"])
    assert len(jobs) == len(ergebnis["teile"])
    assert all(j["teil"] == "0/1" for j in jobs)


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
    (z,) = rl.vollstaendigkeit(nacht, rest)
    assert z["gefunden"] == 4
    assert z["nacht"] == {"durchgeklickt": 1, "soll": 5, "belegt": 3}
    assert z["zusammen"] == {"durchgeklickt": 2, "soll": 7, "belegt": 5}
    text = rl.messung(nacht, rest, {"nachtlauf": "abc", "teile": [], "offen": {}})
    assert "| o2 | 4 | 1 → 2 | 5 → 7 | 3 → 5 |" in text
    assert "| **Summe** | 4 | 1 → 2 | 5 → 7 | 3 → 5 |" in text
