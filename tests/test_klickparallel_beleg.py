"""Parallellauf-Prüfung: eine „läuft“-Antwort wird belegt, bevor ein Shard aufgibt.

Klick-Nachtlauf 23.11.2026 (Run 45086206738): Shard telekom-10 las 0 Seiten, Log
„nicht_gelesen verschoben: Radarlauf läuft (radar.yml, in_progress)“ um 00:02:08, 23
Seiten überfällig. Es lief kein radar.yml (der letzte endete am 22.11. 18:45 UTC); die
anderen Shards bekamen von derselben API ab 00:02:21 „frei“. Erwartet: eine positive
Antwort gilt erst, wenn die Einzelabfrage des Laufs (``runs/<id>``) ihn nicht als
``completed`` führt, er nicht älter als ``LAUF_HOECHSTENS`` ist und eine erneute Frage
nach kurzer Pause (gegen die Restzeit des Jobs) ihn bestätigt. Das Log nennt den Lauf.
Testdoppel statt GitHub-API, keine Uhr, kein Schlaf.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from telco_radar.collect.geraete.klickparallel import (
    LAUF_HOECHSTENS,
    NACHFRAGE_PAUSE_S,
    NACHFRAGEN,
    RESERVE_S,
    GithubLaeufe,
    aus_umgebung,
)

REPO = "Antonio20045/telco_radar"
API = "https://api.example.test"
JETZT = datetime(2026, 11, 23, 0, 2, 8, tzinfo=UTC)


def _lauf(kennung=99, status="in_progress", vor=timedelta(minutes=10), **mehr):
    start = (JETZT - vor).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "id": kennung,
        "status": status,
        "created_at": start,
        "run_started_at": start,
        "head_branch": "main",
        "event": "schedule",
        **mehr,
    }


class Api:
    """GitHub-API in Runden: ``runden[i]`` bildet (Workflow, Zustand) auf die Läufe der
    Runde ab; die Runde wechselt mit jeder Pause. ``einzel``: id -> (HTTP, Lauf)."""

    def __init__(self, runden, einzel=None):
        self.runden, self.einzel = runden, einzel or {}
        self.runde, self.urls, self.pausen = 0, [], []

    def pause(self, sekunden: float) -> None:
        self.pausen.append(sekunden)
        self.runde += 1

    def __call__(self, url, kopf):
        self.urls.append(url)
        if "/workflows/" not in url:
            kennung = int(url.rsplit("/", 1)[1])
            status, lauf = self.einzel.get(kennung, (404, {}))
            return status, json.dumps(lauf)
        datei = url.split("/workflows/")[1].split("/")[0]
        zustand = url.split("status=")[1].split("&")[0]
        runde = self.runden[min(self.runde, len(self.runden) - 1)]
        laeufe = runde.get((datei, zustand), [])
        return 200, json.dumps({"total_count": len(laeufe), "workflow_runs": laeufe})


def _pruefung(api, rest=lambda: 3600.0, uhr=lambda: JETZT):
    return GithubLaeufe(
        REPO, "ghs_TESTTOKEN", API, api, uhr=uhr, pause=api.pause, rest=rest
    )


RADAR = ("radar.yml", "in_progress")


def test_einzelabfrage_completed_widerlegt_die_liste():
    """Die Liste führt den Lauf, die Einzelabfrage nennt ihn beendet: frei."""
    api = Api([{RADAR: [_lauf(99)]}], {99: (200, _lauf(99, status="completed"))})

    assert GithubLaeufe(REPO, "t", API, api, uhr=lambda: JETZT)() is None
    assert any(u.endswith("/actions/runs/99") for u in api.urls)


def test_ein_lauf_aelter_als_die_obergrenze_sperrt_nicht(caplog):
    alt = _lauf(7, vor=LAUF_HOECHSTENS + timedelta(minutes=1))
    api = Api([{RADAR: [alt]}], {7: (200, alt)})

    with caplog.at_level("WARNING"):
        assert GithubLaeufe(REPO, "t", API, api, uhr=lambda: JETZT)() is None
    assert "radar.yml: Lauf 7" in caplog.text


def test_gegenprobe_knapp_unter_der_obergrenze_sperrt():
    knapp = _lauf(7, vor=LAUF_HOECHSTENS - timedelta(minutes=1))
    api = Api([{RADAR: [knapp]}], {7: (200, knapp)})

    assert GithubLaeufe(REPO, "t", API, api, uhr=lambda: JETZT)() == (
        "Radarlauf läuft (radar.yml, in_progress)"
    )


def test_eine_antwort_ohne_lauf_in_der_liste_verschwindet_bei_der_nachfrage():
    """Nachtlauf 23.11.: ``total_count`` 1, aber kein Lauf aufgelistet; die nächste
    Frage nach der Pause sagt „frei“. Vorher gab der Shard nach der ersten auf."""
    leer = Api([{}])
    flackert = _FlackertOhneListe()

    assert _pruefung(leer)() is None and leer.pausen == []
    assert _pruefung(flackert)() is None
    assert flackert.pausen == [NACHFRAGE_PAUSE_S]


class _FlackertOhneListe(Api):
    def __init__(self):
        super().__init__([{}])

    def __call__(self, url, kopf):
        if self.runde == 0 and "/workflows/radar.yml/" in url and "in_progress" in url:
            return 200, json.dumps({"total_count": 1, "workflow_runs": []})
        return super().__call__(url, kopf)


def test_ein_bestaetigter_lauf_sperrt_und_das_log_nennt_ihn(caplog):
    lauf = _lauf(45085000001, vor=timedelta(minutes=10), run_number=412)
    api = Api([{RADAR: [lauf]}], {45085000001: (200, lauf)})

    with caplog.at_level("WARNING"):
        grund = _pruefung(api)()

    assert grund == "Radarlauf läuft (radar.yml, in_progress)"
    assert api.pausen == [NACHFRAGE_PAUSE_S] * NACHFRAGEN
    assert "45085000001" in caplog.text
    assert "2026-11-22T23:52:08Z" in caplog.text
    assert "main" in caplog.text and "schedule" in caplog.text
    assert f"{NACHFRAGEN + 1} Fragen" in caplog.text


def test_die_abfrage_gilt_dem_workflow_der_pruefung_nicht_einem_anderen():
    api = Api([{}])
    _pruefung(api)()

    laeufe = [u for u in api.urls if "/workflows/" in u]
    assert {u.split("/workflows/")[1].split("/")[0] for u in laeufe} == {
        "geraete.yml",
        "klick.yml",
        "radar.yml",
    }
    assert all(u.startswith(f"{API}/repos/{REPO}/actions/workflows/") for u in laeufe)


def test_ohne_restzeit_fuer_die_pause_wird_nicht_gewartet(caplog):
    lauf = _lauf(5)
    api = Api([{RADAR: [lauf]}], {5: (200, lauf)})
    knapp = _pruefung(api, rest=lambda: NACHFRAGE_PAUSE_S + RESERVE_S - 1)

    with caplog.at_level("WARNING"):
        assert knapp() == "Radarlauf läuft (radar.yml, in_progress)"
    assert api.pausen == []
    assert "nicht nachgefragt" in caplog.text


def test_gegenprobe_mit_genug_restzeit_wird_gewartet():
    lauf = _lauf(5)
    api = Api([{RADAR: [lauf]}], {5: (200, lauf)})

    assert _pruefung(api, rest=lambda: NACHFRAGE_PAUSE_S + RESERVE_S + 1)()
    assert api.pausen != []


def test_die_restzeit_wird_vor_jeder_pause_neu_gefragt():
    lauf = _lauf(5)
    api = Api([{RADAR: [lauf]}], {5: (200, lauf)})
    reste = iter([1000.0, 1.0, 1.0, 1.0])

    assert _pruefung(api, rest=lambda: next(reste))()
    assert len(api.pausen) == 1


def test_eine_unlesbare_einzelabfrage_widerlegt_nichts():
    lauf = _lauf(5)
    api = Api([{RADAR: [lauf]}], {5: (500, {})})

    assert _pruefung(api, rest=lambda: 0.0)() == (
        "Radarlauf läuft (radar.yml, in_progress)"
    )


def test_ohne_rest_funktion_gibt_es_keine_nachfrage():
    lauf = _lauf(5)
    api = Api([{RADAR: [lauf]}], {5: (200, lauf)})
    pruefung = GithubLaeufe(REPO, "t", API, api, uhr=lambda: JETZT, pause=api.pause)

    assert pruefung()
    assert api.pausen == []


@pytest.mark.parametrize("rest", [None, lambda: 99.0])
def test_aus_umgebung_reicht_die_restzeit_durch(rest):
    umgebung = {"GITHUB_REPOSITORY": REPO, "GITHUB_TOKEN": "t", "GITHUB_API_URL": API}
    pruefung = aus_umgebung(umgebung, rest=rest)

    assert isinstance(pruefung, GithubLaeufe) and pruefung.rest is rest
