"""Nachbesserung PR #216 (Prüferbefunde): verdeckter Preis, zweites Limit, Limit nicht
lesbar, Datum aus dem Klick-Ergebnis, „groß“ je Preis. Feste Daten, ohne Netz und Uhr
(CLAUDE.md Regel 7)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from beleg_attrappe import AttrappeReleases
from test_beleg_bogen import (
    LimitReleases,
    Mitschnitt,
    viele,
)
from test_belege_je_zeile_ablage import (
    HEUTE,
    baue_aufbau,
    beleg,
    hochgeladen,
    kurz,
    satz,
)

from telco_radar.beleg_ablage import VERSUCHE, GhFehler, veroeffentliche
from telco_radar.beleg_manifest import baue_manifest

FIX = Path(__file__).parent / "fixtures" / "belege_bogen"


@pytest.fixture
def aufbau(tmp_path, monkeypatch):
    return baue_aufbau(tmp_path, monkeypatch)


def test_verdeckter_preis_wird_kein_streifen(tmp_path):
    """Echte 1&1-Bilder vom 22.11.: bei 142 von 994 liegt der feste Seitenkopf über dem
    Preis, die Ziffern sind abgeschnitten. Ein solches Bild darf nicht als Beleg einer
    Zeile gelten; die Auslassung steht im Protokoll."""
    from telco_radar.beleg_bogen import Kachel, baue_boegen

    gut = Kachel(beleg(1), FIX / "lesbar.webp", "1&1 All-Net-Flat S · 24 Raten")
    verdeckt = Kachel(beleg(2), FIX / "verdeckt.webp", "1&1 Unlimited · 24 Raten")
    boegen, protokoll = baue_boegen(
        "samsung-galaxy-s26-256", "1-1", HEUTE, [gut, verdeckt], tmp_path
    )
    ids = [i for b in boegen for i in b.beleg_ids]
    assert gut.beleg_id in ids, "Kontrolle: das lesbare Bild bleibt Streifen"
    assert verdeckt.beleg_id not in ids
    assert any(kurz(2) in z and "Preis im Bild verdeckt" in z for z in protokoll), (
        protokoll
    )


class SekundaeresLimit(AttrappeReleases):
    aufrufe = 0

    def hochladen(self, tag, dateien):
        SekundaeresLimit.aufrufe += 1
        raise GhFehler(
            f"gh release upload {tag}: Exit 1: HTTP 403: You have exceeded a secondary "
            "rate limit. Please wait a few minutes before you try again."
        )


def test_nach_sekundaerem_limit_kein_weiteres_paket(tmp_path):
    """GitHub verlangt Pause und droht sonst mit Sperre: ein Versuch, dann Schluss,
    der Rest heißt nicht veröffentlicht (Ratenlimit)."""
    SekundaeresLimit.aufrufe = 0
    pausen: list[float] = []
    bilanz = veroeffentliche(
        viele(tmp_path, 400), HEUTE, SekundaeresLimit(), schlaf=pausen.append
    )
    assert SekundaeresLimit.aufrufe == 1 < VERSUCHE and pausen == []
    assert bilanz.ratenlimit == 400 and bilanz.fehlgeschlagen == 0


def test_ein_nicht_lesbares_limit_wird_benannt_nicht_verschwiegen(tmp_path):
    """Vorher gab ``verbleibend`` still ``None`` zurück: die Reserve war ungeprüft, und
    niemand sah es."""

    class Unlesbar(LimitReleases):
        def verbleibend(self):
            raise GhFehler("gh api rate_limit: Exit 1: kein Zugriff")

    gh = Unlesbar(rest=0)
    bilanz = veroeffentliche(viele(tmp_path, 3), HEUTE, gh, schlaf=lambda s: None)
    assert bilanz.hochgeladen == 3, "der Lauf geht weiter (403 wird ohnehin behandelt)"
    assert any("Limit nicht lesbar, Reserve ungeprüft" in z for z in bilanz.hinweise())


def test_der_tag_der_boegen_kommt_aus_dem_klick_ergebnis_nicht_aus_der_uhr(aufbau):
    """Ein Lauf nach Mitternacht (Uhr: 22.11.) für Messungen vom 21.11. legt Bögen und
    Release unter dem 21.11. ab."""
    aufbau.lege([satz("M", 20.0, beleg(1))], datum="2026-11-21")
    gh = Mitschnitt()
    assert aufbau.lauf(gh) == 0
    assert sorted(gh.stand) == ["belege-2026-11-21"]
    (name,) = hochgeladen(gh)
    assert "__2026-11-21__" in name


def test_gross_gilt_je_preis_nicht_je_bogen(aufbau):
    """Nur der Streifen mit der großen Änderung liegt im Monats-Release; die Streifen
    der anderen Tarife desselben Paares bleiben im Tages-Release."""
    gestern = {**satz("M", 5.0, "alt"), "pruefung": "gueltig"}
    wurzel = aufbau.lege([satz("M", 20.0, beleg(1)), satz("L", 25.0, beleg(2))])
    (wurzel / aufbau.modul.TCO_DATEI).write_text(
        json.dumps({"buendel": [gestern]}), encoding="utf-8"
    )
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    manifest = baue_manifest(gh.stand, HEUTE)
    gross = {b["kennung"]: b["gross"] for b in manifest["belege"]}
    assert gross == {kurz(1): True, kurz(2): False}


SEITE = """<!doctype html><meta charset=utf-8>
<style>body{margin:0;height:6000px;background:#fff}
header{position:%s;top:0;left:0;right:0;height:90px;background:#00296b;z-index:9}
#preis{position:absolute;top:3000px;left:20px;width:300px;height:80px;background:#fc0}
</style><header></header><div id=preis>19,99 €</div>"""


def _punkte(bild):
    roh = bild.tobytes()
    return [tuple(roh[i : i + 3]) for i in range(0, len(roh), 3)]


@pytest.mark.browser
@pytest.mark.parametrize("kopf", ["fixed", "sticky"])
def test_der_preis_liegt_im_screenshot_nicht_unter_dem_festen_seitenkopf(
    chromium, kopf
):
    """Wie bei 1&1: ein fester Seitenkopf liegt über dem Preis, weil die Seite ihn bis
    an den oberen Rand rollt. Der Beleg-Screenshot rollt nur (nichts wird versteckt)
    unter den Kopf; das Bild zeigt den Preisbereich ohne dunkles Band."""
    import io

    from PIL import Image

    from telco_radar.collect.geraete.klickbildleser import Bildleser

    seite = chromium.new_page(viewport={"width": 800, "height": 600})
    try:
        seite.set_content(SEITE % kopf)
        seite.evaluate("window.scrollTo(0, 2990)")
        leser = Bildleser.__new__(Bildleser)
        leser.seite = seite
        leser.frist_ms = 5000
        leser._text = lambda bereich: "19,99 €"
        bild, befunde = Bildleser._screenshot(leser, seite.locator("#preis"))
        assert befunde == () and bild is not None
        pixel = Image.open(io.BytesIO(bild)).convert("RGB")
        dunkel = sum(
            1 for p in _punkte(pixel.crop((0, 0, pixel.width, 10))) if p[2] > 80 > p[0]
        )
        assert dunkel == 0, f"{dunkel} Pixel des Seitenkopfs im Beleg"
        assert pixel.getpixel((pixel.width // 2, pixel.height // 2)) == (255, 204, 0)
    finally:
        seite.close()
