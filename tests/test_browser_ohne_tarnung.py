"""Kein Browser verbirgt den Websites, dass er automatisch läuft."""

import sys
import types

import pytest

from telco_radar.collect.newsroom_js import render_html
from telco_radar.preise import telekom_browser


class _Gestartet(Exception):
    """Der Browser wäre jetzt offen; mehr braucht der Test nicht."""


class _Playwright:
    def __init__(self):
        self.chromium = self
        self.schalter = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def launch(self, args=(), **_):
        self.schalter = list(args)
        raise _Gestartet


def _telekom():
    telekom_browser.main()


def _newsroom():
    render_html("https://example.invalid/", 1.0, "TelcoRadar")


@pytest.mark.parametrize("oeffne", [_telekom, _newsroom])
def test_der_browser_gibt_sich_als_automatisch_zu_erkennen(oeffne, monkeypatch):
    playwright = _Playwright()
    monkeypatch.setitem(
        sys.modules,
        "playwright.sync_api",
        types.SimpleNamespace(sync_playwright=lambda: playwright),
    )
    with pytest.raises(_Gestartet):
        oeffne()
    assert not [s for s in playwright.schalter if "AutomationControlled" in s]
