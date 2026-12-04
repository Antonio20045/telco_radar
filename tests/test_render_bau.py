"""Seit 04.12.2026 baut Render die Seite selbst; ``site/`` liegt nicht im Repo.

Feste Daten, ohne Netz und Uhr (CLAUDE.md Regel 7): ``render_site`` wird ersetzt,
die Bildquelle antwortet über einen MockTransport.
"""

from __future__ import annotations

import importlib.util
import io
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from telco_radar import bild_quellen
from telco_radar.report import bilder as report_bilder

WURZEL = Path(__file__).resolve().parents[1]
URL = "https://presse.example.test/bild.jpg"


def _bau_modul(monkeypatch):
    monkeypatch.syspath_prepend(str(WURZEL / "scripts"))
    spec = importlib.util.spec_from_file_location(
        "render_bau", WURZEL / "scripts" / "render_bau.py"
    )
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _jpeg() -> bytes:
    puffer = io.BytesIO()
    bild = Image.new("RGB", (1600, 900), (40, 90, 160))
    bild.paste((230, 200, 40), (400, 225, 800, 450))
    bild.save(puffer, "JPEG")
    return puffer.getvalue()


def _bildquelle(monkeypatch, abrufe: list[str]) -> None:
    def handler(anfrage: httpx.Request) -> httpx.Response:
        abrufe.append(str(anfrage.url))
        return httpx.Response(
            200, content=_jpeg(), headers={"content-type": "image/jpeg"}
        )

    monkeypatch.setattr(report_bilder, "TRANSPORT", httpx.MockTransport(handler))


def test_benannter_ausfall_haelt_den_bau_nicht_auf_und_bilder_kommen(
    tmp_path, monkeypatch, capsys
):
    bau = _bau_modul(monkeypatch)
    ordner = tmp_path / "data" / "state" / "report_images"
    bild_quellen.merke(ordner, "genannt-800.jpg", URL, 800, 800, 450)
    aufrufe = []

    def render_site(site, berichte, cfg):
        aufrufe.append((site, berichte))
        site.mkdir(parents=True)
        (site / "index.html").write_text('<img src="images/genannt-800.jpg">')
        return [SimpleNamespace(teil="Geräte", grund="Probe")]

    monkeypatch.setattr(bau, "render_site", render_site)
    monkeypatch.setattr(bau, "load_config", lambda wurzel: {})
    abrufe: list[str] = []
    _bildquelle(monkeypatch, abrufe)

    assert bau.main(["--root", str(tmp_path)]) == 0
    assert aufrufe == [(tmp_path / "site", tmp_path / "data" / "reports")]
    assert "AUSFALL Geräte: Probe" in capsys.readouterr().out
    with Image.open(tmp_path / "site" / "images" / "genannt-800.jpg") as im:
        assert im.size == (800, 450)
    assert abrufe == [URL]


def test_absturz_beim_bauen_bricht_den_render_bau_ab(tmp_path, monkeypatch):
    bau = _bau_modul(monkeypatch)

    def render_site(site, berichte, cfg):
        raise RuntimeError("Vorlage kaputt")

    monkeypatch.setattr(bau, "render_site", render_site)
    monkeypatch.setattr(bau, "load_config", lambda wurzel: {})
    with pytest.raises(RuntimeError, match="Vorlage kaputt"):
        bau.main(["--root", str(tmp_path)])
    assert not (tmp_path / "site" / "bilder-bilanz.json").exists()


def test_site_ist_vom_repo_ausgeschlossen():
    zeilen = (WURZEL / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "site/" in zeilen
