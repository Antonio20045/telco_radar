"""Neustart 02.12.2026: fremde Bilder liegen nicht im Repo, nur ihre Quelle.

Die Pipeline merkt sich je abgelegtem Bild die Quell-URL; ohne Datei gilt das Bild
für die Seite weiter als vorhanden, und der Render-Bau holt es nach. Feste Daten,
ohne Netz und Uhr (CLAUDE.md Regel 7).
"""

from __future__ import annotations

import importlib.util
import io
from pathlib import Path

import httpx
import pytest
from PIL import Image

from telco_radar import bild_quellen
from telco_radar.report import bilder as report_bilder

WURZEL = Path(__file__).resolve().parents[1]
URL = "https://presse.example.test/bild.jpg"


def _jpeg(breite: int, hoehe: int) -> bytes:
    puffer = io.BytesIO()
    bild = Image.new("RGB", (breite, hoehe), (40, 90, 160))
    bild.paste((230, 200, 40), (breite // 4, hoehe // 4, breite // 2, hoehe // 2))
    bild.save(puffer, "JPEG")
    return puffer.getvalue()


def _client(abrufe: list[str]) -> httpx.Client:
    def handler(anfrage: httpx.Request) -> httpx.Response:
        abrufe.append(str(anfrage.url))
        return httpx.Response(
            200, content=_jpeg(1600, 900), headers={"content-type": "image/jpeg"}
        )

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_abgelegtes_bild_merkt_sich_seine_quelle_und_bleibt_ohne_datei_bekannt(
    tmp_path,
):
    ordner = tmp_path / "data" / "state" / "report_images"
    abrufe: list[str] = []
    with _client(abrufe) as client:
        name, w, h = report_bilder.lade_und_lege_ab(URL, ordner, 800, client)
        assert (w, h) == (800, 450)
        assert bild_quellen.lade(ordner)[name] == {
            "url": URL,
            "breite": 800,
            "w": 800,
            "h": 450,
            "art": "zeitung",
        }
        (ordner / name).unlink()
        assert name in bild_quellen.vorhanden(ordner)
        assert report_bilder.lade_und_lege_ab(URL, ordner, 800, client) == (
            name,
            800,
            450,
        )
    assert abrufe == [URL], (
        "das zweite Mal kommt das Bild aus der Quellenliste, ohne Abruf"
    )


def test_ungenanntes_bild_fliegt_aus_der_quellenliste(tmp_path):
    ordner = tmp_path / "report_images"
    bild_quellen.merke(ordner, "a.jpg", URL, 800, 800, 450)
    bild_quellen.merke(ordner, "b.jpg", URL + "?b", 800, 800, 450)
    assert bild_quellen.behalte(ordner, {"a.jpg"}) == 1
    assert set(bild_quellen.lade(ordner)) == {"a.jpg"}


def _bau_modul():
    spec = importlib.util.spec_from_file_location(
        "bilder_holen", WURZEL / "scripts" / "bilder_holen.py"
    )
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_render_bau_holt_nur_genannte_bilder_und_rechnet_sie_herunter(
    tmp_path, monkeypatch
):
    bau = _bau_modul()
    ordner = tmp_path / "data" / "state" / "report_images"
    bild_quellen.merke(ordner, "genannt-800.jpg", URL, 800, 800, 450)
    bild_quellen.merke(ordner, "ungenannt-800.jpg", URL + "?x", 800, 800, 450)
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text('<img src="images/genannt-800.jpg" alt="">')
    abrufe: list[str] = []

    def handler(anfrage: httpx.Request) -> httpx.Response:
        abrufe.append(str(anfrage.url))
        return httpx.Response(
            200, content=_jpeg(1600, 900), headers={"content-type": "image/jpeg"}
        )

    monkeypatch.setattr(report_bilder, "TRANSPORT", httpx.MockTransport(handler))
    assert bau.main(["--root", str(tmp_path)]) == 0
    with Image.open(site / "images" / "genannt-800.jpg") as im:
        assert im.size == (800, 450)
    assert not (site / "images" / "ungenannt-800.jpg").exists()
    assert abrufe == [URL]


def test_render_bau_scheitert_laut_wenn_kein_bild_zu_holen_ist(tmp_path, monkeypatch):
    bau = _bau_modul()
    ordner = tmp_path / "data" / "state" / "promo_images"
    bild_quellen.merke(ordner, "p-1280.jpg", URL, 1280, 1280, 720)
    site = tmp_path / "site"
    site.mkdir()
    (site / "promo.html").write_text('<img src="promo/images/p-1280.jpg">')
    monkeypatch.setattr(
        report_bilder, "TRANSPORT", httpx.MockTransport(lambda r: httpx.Response(404))
    )
    assert bau.main(["--root", str(tmp_path)]) == 1
    assert '"fehlend"' in (site / "bilder-bilanz.json").read_text()


@pytest.mark.parametrize(
    "ordner",
    [
        "data/state/report_images/",
        "data/state/diff_images/",
        "data/state/promo_images/",
        "data/state/ki_videos/",
        "site/images/",
        "site/promo/images/",
    ],
)
def test_fremde_bildordner_sind_vom_repo_ausgeschlossen(ordner):
    zeilen = (WURZEL / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ordner in zeilen


def test_render_bau_versucht_ein_gescheitertes_bild_ein_zweites_mal(
    tmp_path, monkeypatch
):
    """04.12.2026: mobile.1und1.de lieferte dem Render-Bau 23 Bilder nicht."""
    bau = _bau_modul()
    monkeypatch.setattr(bau, "NACHVERSUCH_PAUSE_S", 0)
    ordner = tmp_path / "data" / "state" / "promo_images"
    bild_quellen.merke(ordner, "p-1280.jpg", URL, 1280, 1280, 720)
    site = tmp_path / "site"
    site.mkdir()
    (site / "promo.html").write_text('<img src="promo/images/p-1280.jpg">')
    abrufe: list[str] = []

    def handler(anfrage: httpx.Request) -> httpx.Response:
        abrufe.append(str(anfrage.url))
        if len(abrufe) == 1:
            return httpx.Response(429)
        return httpx.Response(
            200, content=_jpeg(1600, 900), headers={"content-type": "image/jpeg"}
        )

    monkeypatch.setattr(report_bilder, "TRANSPORT", httpx.MockTransport(handler))
    assert bau.main(["--root", str(tmp_path)]) == 0
    assert (site / "promo" / "images" / "p-1280.jpg").exists()
    assert abrufe == [URL, URL]
