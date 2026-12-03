"""Archiv der Belege (23.11.2026): nichts wird gelöscht, das Lesen wächst nicht mit.

Antonio: jeder Beleg bleibt dauerhaft abrufbar. Der alte Stand löschte Tages-Releases
nach 7 Tagen und las jedes Release bei jedem Lauf. Feste Daten, nie das heutige Datum.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from beleg_attrappe import AttrappeReleases
from test_beleg_skripte import HEUTE, lade_skript, manifest_lauf

from telco_radar import beleg_archiv as archiv
from telco_radar.beleg_manifest import MANIFEST_DATEI, lies
from telco_radar.beleg_regeln import KENNUNG_BOGEN, dateiname, gross_tag, tages_tag


def manifest_lauf_am(tmp_path, gh, tag: date) -> int:
    modul = lade_skript("belege_manifest")
    return modul.main(["--root", str(tmp_path), "--heute", tag.isoformat()], gh=gh)


def _stand(tage: int) -> dict[str, list[str]]:
    """Ein Tages-Release je Tag, von HEUTE rückwärts, je ein Einzelbild."""
    stand = {}
    for alter in range(tage):
        tag = HEUTE - timedelta(days=alter)
        stand[tages_tag(tag)] = [dateiname("g", "o2", tag)]
    return stand


def test_nichts_wird_geloescht_auch_nicht_nach_hundert_tagen(tmp_path):
    gh = AttrappeReleases(_stand(100))
    assert manifest_lauf(tmp_path, gh) == 0
    assert gh.releases_geloescht == [] and gh.assets_geloescht == []
    assert len(gh.stand) == 100


def test_jeder_alte_tag_bekommt_einmal_seine_archivdatei(tmp_path):
    gh = AttrappeReleases(_stand(20))
    manifest_lauf(tmp_path, gh)
    ordner = tmp_path / archiv.ARCHIV_ORDNER
    tage = sorted(p.stem for p in ordner.glob("*.json"))
    letzter = HEUTE - timedelta(days=archiv.FRISCH_TAGE + 1)
    assert tage == [
        (archiv.FRUEHESTER_TAG + timedelta(days=n)).isoformat()
        for n in range((letzter - archiv.FRUEHESTER_TAG).days + 1)
    ]
    assert HEUTE.isoformat() not in tage


def test_die_archivdatei_wird_nie_ueberschrieben(tmp_path):
    tag = HEUTE - timedelta(days=5)
    datei = dateiname("g", "o2", tag)
    manifest_lauf(tmp_path, AttrappeReleases({tages_tag(tag): [datei]}))
    pfad = tmp_path / archiv.ARCHIV_ORDNER / f"{tag.isoformat()}.json"
    erster = pfad.read_text(encoding="utf-8")
    anders = dateiname("g", "telekom", tag)
    manifest_lauf(tmp_path, AttrappeReleases({tages_tag(tag): [anders]}))
    assert pfad.read_text(encoding="utf-8") == erster
    assert json.loads(erster)["belege"][0]["anbieter_id"] == "o2"


def test_lesen_waechst_nicht_mit_dem_archiv(tmp_path):
    """Gegenprobe zum alten Stand: dort wurde jedes nicht abgelaufene Release gelesen,
    je älter das Archiv, desto mehr Aufrufe. Jetzt liest ein Lauf nur die frischen Tage
    und Monats-Releases, ein Jahr später nicht mehr als heute."""
    manifest_lauf(tmp_path, AttrappeReleases(_stand(12)))
    gh_kurz = AttrappeReleases(_stand(12))
    manifest_lauf(tmp_path, gh_kurz)
    gh_lang = AttrappeReleases(_stand(400))
    manifest_lauf(tmp_path, gh_lang)
    assert len(gh_kurz.gelesen) <= archiv.LESEN_SCHAETZUNG
    assert len(gh_lang.gelesen) <= archiv.LESEN_SCHAETZUNG


def test_ohne_liste_aller_releases_auch_nach_einem_jahr(tmp_path):
    """Ohne Löschen wüchse die Liste (Tages-Releases und Gegenprobe, rund 8 je Tag) über
    das Limit von ``gh release list``; der Lauf liest sie nicht mehr, nur berechnete
    Namen."""

    class OhneListe(AttrappeReleases):
        def release_tags(self):
            raise AssertionError("die Liste aller Releases wird nicht gelesen")

    jahr = HEUTE + timedelta(days=365)
    gh = OhneListe({tages_tag(jahr): [dateiname("g", "o2", jahr)]})
    assert manifest_lauf_am(tmp_path, gh, jahr) == 0
    assert gh.gelesen and all(t.startswith("belege-") for t in gh.gelesen)
    manifest = json.loads((tmp_path / MANIFEST_DATEI).read_text("utf-8"))
    assert "ausfall" not in manifest and manifest["belege"]


def test_ein_tag_mit_teil_zwei_wird_ganz_gelesen_und_archiviert(tmp_path):
    """Ab dem 900. Anhang beginnt ``belege-<tag>-2``: die Tagesdatei entsteht erst, wenn
    alle Teile des Tages gelesen sind, und enthält auch das Bild aus Teil 2."""
    tag = HEUTE - timedelta(days=5)
    zweites = dateiname("g", "telekom", tag)
    fremde = [f"fremd{n}.webp" for n in range(900)]
    gh = AttrappeReleases({tages_tag(tag): fremde, tages_tag(tag, 2): [zweites]})
    manifest_lauf(tmp_path, gh)
    eintraege = archiv.lies_tag(tmp_path / archiv.ARCHIV_ORDNER, tag.isoformat())
    assert [e["anbieter_id"] for e in eintraege] == ["telekom"]


def test_ein_tag_nur_aus_dem_monats_release_verschluckt_das_tages_release_nicht(
    tmp_path,
):
    """Rückstand von mehr als ``NACHHOL_JE_LAUF`` Tagen: die Tagesdatei entsteht nur für
    Tage, deren Tages-Release dieser Lauf gelesen hat; das Bild im Tages-Release
    (nicht im Monats-Release) ist nach dem Nachholen im Archiv."""
    heute = date(2026, 12, 20)
    stand: dict[str, list[str]] = {}
    for n in range(1, 20):
        tag = date(2026, 12, n)
        stand[tages_tag(tag)] = [dateiname("modell-a", "vodafone", tag)]
    erster = date(2026, 12, 1)
    stand[tages_tag(erster)].append(dateiname("modell-b", "vodafone", erster))
    stand[gross_tag(erster)] = [stand[tages_tag(erster)][0]]
    for tag in (heute, heute + timedelta(days=1), heute + timedelta(days=2)):
        gh = AttrappeReleases(stand)
        assert manifest_lauf_am(tmp_path, gh, tag) == 0
    eintraege = archiv.lies_tag(tmp_path / archiv.ARCHIV_ORDNER, "2026-12-01")
    assert "modell-b" in {e["geraet_id"] for e in eintraege}


def test_das_anzeigefenster_des_manifests_kommt_aus_dem_archiv(tmp_path):
    """Tag 5 ist archiviert und wird nicht mehr gelesen, steht aber im Manifest
    (Fenster 7 Tage); Tag 9 steht nur im Archiv."""
    ok = AttrappeReleases(_stand(10))
    manifest_lauf(tmp_path, ok)
    manifest_lauf(tmp_path, AttrappeReleases(_stand(10)))
    gh = AttrappeReleases(_stand(10))
    manifest_lauf(tmp_path, gh)
    assert tages_tag(HEUTE - timedelta(days=5)) not in gh.gelesen
    tage = {b.datum for b in lies(tmp_path / MANIFEST_DATEI)}
    assert HEUTE - timedelta(days=5) in tage
    assert HEUTE - timedelta(days=9) not in tage
    assert (
        tmp_path / archiv.ARCHIV_ORDNER / f"{HEUTE - timedelta(days=9)}.json"
    ).is_file()


def test_lade_bedarf_liefert_nur_die_gesuchten_belege(tmp_path):
    ordner = tmp_path / "geraete_lauf" / "belege"
    eintraege = [
        {
            "datum": "2026-11-01",
            "geraet_id": "g",
            "anbieter_id": "o2",
            "kennung": "a" * 16,
            "url": "u1",
            "gross": False,
        },
        {
            "datum": "2026-11-01",
            "geraet_id": "g",
            "anbieter_id": "o2",
            "kennung": "b" * 16,
            "url": "u2",
            "gross": False,
        },
    ]
    assert archiv.schreibe_tag(ordner, "2026-11-01", eintraege)
    gesucht = ("2026-11-01", "g", "o2", "a" * KENNUNG_BOGEN)
    gefunden, fehler = archiv.lade_bedarf(ordner, [], {gesucht})
    assert fehler == [] and list(gefunden) == [gesucht]
    assert gefunden[gesucht]["url"] == "u1"
    assert not archiv.schreibe_tag(ordner, "2026-11-01", eintraege[:1])


def test_eine_kaputte_tagesdatei_ist_ein_benannter_fehler_nie_ein_leerer_tag(tmp_path):
    ordner = tmp_path / "geraete_lauf" / "belege"
    ordner.mkdir(parents=True)
    (ordner / "2026-11-01.json").write_text("{kaputt", encoding="utf-8")
    with pytest.raises(archiv.ArchivFehler):
        archiv.lies_tag(ordner, "2026-11-01")
    gefunden, fehler = archiv.lade_bedarf(
        ordner, [], {("2026-11-01", "g", "o2", "a" * KENNUNG_BOGEN)}
    )
    assert gefunden == {} and "2026-11-01.json" in fehler[0]


def test_ein_tag_ohne_bilder_schreibt_keine_datei(tmp_path):
    assert not archiv.schreibe_tag(tmp_path / "a", "2026-11-01", [])
    assert not (tmp_path / "a").exists()


def test_regeln_nennen_keine_loeschfrist_mehr():
    import telco_radar.beleg_regeln as regeln

    assert not hasattr(regeln, "AUFBEWAHRUNG_TAGE")
    assert not hasattr(regeln, "AUFBEWAHRUNG_GROSS_TAGE")
    assert regeln.ausserhalb_fenster(date(2026, 11, 1), date(2026, 11, 9), False)
    assert not regeln.ausserhalb_fenster(date(2026, 11, 2), date(2026, 11, 9), False)


def test_der_archivordner_stoert_die_leser_von_geraete_lauf_nicht(tmp_path):
    from telco_radar import geraete_lauf

    state = tmp_path / "state"
    (state / geraete_lauf.ORDNER).mkdir(parents=True)
    (state / geraete_lauf.ORDNER / "2026-11-20.json").write_text("{}", encoding="utf-8")
    assert archiv.ARCHIV_NAME.startswith(geraete_lauf.ORDNER + "/")
    archiv.schreibe_tag(
        state / archiv.ARCHIV_NAME,
        "2026-12-01",
        [{"datum": "2026-12-01", "geraet_id": "g", "anbieter_id": "o2"}],
    )
    assert (state / archiv.ARCHIV_NAME / "2026-12-01.json").is_file()
    assert geraete_lauf.juengster_tag(state) == "2026-11-20"


def test_ein_unlesbares_manifest_verwirft_den_gegenprobe_abschnitt_nicht_still(
    tmp_path,
):
    """Der Abschnitt der früheren Löschfrist wird übernommen; ist das alte Manifest
    unlesbar, steht das als Ausfall im neuen (nicht stumm weg)."""
    pfad = tmp_path / MANIFEST_DATEI
    pfad.parent.mkdir(parents=True)
    pfad.write_text("{kaputt", encoding="utf-8")
    gh = AttrappeReleases({tages_tag(HEUTE): [dateiname("g", "o2", HEUTE)]})
    assert manifest_lauf(tmp_path, gh) == 0
    manifest = json.loads(pfad.read_text("utf-8"))
    assert "Abschnitt gegenprobe nicht übernommen" in manifest["ausfall"]
