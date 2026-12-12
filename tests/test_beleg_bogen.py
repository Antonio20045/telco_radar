"""Bildbögen: ein Upload je (Gerät, Anbieter, Tag) statt einer je Preis (22.11.2026).

Im ersten echten Lauf des Jobs ``belege`` scheiterten 313 von 1659 Preisbildern an
``HTTP 403: API rate limit exceeded for installation``: der ``GITHUB_TOKEN`` hat rund
1000 Aufrufe je Stunde und Repo, ein Anhang ist ein Aufruf. Jetzt liegen alle
Preisbilder eines Paares untereinander in einem Bogen (``beleg_bogen``); sein Dateiname
nennt Größe und Kennungen der Streifen, das Manifest trägt je Position den Ausschnitt,
die Seite zeigt jeder Zeile genau ihren Streifen. Das Ratenlimit wird gelesen (Reserve)
und nie gehämmert; ein wiederholter Lauf lädt nur nach, was fehlt; Bilder im alten
Format (ganzes Einzelbild, Bestand vom 22.11.) bleiben lesbar. Feste Daten, ohne Netz
und ohne Uhr (CLAUDE.md Regel 7).
"""

from __future__ import annotations

import functools
import http.server
import io
import json
import threading
from datetime import timedelta
from pathlib import Path

import pytest
import test_beleg_position as pos
import test_geraete_buendel_kopf_zeitraum as kopf_zeitraum
from beleg_attrappe import AttrappeReleases
from bs4 import BeautifulSoup
from PIL import Image
from test_belege_je_zeile_ablage import (
    GERAET,
    HEUTE,
    baue_aufbau,
    beleg,
    hochgeladen,
    kennung,
    kurz,
    satz,
)

from telco_radar.beleg_ablage import Bild, GhFehler, veroeffentliche
from telco_radar.beleg_manifest import (
    MANIFEST_NAME,
    BelegManifestFehler,
    baue_manifest,
    lies_manifest,
    schreibe,
)
from telco_radar.beleg_regeln import (
    dateiname,
    ist_sichtbar,
    zerlege_bogenname,
)
from telco_radar.report.html import render_site

TAG_RELEASE = f"belege-{HEUTE.isoformat()}"

BELEG_XFAIL = pytest.mark.xfail(
    strict=True,
    reason=(
        "Belegbilder: Die Preis-Tabelle trägt keine beleg_id und der "
        "Tageslauf erzeugt keine Screenshots; der Zeilenbeleg-Index "
        "hängt noch am alten geraete_tco.json der Klick-Methode, "
        "Adapter-Karten haben beleg_id=None. Wieder aktivieren, wenn "
        "die Tabelle beleg_id und Bilder liefert."
    ),
)
ROT, GRUEN, BLAU = (220, 30, 30), (30, 200, 30), (30, 30, 220)
FARBEN = {1: ROT, 2: GRUEN, 3: BLAU}
PAAR = f"{GERAET}-256__telekom__{HEUTE.isoformat()}"


@pytest.fixture
def aufbau(tmp_path, monkeypatch):
    return baue_aufbau(tmp_path, monkeypatch)


def bogen_name(paar: str, breite: int, hoehe: int, *kennungen: str) -> str:
    """Der Name eines Bogens, wörtlich nach dem Schema im Kopf von ``beleg_regeln``."""
    return f"{paar}__bogen__{breite:04x}{hoehe:03x}{''.join(kennungen)}.webp"


def webp(farbe: tuple[int, int, int], groesse=(60, 20)) -> bytes:
    ziel = io.BytesIO()
    Image.new("RGB", groesse, farbe).save(ziel, "WEBP", lossless=True)
    return ziel.getvalue()


def abstand(a: tuple[int, ...], b: tuple[int, ...]) -> int:
    """Summe der Abweichungen zweier Farben."""
    return sum(abs(x - y) for x, y in zip(a, b, strict=True))


def naehe(bild: Image.Image, farbe: tuple[int, int, int], abstand: int = 60) -> int:
    """Wie viele Pixel liegen (Summe der Abweichungen) nahe an ``farbe``."""
    roh = bild.convert("RGB").tobytes()
    return sum(
        1
        for i in range(0, len(roh), 3)
        if sum(abs(a - b) for a, b in zip(roh[i : i + 3], farbe, strict=True)) < abstand
    )


class Mitschnitt(AttrappeReleases):
    """Attrappe, die die hochgeladenen Bytes je Dateiname behält."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.inhalte: dict[str, bytes] = {}

    def hochladen(self, tag, dateien):
        self.inhalte.update({d.name: d.read_bytes() for d in dateien})
        super().hochladen(tag, dateien)


def lege_drei(aufbau) -> None:
    """Drei Tarife eines Paares mit je einer einfarbigen Kachel (rot, grün, blau)."""
    wurzel = aufbau.lege(
        [
            satz("M", 20.0, beleg(1)),
            satz("L", 25.0, beleg(2)),
            satz("XL", 31.0, beleg(3)),
        ]
    )
    ordner = wurzel.parent / "artefakt" / "telekom"
    for n, farbe in FARBEN.items():
        (ordner / f"{beleg(n)}.webp").write_bytes(webp(farbe))


def bogen_und_ausschnitte(gh: Mitschnitt) -> tuple[Image.Image, dict[str, dict]]:
    """Der eine hochgeladene Bogen und der Ausschnitt je Kennung laut Manifest."""
    (name,) = [n for n in hochgeladen(gh)]
    manifest = baue_manifest(gh.stand, HEUTE)
    return Image.open(io.BytesIO(gh.inhalte[name])), {
        b["kennung"]: b["ausschnitt"] for b in manifest["belege"]
    }


def ausschneiden(bogen: Image.Image, a: dict) -> Image.Image:
    return bogen.crop((a["x"], a["y"], a["x"] + a["b"], a["y"] + a["h"]))


def test_der_bogen_enthaelt_jeden_preis_als_eigenen_ausschnitt(aufbau):
    """Vorher drei Uploads (``…__preis__<kennung>.webp``), jetzt einer; im Ausschnitt
    jeder Position steht die Kachel genau ihrer Messung."""
    lege_drei(aufbau)
    gh = Mitschnitt()
    assert aufbau.lauf(gh) == 0
    assert len(hochgeladen(gh)) == 1, "ein Bogen je Paar, kein Upload je Preis"
    bogen, ausschnitte = bogen_und_ausschnitte(gh)
    assert set(ausschnitte) == {kurz(1), kurz(2), kurz(3)}
    for n, farbe in FARBEN.items():
        a = ausschnitte[kurz(n)]
        schnitt = ausschneiden(bogen, a)
        assert schnitt.size == (a["b"], a["h"])
        unten = schnitt.getpixel((a["b"] // 2, a["h"] - 12))
        assert sum(abs(x - y) for x, y in zip(unten, farbe, strict=True)) < 60, (
            n,
            unten,
        )


def test_ein_ausschnitt_zeigt_nie_die_kachel_einer_anderen_messung(aufbau):
    """Gegenprobe zum Test davor: im Ausschnitt von 1 (rot) gibt es kein Grün und kein
    Blau, und so für jede Position."""
    lege_drei(aufbau)
    gh = Mitschnitt()
    assert aufbau.lauf(gh) == 0
    bogen, ausschnitte = bogen_und_ausschnitte(gh)
    for n, farbe in FARBEN.items():
        schnitt = ausschneiden(bogen, ausschnitte[kurz(n)])
        assert naehe(schnitt, farbe) > 200, n
        for m, fremd in FARBEN.items():
            if m != n:
                assert naehe(schnitt, fremd) == 0, (n, m)


def test_jeder_streifen_traegt_seine_beschriftung_im_bild(aufbau):
    """Der Bogen ist allein lesbar: über jeder Kachel steht Tarif und Raten als Teil
    des Bildes (dunkle Schrift auf dem Band); die Beschriftungen unterscheiden sich."""
    lege_drei(aufbau)
    gh = Mitschnitt()
    assert aufbau.lauf(gh) == 0
    bogen, ausschnitte = bogen_und_ausschnitte(gh)
    kopfzeilen = []
    for n in FARBEN:
        a = ausschnitte[kurz(n)]
        kopf = ausschneiden(bogen, {**a, "h": 24}).convert("L")
        assert sum(1 for p in kopf.tobytes() if p < 100) > 15, f"keine Schrift bei {n}"
        kopfzeilen.append(kopf.tobytes())
    assert len(set(kopfzeilen)) == 3, "gleiche Beschriftung für verschiedene Tarife"
    from telco_radar.beleg_bogen import beschriftung

    assert beschriftung("MagentaMobil M", 24) == "MagentaMobil M · 24 Raten"
    assert beschriftung("", None) == "Tarif unbekannt", "eine Lücke, nie 0 Raten"


def test_ein_grosses_paar_teilt_sich_unter_der_namensgrenze(tmp_path):
    from telco_radar.beleg_bogen import Kachel, baue_boegen
    from telco_radar.beleg_regeln import (
        BOGEN_MAX_HOEHE,
        MAX_NAME_LAENGE,
        zerlege_bogenname,
    )

    kacheln = []
    for n in range(1, 41):
        datei = tmp_path / f"k{n}.webp"
        datei.write_bytes(webp((n * 5 % 256, 120, 60), (300 + n, 90)))
        kacheln.append(Kachel(beleg(n * 7919), datei, f"Tarif {n} · 24 Raten"))
    boegen, protokoll = baue_boegen(
        "apple-iphone-17-256", "telekom", HEUTE, kacheln, tmp_path / "aus"
    )
    assert protokoll == [] and len(boegen) > 1
    kennungen = []
    for bogen in boegen:
        assert len(bogen.datei.name) <= MAX_NAME_LAENGE
        gelesen = zerlege_bogenname(bogen.datei.name)
        assert gelesen is not None
        with Image.open(bogen.datei) as bild:
            assert bild.size == (gelesen.breite, gelesen.hoehe * len(gelesen.kennungen))
            assert bild.height <= BOGEN_MAX_HOEHE
        kennungen += gelesen.kennungen
    assert sorted(kennungen) == sorted(beleg(n * 7919)[:12] for n in range(1, 41))


def test_unlesbares_bild_und_doppelte_kennung_stehen_im_protokoll(tmp_path):
    from telco_radar.beleg_bogen import Kachel, baue_boegen

    gut = tmp_path / "gut.webp"
    gut.write_bytes(webp(ROT))
    kaputt = tmp_path / "kaputt.webp"
    kaputt.write_bytes(b"RIFFxxxxWEBP")
    kacheln = [
        Kachel(beleg(1), gut, "A"),
        Kachel(beleg(2), kaputt, "B"),
        Kachel(beleg(1)[:12] + "f" * 52, gut, "C"),
        Kachel("kein-hex", gut, "D"),
    ]
    boegen, protokoll = baue_boegen("g-1", "o2", HEUTE, kacheln, tmp_path / "aus")
    assert [b.beleg_ids for b in boegen] == [(beleg(1),)]
    assert len(protokoll) == 3, protokoll


def test_der_name_eines_bogens_traegt_die_aufteilung(tmp_path):
    from telco_radar.beleg_regeln import bogen_dateiname, zerlege_bogenname

    name = bogen_dateiname("g-1", "o2", HEUTE, 556, 230, [kurz(1), kurz(2), kurz(3)])
    assert name == bogen_name(
        "g-1__o2__" + HEUTE.isoformat(), 556, 230, *map(kurz, (1, 2, 3))
    )
    gelesen = zerlege_bogenname(name)
    assert gelesen is not None
    assert gelesen.ausschnitt(2) == {
        "x": 0,
        "y": 460,
        "b": 556,
        "h": 230,
        "bw": 556,
        "bh": 690,
    }
    for kaputt in (
        "g-1__o2__2026-11-22__bogen__022c0e6.webp",
        "g-1__o2__2026-11-22__bogen__022c0e6abc.webp",
    ):
        assert zerlege_bogenname(kaputt) is None
    with pytest.raises(ValueError):
        bogen_dateiname("g-1", "o2", HEUTE, 556, 230, [kurz(1), kurz(1)])
    with pytest.raises(ValueError):
        bogen_dateiname("g-1", "o2", HEUTE, 556, 230, ["kein-hex-wert"])


class LimitReleases(AttrappeReleases):
    """Der Token hat noch ``rest`` Aufrufe; ein Upload kostet einen je Datei."""

    def __init__(self, rest: int) -> None:
        super().__init__()
        self.rest = rest
        self.aufrufe = 0

    def verbleibend(self) -> int | None:
        return self.rest

    def hochladen(self, tag, dateien):
        self.aufrufe += 1
        self.rest -= len(dateien) + 1
        super().hochladen(tag, dateien)


def viele(ordner: Path, n: int) -> list[Bild]:
    return [
        Bild(
            ordner
            / f"{GERAET}-256__telekom__{HEUTE.isoformat()}__preis__{i:016x}.webp",
            False,
        )
        for i in range(n)
    ]


def test_unter_der_reserve_laedt_der_job_nichts_mehr_hoch(tmp_path):
    """Vorher las niemand das Limit: alle 200 Bilder gingen hoch, und das Repo stand
    bei 195 Aufrufen, die anderen Workflows (geraete, Gegenprobe) liefen ins 403."""
    gh = LimitReleases(rest=400)
    bilanz = veroeffentliche(viele(tmp_path, 200), HEUTE, gh, schlaf=lambda s: None)
    assert gh.rest >= 200, f"Reserve verletzt: nur noch {gh.rest} Aufrufe übrig"
    assert 0 < bilanz.hochgeladen < 200
    assert bilanz.hochgeladen + bilanz.ratenlimit == 200
    assert bilanz.fehlgeschlagen == 0 and bilanz.ausgelassen == 0
    assert any("Ratenlimit" in z for z in bilanz.hinweise())
    assert "nicht veröffentlicht (Ratenlimit)" in bilanz.zeilen()[0]
    assert gh.aufrufe == bilanz.hochgeladen // 40, "kein Hämmern nach dem Stopp"


def test_ein_erschoepftes_limit_wird_nicht_gehaemmert(tmp_path):
    """Vorher: fünf Versuche mit Pausen je Paket gegen ``HTTP 403: API rate limit
    exceeded``, danach 313 Bilder als „fehlgeschlagen“. Jetzt: ein Versuch, der Rest
    heißt nicht veröffentlicht (Ratenlimit)."""

    class Erschoepft(AttrappeReleases):
        aufrufe = 0

        def hochladen(self, tag, dateien):
            Erschoepft.aufrufe += 1
            raise GhFehler(
                "gh release upload x: Exit 1: HTTP 403: API rate limit exceeded "
                "for installation ID 1."
            )

    gh = Erschoepft()
    pausen: list[float] = []
    bilanz = veroeffentliche(viele(tmp_path, 100), HEUTE, gh, schlaf=pausen.append)
    assert Erschoepft.aufrufe == 1 and pausen == []
    assert bilanz.ratenlimit == 100 and bilanz.fehlgeschlagen == 0
    assert bilanz.hochgeladen == 0


def test_ein_zweiter_lauf_laedt_nur_nach_was_fehlt(aufbau):
    """Der Lauf, dem das Limit zwischendurch ausging, wird wiederholt (``gh run rerun``,
    das Artefakt lebt zwei Tage): was schon im Release liegt, geht nicht noch einmal
    hoch, es fehlen nur die Ansichts-Bögen."""
    aufbau.lege(
        [satz("M", 20.0, beleg(1)), satz("L", 25.0, beleg(2))],
        folgen=[(beleg(1), "tarif"), (beleg(1), "laufzeit")],
    )
    erster = Mitschnitt()
    assert aufbau.lauf(erster) == 0
    folgen = {n for n in hochgeladen(erster) if "__bogen-" in n}
    assert len(folgen) == 1, "beide Ansichten in einem Ansichts-Bogen"
    schon_da = {n for n in hochgeladen(erster) if n not in folgen}
    assert schon_da, "der Preisteil liegt im Release"
    zweiter = AttrappeReleases(anhaenge={TAG_RELEASE: sorted(schon_da)})
    assert aufbau.lauf(zweiter) == 0
    assert set(hochgeladen(zweiter)) == folgen


def test_ein_bogen_mit_grosser_aenderung_liegt_auch_im_monatsrelease(aufbau):
    """Die Kennzeichnung gehört dem billigsten Preis: sein Streifen liegt in einem
    eigenen Bogen, der zusätzlich ins Monats-Release geht (90 Tage); die anderen Tarife
    des Paares bleiben im Tages-Release."""
    gestern = {**satz("M", 5.0, "alt"), "pruefung": "gueltig"}
    wurzel = aufbau.lege([satz("M", 20.0, beleg(1)), satz("L", 25.0, beleg(2))])
    (wurzel / aufbau.modul.TCO_DATEI).write_text(
        json.dumps({"buendel": [gestern]}), encoding="utf-8"
    )
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    gross = f"belege-gross-{HEUTE:%Y-%m}"
    assert sorted(gh.stand) == sorted([gross, TAG_RELEASE])
    assert [zerlege_bogenname(n).kennungen for n in gh.stand[gross]] == [(kurz(1),)]
    assert sorted(zerlege_bogenname(n).kennungen for n in gh.stand[TAG_RELEASE]) == [
        (kurz(1),),
        (kurz(2),),
    ]


def test_das_manifest_liest_den_ausschnitt_aus_dem_namen_des_bogens():
    name = bogen_name(PAAR, 556, 230, *map(kurz, (1, 2, 3)))
    manifest = baue_manifest({TAG_RELEASE: [name]}, HEUTE)
    assert manifest["fremd"] == 0, "ein Bogen ist keine fremde Datei"
    je = {b["kennung"]: b for b in manifest["belege"]}
    assert set(je) == {kurz(1), kurz(2), kurz(3)}
    for i, n in enumerate((1, 2, 3)):
        assert je[kurz(n)]["ausschnitt"] == {
            "x": 0,
            "y": i * 230,
            "b": 556,
            "h": 230,
            "bw": 556,
            "bh": 690,
        }
        assert je[kurz(n)]["url"].endswith(f"/{TAG_RELEASE}/{name}")


def test_die_folge_einer_position_endet_im_streifen_ihres_bogens():
    folge = f"{PAAR}__tarif__{kennung(2)}.webp"
    name = bogen_name(PAAR, 556, 230, kurz(1), kurz(2))
    manifest = baue_manifest({TAG_RELEASE: [name, folge]}, HEUTE)
    je = {b["kennung"]: b for b in manifest["belege"]}
    assert set(je) == {kurz(1), kennung(2)}, "volle Kennung, wo es Folgebilder gibt"
    schritte = je[kennung(2)]["bildfolge"]
    assert [s["schritt"] for s in schritte] == ["tarif", "preis"]
    assert schritte[-1]["ausschnitt"] == je[kennung(2)]["ausschnitt"]
    assert "bildfolge" not in je[kurz(1)]


def test_altes_und_neues_format_stehen_im_selben_manifest(tmp_path):
    """Die 757 Einzelbilder vom 22.11. liegen weiter in den Releases: ganz, ohne
    Ausschnitt; der Bogen eines anderen Paares daneben mit Ausschnitt."""
    alt = f"{GERAET}-512__telekom__{HEUTE.isoformat()}__preis__{kennung(9)}.webp"
    name = bogen_name(PAAR, 556, 230, kurz(1), kurz(2))
    manifest = baue_manifest({TAG_RELEASE: [alt, name]}, HEUTE)
    pfad = tmp_path / MANIFEST_NAME
    schreibe(pfad, manifest)
    gelesen = {b.kennung: b for b in lies_manifest(pfad).belege}
    assert gelesen[kennung(9)].ausschnitt is None
    assert gelesen[kurz(1)].ausschnitt == {
        "x": 0,
        "y": 0,
        "b": 556,
        "h": 230,
        "bw": 556,
        "bh": 460,
    }
    assert gelesen[kurz(2)].ausschnitt["y"] == 230


def test_ein_unbrauchbarer_ausschnitt_im_manifest_ist_ein_fehler_nicht_ein_bild(
    tmp_path,
):
    manifest = baue_manifest(
        {TAG_RELEASE: [bogen_name(PAAR, 556, 230, kurz(1))]}, HEUTE
    )
    manifest["belege"][0]["ausschnitt"]["y"] = 400
    pfad = tmp_path / MANIFEST_NAME
    schreibe(pfad, manifest)
    with pytest.raises(BelegManifestFehler):
        lies_manifest(pfad)


def test_ein_bogen_steht_sieben_tage_im_manifest_danach_im_archiv_nie_geloescht():
    """Anzeigefenster, kein Löschen: Alter 7 steht in der Liste, Alter 8 nicht mehr
    (``ist_sichtbar``); ``abgelaufen`` gibt es nicht mehr."""
    name = bogen_name(PAAR, 556, 230, kurz(1))
    assert ist_sichtbar(TAG_RELEASE, name, HEUTE + timedelta(days=7))
    assert not ist_sichtbar(TAG_RELEASE, name, HEUTE + timedelta(days=8))
    assert ist_sichtbar("belege-gross-2026-11", name, HEUTE + timedelta(days=8))
    import telco_radar.beleg_regeln as regeln

    assert not hasattr(regeln, "abgelaufen")
    assert not hasattr(regeln, "AUFBEWAHRUNG_TAGE")


MODELL = pos.MODELL
TAG = pos.TAG
TARIFE = (
    ("MagentaMobil S", "tk:s"),
    ("MagentaMobil M", "tk:m"),
    ("MagentaMobil L", "tk:l"),
)
LAUFZEITEN = (12, 24)
REIHE = [(t, lz) for t in TARIFE for lz in LAUFZEITEN]
ID_TK = {n: f"{n:02x}" * 32 for n in range(1, len(REIHE) + 1)}
KOPF = 31
BAND = (238, 241, 245)
PALETTE = [
    (220, 30, 30),
    (30, 200, 30),
    (30, 30, 220),
    (220, 200, 30),
    (200, 30, 200),
    (30, 200, 200),
    (120, 60, 20),
    (250, 130, 0),
    (20, 90, 60),
]
BREITE, HOEHE = 556, 230
SEITE_BOGEN = f"{MODELL}__telekom__{pos.HEUTE}__bogen__"


def seiten_bogen() -> str:
    return (
        f"{SEITE_BOGEN}{BREITE:04x}{HOEHE:03x}"
        f"{''.join(i[:12] for i in ID_TK.values())}.webp"
    )


def streifen_nr(tarif: str, raten: str) -> int:
    """Der Streifen im Bogen zur Zeile (Tarif, Raten): die Reihenfolge der Sätze."""
    for i, ((name, _), lz) in enumerate(REIHE):
        if name == tarif and f"{lz} Raten" == raten:
            return i
    raise AssertionError((tarif, raten))


@pytest.fixture(scope="module")
def site(tmp_path_factory) -> Path:
    """Telekom: sechs Zeilen (drei Tarife zu 12 und 24 Raten) mit Streifen im selben
    Bogen; o2: eine Zeile mit einem Bild im alten Format (ganz, ohne Kennung)."""
    site = kopf_zeitraum._baue(tmp_path_factory.mktemp("bogen_seite"))
    wurzel = site.parent
    state = wurzel / "data" / "state"
    telekom = [
        pos._satz(
            "Telekom",
            tarif,
            tid,
            lz,
            {12: 30.0, 24: 14.0}[lz] + n // 2,
            ID_TK[n + 1],
        )
        for n, ((tarif, tid), lz) in enumerate(REIHE)
    ]
    o2 = pos._satz("o2", "O2 Mobile Klein", "o2:klein", 24, 18.0, pos.ID_O2)
    alt = json.loads((state / "geraete_tco.json").read_text(encoding="utf-8"))
    vodafone = [b for b in alt["buendel"] if b["anbieter"] == "Vodafone"]
    (state / "geraete_tco.json").write_text(
        json.dumps({"updated": pos.HEUTE, "buendel": [*telekom, o2, *vodafone]}),
        encoding="utf-8",
    )
    anhaenge = {f"belege-{pos.HEUTE}": [seiten_bogen(), dateiname(MODELL, "o2", TAG)]}
    schreibe(state / MANIFEST_NAME, baue_manifest(anhaenge, TAG))
    render_site(site, wurzel / "data" / "reports")
    return site


@pytest.fixture(scope="module")
def seite(site) -> BeautifulSoup:
    return BeautifulSoup(
        (site / "geraete.html").read_text(encoding="utf-8"), "html.parser"
    )


def zeilen_von(paar) -> dict[tuple[str, str], object]:
    """Die Zeilen eines Paares nach (Tarif, Raten) aus ihrer Zuordnungszeile."""
    erg = {}
    for z in paar.select(".gr-beleg-zeile"):
        teile = pos._text(z.select_one(".gr-beleg-zu")).split(" · ")
        erg[(teile[1], teile[2])] = z
    return erg


@BELEG_XFAIL
def test_jede_zeile_zeigt_nur_ihren_ausschnitt_desselben_bogens(seite):
    zeilen = zeilen_von(pos._paare(seite)["Telekom"])
    assert len(zeilen) == len(REIHE), sorted(zeilen)
    for (tarif, raten), z in zeilen.items():
        nr = streifen_nr(tarif, raten)
        link = z.select_one("a.gr-ausschnitt-link")
        assert link.select_one(".gr-ausschnitt img") is not None, (tarif, raten)
        assert dict(p.split(":") for p in link["style"].rstrip(";").split(";")) == {
            "--b": str(BREITE),
            "--h": str(HOEHE),
            "--x": "0",
            "--y": str(nr * HOEHE),
            "--bw": str(BREITE),
            "--bh": str(len(REIHE) * HOEHE),
        }, (tarif, raten)
        assert link["href"] == z.select_one("img[data-src]")["data-src"]
        assert link["href"].endswith(f"/belege-{pos.HEUTE}/{seiten_bogen()}")


# Geloescht 12.12.2026: test_ein_bild_im_alten_format_bleibt_ein_ganzes_bild
# pruefte die Altformat-Kompatibilitaet des toten geraete_tco.json-Stores
# (Einzelbild ohne Kennung/Ausschnitt als ganzes Bild an der Zeile). Der
# Store wird nicht mehr geschrieben, die Preis-Tabelle traegt keine
# beleg_id - eine Zeile kann kein Altformat-Bild mehr bekommen.


def sheet_png() -> bytes:
    """Der Bogen der Seite als PNG: je Streifen ein Band oben, darunter seine Farbe."""
    bild = Image.new("RGB", (BREITE, len(REIHE) * HOEHE), BAND)
    for nr, farbe in enumerate(PALETTE):
        bild.paste(farbe, (0, nr * HOEHE + KOPF, BREITE, nr * HOEHE + HOEHE - 6))
    ziel = io.BytesIO()
    bild.save(ziel, "PNG")
    return ziel.getvalue()


@pytest.mark.browser
@BELEG_XFAIL
def test_im_browser_steht_in_jeder_zeile_genau_ihr_streifen(site, chromium):
    """Echtes Chromium bei 1440 und 390 px (390: der Bogen wird verkleinert): der
    Rahmen jeder der sechs Zeilen hat das Seitenverhältnis des Streifens, oben sein
    Band, darunter nur seine Farbe bis knapp zum unteren Rand, nie die des Nachbarn
    (auch beim letzten Streifen: ein Rand im Rahmen verschöbe ihn um Pixel); kein
    Querscrollen, Konsole leer."""
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(site)
    )
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    png = sheet_png()
    try:
        for breite in (1440, 390):
            ctx = chromium.new_context(viewport={"width": breite, "height": 900})
            meldungen: list[str] = []
            try:
                ctx.route(
                    "https://github.com/**",
                    lambda r: r.fulfill(body=png, content_type="image/png"),
                )
                s = ctx.new_page()
                s.on("console", lambda m, k=meldungen: k.append(m.text))
                s.on("pageerror", lambda e, k=meldungen: k.append(str(e)))
                s.goto(f"http://127.0.0.1:{httpd.server_address[1]}/geraete.html")
                s.evaluate(
                    """() => {
                      document.querySelectorAll('.gr-beleg-paare [hidden]')
                        .forEach(e => e.removeAttribute('hidden'));
                      document.querySelectorAll(
                        '.gr-beleg-paar[data-anbieter="Telekom"] details')
                        .forEach(d => { d.open = true; });
                    }"""
                )
                s.wait_for_function(
                    "[...document.querySelectorAll('.gr-ausschnitt img')]"
                    ".every(i => i.complete && i.naturalWidth > 0)"
                )
                zeilen = s.locator(
                    ".gr-beleg-paar[data-anbieter='Telekom'] .gr-beleg-zeile"
                )
                assert zeilen.count() == len(REIHE)
                for i in range(len(REIHE)):
                    z = zeilen.nth(i)
                    teile = z.locator(".gr-beleg-zu").inner_text().split(" · ")
                    nr = streifen_nr(teile[1], teile[2])
                    kasten = z.locator(".gr-ausschnitt")
                    kiste = kasten.bounding_box()
                    assert abs(kiste["width"] / kiste["height"] - BREITE / HOEHE) < 0.02
                    bild = Image.open(io.BytesIO(kasten.screenshot())).convert("RGB")
                    mass = bild.height / HOEHE
                    oben = bild.getpixel((bild.width // 2, round(4 * mass)))
                    assert abstand(oben, BAND) < 20, (breite, nr, "Band", oben)
                    for y in (KOPF + 8, HOEHE - 14):
                        mitte = bild.getpixel((bild.width // 2, round(y * mass)))
                        assert abstand(mitte, PALETTE[nr]) < 60, (breite, nr, y, mitte)
                    for fremd, farbe in enumerate(PALETTE):
                        if fremd != nr:
                            assert naehe(bild, farbe) == 0, (breite, nr, fremd)
                assert s.evaluate("document.documentElement.scrollWidth") <= breite
                assert meldungen == [], (breite, meldungen)
            finally:
                ctx.close()
    finally:
        httpd.shutdown()


def test_die_gegenprobe_nennt_das_ratenlimit_als_grund_der_luecke(tmp_path):
    """Die Gegenprobe lädt über dieselbe Ablage; bleibt sie wegen der Reserve stehen,
    steht an der Zeile der Grund statt eines leeren Felds."""
    from telco_radar import gegenprobe as gp
    from telco_radar import gegenprobe_ablage as ga

    bid = "buendel--o2--apple-iphone-17-256gb-schwarz--o2-mobile-l--24m"
    zeile = gp.Ergebnis(
        datum=HEUTE.isoformat(),
        buendel_id=bid,
        anbieter=gp.anbieter_aus_id(bid),
        status=gp.BESTAETIGT,
        anlass=gp.ANLASS_FENSTER,
    )
    gh = LimitReleases(rest=100)
    bilanz = ga.veroeffentliche(
        [zeile], {bid: webp(ROT)}, HEUTE.isoformat(), tmp_path, gh
    )
    assert zeile.bild is None and "Ratenlimit" in (zeile.bild_fehlt or "")
    assert bilanz.ratenlimit == 1 and gh.aufrufe == 0
