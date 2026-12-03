"""``scripts/gegenprobe.py``: Plan mit Teilen, ein Teil je Aufruf, Abstand je Teil.

Der Plan (``--plan``) nennt Jobnamen; ein Aufruf mit ``--anbieter o2-teil2von4`` besucht
jeden vierten Seitenbesuch der Prüfreihenfolge, alle Teile zusammen jeden einmal; der
Abstand zum Host ist in jedem Teil n-mal so groß (``tor``). Ohne Netz und ohne Uhr.
"""

from __future__ import annotations

import json

import pytest
from gegenprobe_nacht import satz
from test_beleg_skripte import lade_skript

from telco_radar import gegenprobe_umlauf as um
from telco_radar.collect.geraete import gegenprobe_schritte as schritte

SKRIPT = lade_skript("gegenprobe")
D = "2026-11-22"


def _wurzel(tmp_path, saetze):
    (tmp_path / "data/state").mkdir(parents=True)
    (tmp_path / "config").mkdir()
    (tmp_path / "config/geraete_quellen.yaml").write_text("quellen: []\n", "utf-8")
    bestand = {"updated": D, "buendel": saetze}
    pfad = tmp_path / "data/state/geraete_tco.json"
    pfad.write_text(json.dumps(bestand), encoding="utf-8")
    return tmp_path


def _saetze(anbieter: str, zahl: int) -> list[dict]:
    return [
        satz(n, anbieter, first_seen="2026-11-01", abgerufen_am=D) for n in range(zahl)
    ]


def test_plan_nennt_teile_fuer_o2_und_einen_job_fuer_wenig(tmp_path, capsys):
    root = _wurzel(tmp_path, _saetze("o2", 1_500) + _saetze("congstar", 20))
    assert SKRIPT.main(["--root", str(root), "--datum", D, "--plan"]) == 0
    namen = json.loads(capsys.readouterr().out)
    o2 = [n for n in namen if n.startswith("o2")]
    assert o2 == [f"o2-teil{k}von{um.TEILE_MAX}" for k in range(1, um.TEILE_MAX + 1)]
    assert [n for n in namen if not n.startswith("o2")] == ["congstar"]


def test_teile_besuchen_zusammen_jede_seite_einmal(tmp_path, monkeypatch):
    root = _wurzel(tmp_path, _saetze("o2", 40))
    gesehen: dict[str, tuple[list, int]] = {}

    def laufe(args, gruppen, saetze, datum, ua, ende, teile=1, teil=1):
        gesehen[args.anbieter[0]] = (gruppen, teile)
        return [], {}, []

    monkeypatch.setattr(SKRIPT, "laufe", laufe)
    monkeypatch.setattr(SKRIPT, "veroeffentliche", lambda *a, **k: None)
    for k in (1, 2, 3):
        name = f"o2-teil{k}von3"
        ausgabe = tmp_path / f"{name}.jsonl"
        argumente = ["--root", str(root), "--datum", D, "--anbieter", name]
        assert SKRIPT.main([*argumente, "--ausgabe", str(ausgabe)]) == 0
    assert {t for _, t in gesehen.values()} == {3}
    ids = [g[0][0] for gruppen, _ in gesehen.values() for g in gruppen]
    assert len(ids) == len(set(ids)) == 40, "lückenlos und ohne Überschneidung"
    assert (
        max(len(g) for g, _ in gesehen.values())
        - min(len(g) for g, _ in gesehen.values())
        <= 1
    )


def test_gemischte_teile_sind_ein_eingabefehler(tmp_path, capsys):
    root = _wurzel(tmp_path, _saetze("o2", 2))
    argumente = ["--root", str(root), "--datum", D, "--plan"]
    gemischt = ["--anbieter", "o2-teil1von2", "--anbieter", "congstar-teil1von3"]
    assert SKRIPT.main([*argumente, *gemischt]) == SKRIPT.FEHLER_EINGABE
    assert "--anbieter unlesbar" in capsys.readouterr().err
    assert SKRIPT.main([*argumente, "--anbieter", "o2-teil1von2"]) == 0


@pytest.mark.parametrize("teile", [1, 3])
def test_abstand_zum_host_gilt_je_teil_n_fach(monkeypatch, teile):
    """Drei gleichzeitige Teile fragen zusammen nicht öfter an als ein Job: je Teil
    das Dreifache des Abstands (hier der ``mindestabstand_s`` von 5 s)."""
    schlaf: list[float] = []
    uhr = [100.0]
    monkeypatch.setattr(schritte.time, "monotonic", lambda: uhr[0])
    monkeypatch.setattr(schritte.time, "sleep", schlaf.append)

    class _Antwort:
        status_code, text = 404, ""

    from telco_radar.collect import http

    monkeypatch.setattr(http, "get", lambda *a, **k: _Antwort())
    from datetime import UTC, datetime

    vor_laden = schritte.tor(
        "TestKennung", 5.0, lambda: datetime(2026, 11, 22, 3, tzinfo=UTC), teile
    )
    vor_laden("https://www.telekom.de/a")
    vor_laden("https://www.telekom.de/b")
    assert schlaf[-1] == pytest.approx(5.0 * teile)


def test_ablegen_meldet_den_fehlenden_teil_nicht_den_ganzen_anbieter(tmp_path):
    """Fehlt die Teildatei von ``o2-teil2von3``, steht o2 einmal als Lauf ohne Messung
    da; die abgelegten Teile 1 und 3 bleiben unberührt."""
    ablegen = lade_skript("gegenprobe_ablegen")
    for name in ("o2-teil1von3", "o2-teil3von3"):
        (tmp_path / f"{name}.lauf.json").write_text("[]", encoding="utf-8")
    erwartet = ["o2-teil1von3", "o2-teil2von3", "o2-teil3von3", "congstar"]
    luecken = ablegen.fehlende(tmp_path, erwartet, D)
    assert [(lauf["anbieter"], lauf["lauf_id"]) for lauf in luecken] == [
        ("o2", f"fehlt-{D}-o2-teil2von3-o2"),
        ("congstar", f"fehlt-{D}-congstar-congstar"),
    ]
    assert all(lauf["besuche"] is None for lauf in luecken)


def test_gleichzeitige_teile_fragen_den_host_nie_dichter_als_der_abstand_an(
    monkeypatch,
):
    """Drei gleichzeitig gestartete Teile laden ihre erste Adresse nicht alle sofort:
    Teil k wartet (k-1) x Abstand, so liegen zwei Anfragen an den Host nie dichter als
    der Einzel-Abstand."""
    uhr = [1000.0]
    schlaf: list[float] = []
    monkeypatch.setattr(schritte.time, "monotonic", lambda: uhr[0])
    monkeypatch.setattr(schritte.time, "sleep", schlaf.append)

    class _Antwort:
        status_code, text = 404, ""

    from datetime import UTC, datetime

    from telco_radar.collect import http

    monkeypatch.setattr(http, "get", lambda *a, **k: _Antwort())

    def jetzt():
        return datetime(2026, 11, 22, 3, tzinfo=UTC)

    anfragen = []
    for teil in (1, 2, 3):
        tor = schritte.tor("T", 5.0, jetzt, 3, teil)
        schlaf.clear()
        tor("https://www.telekom.de/a")
        anfragen.append(uhr[0] + sum(schlaf))
    anfragen.sort()
    luecken = [b - a for a, b in zip(anfragen, anfragen[1:], strict=False)]
    assert min(luecken) >= 5.0, luecken
