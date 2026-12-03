"""Gegenprobe-Bilder als Bögen und Lesen der Releases ohne die ganze Liste (22.11.2026).

Lauf 45049311641: die Gegenprobe lud jedes Bild einzeln hoch (o2 368 + 401 + 374, Saturn
354, congstar 210), der ``GITHUB_TOKEN`` hat rund 1000 Aufrufe je Stunde und Repo;
„saturn-mediamarkt-teil2von2: 352 fehlgeschlagen“ (``Release.tag_name already exists``
beim gleichzeitigen Anlegen). Lauf 45058617334: „Releases nicht lesbar: gh api
--paginate: Exit 1: stream error … CANCEL“, die Liste aller Anhänge (rund 15.000, 28 MB)
war zu groß. Jetzt ein Bogen je (Gerät, Anbieter, Tag) mit der Technik der Klick-Belege,
und gelesen werden nur die Releases, die der Lauf braucht. Feste Daten, kein Netz, keine
Uhr (CLAUDE.md Regel 7).
"""

from __future__ import annotations

import io
import subprocess
from datetime import date
from pathlib import Path

import pytest
from beleg_attrappe import AttrappeReleases
from jinja2 import Environment, FileSystemLoader
from PIL import Image
from test_beleg_skripte import HEUTE, manifest_lauf

from telco_radar import gegenprobe as gp
from telco_radar import gegenprobe_ablage as ga
from telco_radar import gegenprobe_boegen as gb
from telco_radar.beleg_ablage import Bild, GhFehler, veroeffentliche
from telco_radar.beleg_gh import LESEVERSUCHE, GhBasis
from telco_radar.beleg_manifest import MANIFEST_DATEI, lies_manifest
from telco_radar.beleg_regeln import (
    MAX_ANHAENGE_JE_RELEASE,
    dateiname,
    zerlege_bogenname,
)
from telco_radar.report import geraete_belegbild as bb

TAG = "2026-11-22"
JOB = f"gegenprobe-{TAG}-o2"
TARIFE = ["O2 Mobile S", "O2 Mobile M", "O2 Mobile L", "O2 Mobile XL"]
FARBEN = [(220, 30, 30), (30, 200, 30), (30, 30, 220), (200, 200, 30)]
VORLAGEN = Path(bb.__file__).parent / "templates"


def bid(geraet: str, nr: int, farbe: str = "schwarz", anbieter: str = "o2") -> str:
    return f"buendel--{anbieter}--{geraet}-{farbe}--tarif-{nr}--24m"


def zeile(buendel: str, nr: int = 0) -> gp.Ergebnis:
    return gp.Ergebnis(
        datum=TAG,
        buendel_id=buendel,
        anbieter=gp.anbieter_aus_id(buendel),
        status=gp.BESTAETIGT,
        anlass=gp.ANLASS_FENSTER,
        tarif_name=TARIFE[nr % len(TARIFE)],
        laufzeit_monate=24,
        bild_zeigt=["Gerät", "Speicher", "Tarif", "Raten", "Preis"],
        bild_ohne=[],
    )


def webp(farbe: tuple[int, int, int], groesse=(80, 40)) -> bytes:
    ziel = io.BytesIO()
    Image.new("RGB", groesse, farbe).save(ziel, "WEBP", lossless=True)
    return ziel.getvalue()


class Inhalt(AttrappeReleases):
    """Die Attrappe, die auch den Inhalt jeder hochgeladenen Datei merkt."""

    def __init__(self, *a, **k) -> None:
        super().__init__(*a, **k)
        self.inhalte: dict[str, bytes] = {}

    def hochladen(self, tag, dateien):
        super().hochladen(tag, dateien)
        for d in dateien:
            self.inhalte[d.name] = Path(d).read_bytes()


def laufe(zeilen, farben, tmp_path, gh=None, **kwargs):
    gh = gh or Inhalt()
    bilder = {z.buendel_id: webp(farben[i]) for i, z in enumerate(zeilen)}
    bilanz = ga.veroeffentliche(zeilen, bilder, TAG, tmp_path, gh, **kwargs)
    return gh, bilanz


def hochgeladene(gh) -> list[str]:
    return [n for _, namen in gh.hochgeladen for n in namen]


def unten(bogen: Image.Image, a: dict) -> tuple[int, ...]:
    """Ein Pixel im Bild des Streifens (unter der Beschriftung)."""
    return bogen.convert("RGB").getpixel((a["x"] + a["b"] // 2, a["y"] + a["h"] - 12))


def nah(a, b) -> bool:
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) < 60


def vier(geraet="apple-iphone-17-256gb") -> list[gp.Ergebnis]:
    return [zeile(bid(geraet, n), n) for n in range(4)]


def test_vier_tarife_eines_geraets_sind_ein_upload_nicht_vier(tmp_path):
    """Vorher (``dateiname`` aus dem Inhalt) vier Anhänge, jetzt einer."""
    zeilen = vier()
    gh, bilanz = laufe(zeilen, FARBEN, tmp_path)
    assert len(hochgeladene(gh)) == 1
    assert bilanz.fehler == [] and bilanz.hochgeladen == 1
    assert len({z.bild for z in zeilen}) == 1 and zeilen[0].bild.startswith(
        ga.url(JOB, "")
    )
    name = zerlege_bogenname(hochgeladene(gh)[0])
    assert name is not None and len(name.kennungen) == 4
    assert (name.geraet_id, name.anbieter_id) == ("apple-iphone-17-256gb", "o2")


def test_ein_bogen_je_geraet_und_anbieter(tmp_path):
    zeilen = [
        *vier("apple-iphone-17-256gb"),
        *vier("apple-iphone-17-512gb"),
        zeile(bid("apple-iphone-17-256gb", 9, anbieter="telekom")),
    ]
    gh, _ = laufe(zeilen, [FARBEN[i % 4] for i in range(len(zeilen))], tmp_path)
    assert len(hochgeladene(gh)) == 3
    paare = {
        (n.geraet_id, n.anbieter_id)
        for n in map(zerlege_bogenname, hochgeladene(gh))
        if n
    }
    assert paare == {
        ("apple-iphone-17-256gb", "o2"),
        ("apple-iphone-17-512gb", "o2"),
        ("apple-iphone-17-256gb", "telekom"),
    }


def test_farben_eines_angebots_sind_je_ein_streifen(tmp_path):
    zeilen = [zeile(bid("apple-iphone-17-256gb", 1, f)) for f in ("blau", "weiss")]
    gh, _ = laufe(zeilen, FARBEN, tmp_path)
    assert len(hochgeladene(gh)) == 1
    assert zeilen[0].bild == zeilen[1].bild


def test_jede_zeile_findet_ihren_streifen_im_bogen(tmp_path):
    zeilen = vier()
    gh, _ = laufe(zeilen, FARBEN, tmp_path)
    bogen = Image.open(io.BytesIO(gh.inhalte[hochgeladene(gh)[0]]))
    for z, farbe in zip(zeilen, FARBEN, strict=True):
        a, grund = gb.ausschnitt_der_zeile(z.buendel_id, z.datum, z.bild)
        assert grund is None and a is not None
        assert nah(unten(bogen, a), farbe), z.buendel_id
        for fremd in FARBEN:
            if fremd != farbe:
                assert not nah(unten(bogen, a), fremd)


def test_beschriftung_je_streifen_kommt_aus_tarif_und_raten(tmp_path, monkeypatch):
    """Dieselbe Technik wie die Klick-Belege: ``beleg_bogen.baue_boegen``."""
    from telco_radar import beleg_bogen

    assert gb.baue_boegen is beleg_bogen.baue_boegen
    gesehen: list[str] = []

    def spion(*args, **kwargs):
        gesehen.extend(k.text for k in args[3])
        return beleg_bogen.baue_boegen(*args, **kwargs)

    monkeypatch.setattr(gb, "baue_boegen", spion)
    laufe(vier(), FARBEN, tmp_path)
    assert sorted(gesehen) == sorted(f"{t} · 24 Raten" for t in TARIFE)


def test_ein_bogen_einer_anderen_zeile_ist_kein_bild_dieser_zeile(tmp_path):
    """Fail-closed: fehlt die Kennung der Zeile im Namen, zeigt die Seite kein Bild
    (nie den Streifen einer fremden Zeile) und nennt den Grund."""
    zeilen = vier()
    laufe(zeilen, FARBEN, tmp_path)
    fremd = zeile(bid("apple-iphone-17-256gb", 77))
    fremd.bild = zeilen[0].bild
    assert gb.ausschnitt_der_zeile(fremd.buendel_id, fremd.datum, fremd.bild) == (
        None,
        gb.GRUND_FREMD,
    )
    konfig, grund = bb.konfig(fremd)
    assert konfig is None and grund == gb.GRUND_FREMD


def test_die_seite_zeigt_den_streifen_per_ausschnitt_nicht_den_ganzen_bogen(tmp_path):
    zeilen = vier()
    laufe(zeilen, FARBEN, tmp_path)
    umgebung = Environment(loader=FileSystemLoader(VORLAGEN), autoescape=True)
    vorlage = umgebung.from_string(
        '{% from "_geraete_preisbeleg.html.j2" import bildzeile %}'
        "{{ bildzeile(b, 'x') }}"
    )
    ys = []
    for z in zeilen:
        konfig, _ = bb.konfig(z)
        html = vorlage.render(b={"konfig": konfig, "konfig_fehlt": "", "zusatz": None})
        assert "gr-ausschnitt" in html and f'src="{z.bild}"' in html
        assert 'class="gr-pb-bild"' not in html
        ys.append(konfig["ausschnitt"]["y"])
        assert f"--y:{konfig['ausschnitt']['y']}" in html
    assert len(set(ys)) == 4, "jede Zeile ihr eigener Streifen"


def test_ein_bild_im_alten_format_zeigt_die_seite_weiter_ganz():
    alt = zeile(bid("apple-iphone-17-256gb", 1))
    alt.bild = ga.url(JOB, "0123456789abcdef.webp")
    konfig, grund = bb.konfig(alt)
    assert grund == "" and konfig["ausschnitt"] is None


def test_zwei_teile_desselben_geraets_erzeugen_nie_denselben_bogennamen(tmp_path):
    """o2-teil1von3 und -teil2von3 prüfen verschiedene Bündel desselben Geräts am
    selben Tag, mit sogar gleichem Bildinhalt; beide laden ins Release des Jobs."""
    teil1 = [zeile(bid("apple-iphone-17-256gb", n), n) for n in (0, 2)]
    teil2 = [zeile(bid("apple-iphone-17-256gb", n), n) for n in (1, 3)]
    gh = Inhalt()
    laufe(teil1, [FARBEN[0]] * 2, tmp_path / "eins", gh)
    laufe(teil2, [FARBEN[0]] * 2, tmp_path / "zwei", gh)
    namen = hochgeladene(gh)
    assert len(namen) == 2 and len(set(namen)) == 2
    assert {t for t, _ in gh.hochgeladen} == {JOB}
    assert gh.stand[JOB] == sorted(namen) or set(gh.stand[JOB]) == set(namen)
    for z in [*teil1, *teil2]:
        assert z.bild is not None and z.bild_fehlt is None
        assert gb.ausschnitt_der_zeile(z.buendel_id, z.datum, z.bild)[0] is not None


def test_legt_ein_anderer_teil_das_release_gleichzeitig_an_geht_es_weiter(tmp_path):
    """22.11.: ``Release.tag_name already exists`` kostete 352 Bilder."""

    class Wettlauf(Inhalt):
        def release_anlegen(self, tag, titel):
            self.stand.setdefault(tag, [])
            raise GhFehler("gh release create: Exit 1: Release.tag_name already exists")

    zeilen = vier()
    gh, bilanz = laufe(zeilen, FARBEN, tmp_path, Wettlauf())
    assert bilanz.fehlgeschlagen == 0 and bilanz.fehler == []
    assert len(hochgeladene(gh)) == 1 and zeilen[0].bild is not None


def test_ein_anderer_fehler_beim_anlegen_bleibt_ein_fehler(tmp_path):
    zeilen = vier()
    gh = AttrappeReleases(scheitern_bei=("anlegen",))
    _, bilanz = laufe(zeilen, FARBEN, tmp_path, gh, schlaf=lambda s: None)
    assert bilanz.fehlgeschlagen == 1 and zeilen[0].bild is None
    assert zeilen[0].bild_fehlt.startswith(ga.GRUND_FEHLER)


def test_unlesbares_bild_fehlt_mit_grund_die_anderen_kommen_an(tmp_path):
    zeilen = vier()
    bilder = {z.buendel_id: webp(f) for z, f in zip(zeilen, FARBEN, strict=True)}
    bilder[zeilen[1].buendel_id] = b"RIFFkaputt"
    gh = Inhalt()
    ga.veroeffentliche(zeilen, bilder, TAG, tmp_path, gh)
    assert zeilen[1].bild is None and "unlesbar" in zeilen[1].bild_fehlt
    assert all(z.bild for i, z in enumerate(zeilen) if i != 1)


class Nur(AttrappeReleases):
    """Wer die ganze Liste liest, fällt durch."""

    def anhaenge(self):
        raise AssertionError("ganze Liste aller Releases mit allen Anhängen gelesen")


def test_gegenprobe_liest_nur_das_release_ihres_jobs_und_tages(tmp_path):
    gh = Nur({JOB: ["x.webp"], "gegenprobe-2026-11-21-o2": ["y.webp"]})
    laufe(vier(), FARBEN, tmp_path, gh)
    assert gh.gelesen == [JOB]


def test_klick_ablage_liest_nur_das_tagesrelease_der_bilder(tmp_path):
    datei = tmp_path / dateiname("g", "o2", HEUTE)
    datei.write_bytes(b"RIFF")
    gh = Nur({"belege-2026-11-01": ["alt.webp"], f"belege-{HEUTE.isoformat()}": []})
    veroeffentliche([Bild(datei, True)], HEUTE, gh)
    assert gh.gelesen == [f"belege-{HEUTE.isoformat()}", "belege-gross-2026-11"]


def test_voller_teil_zieht_den_naechsten_nach_sonst_nicht(tmp_path):
    voll = [f"{i:016x}.webp" for i in range(MAX_ANHAENGE_JE_RELEASE)]
    gh = Nur({JOB: voll, f"{JOB}-t2": ["a.webp"], f"{JOB}-t3": ["nie.webp"]})
    laufe(vier(), FARBEN, tmp_path, gh)
    assert gh.gelesen == [JOB, f"{JOB}-t2"]


def lauf_fuer(antworten: list, schlaf=None):
    """Ein ``GhBasis`` mit einem Runner, der der Reihe nach antwortet."""
    aufrufe: list[list[str]] = []
    pausen: list[float] = []

    def runner(argv):
        aufrufe.append(list(argv))
        antwort = antworten[min(len(aufrufe), len(antworten)) - 1]
        if isinstance(antwort, BaseException):
            raise antwort
        code, aus, fehler = antwort
        return subprocess.CompletedProcess(argv, code, stdout=aus, stderr=fehler)

    return GhBasis(runner, "o/r", schlaf or pausen.append), aufrufe, pausen


def test_ein_release_wird_per_tag_gelesen_nie_die_liste():
    gh, aufrufe, _ = lauf_fuer([(0, '["b.webp", "a.webp"]', "")])
    assert gh.anhaenge_von(["belege-2026-11-10"]) == {
        "belege-2026-11-10": ["a.webp", "b.webp"]
    }
    (argv,) = aufrufe
    assert argv[:3] == ["gh", "api", "repos/o/r/releases/tags/belege-2026-11-10"]
    assert "--paginate" not in argv and not any("per_page" in a for a in argv)


def test_ein_release_das_es_nicht_gibt_fehlt_im_ergebnis():
    gh, _, _ = lauf_fuer([(1, "", "gh: Not Found (HTTP 404)")])
    assert gh.anhaenge_von(["belege-2026-11-10"]) == {}


def test_dauerfehler_nennt_die_zahl_der_versuche():
    gh, aufrufe, _ = lauf_fuer([(1, "", "stream error: CANCEL")])
    with pytest.raises(GhFehler, match=f"nach {LESEVERSUCHE} Versuchen"):
        gh.anhaenge_von(["belege-2026-11-10"])
    assert len(aufrufe) == LESEVERSUCHE


@pytest.mark.parametrize(
    "antwort",
    [
        (1, "", "HTTP 403: API rate limit exceeded for installation"),
        (1, "", "HTTP 401: Bad credentials"),
        subprocess.TimeoutExpired(["gh"], 0),
    ],
)
def test_ratenlimit_autorisierung_und_frist_werden_nie_wiederholt(antwort):
    gh, aufrufe, pausen = lauf_fuer([antwort])
    with pytest.raises(GhFehler):
        gh.anhaenge_von(["belege-2026-11-10"])
    assert len(aufrufe) == 1 and pausen == []


ABGELAUFEN = ["belege-2026-10-30", "belege-2026-11-01"]


def klick_bestand() -> dict[str, list[str]]:
    stand = {f"belege-{HEUTE.isoformat()}": [dateiname("g", "o2", HEUTE)]}
    for tag in ABGELAUFEN:
        stand[tag] = [dateiname("g", "o2", date.fromisoformat(tag[7:]))]
    return stand


def test_manifest_liest_alte_releases_nur_bis_zur_archivdatei_und_loescht_nichts(
    tmp_path,
):
    gh = Nur(klick_bestand())
    assert manifest_lauf(tmp_path, gh) == 0
    assert "belege-2026-11-01" in gh.gelesen, "alter Tag ohne Archivdatei: lesen"
    assert "belege-2026-10-30" not in gh.gelesen, "vor dem Archiv: nie gelesen"
    assert gh.releases_geloescht == []
    manifest = lies_manifest(tmp_path / MANIFEST_DATEI)
    assert manifest.ausfall is None and [b.datum for b in manifest.belege] == [HEUTE]


def test_manifest_nennt_das_ratenlimit_statt_zu_lesen_und_loescht_nichts(tmp_path):
    class Knapp(Nur):
        def verbleibend(self):
            return 100

    gh = Knapp(klick_bestand())
    assert manifest_lauf(tmp_path, gh) == 0
    assert gh.gelesen == [] and gh.releases_geloescht == []
    ausfall = lies_manifest(tmp_path / MANIFEST_DATEI).ausfall
    assert ausfall is not None and "Ratenlimit" in ausfall


def test_manifest_nennt_eine_nicht_lesbare_liste_als_ausfall(tmp_path):
    assert manifest_lauf(tmp_path, Nur(lesefehler=True)) == 0
    ausfall = lies_manifest(tmp_path / MANIFEST_DATEI).ausfall
    assert ausfall is not None and "Releases nicht lesbar" in ausfall
