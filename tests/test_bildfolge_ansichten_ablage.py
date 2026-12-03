"""Ansichten je Position: gemeinsame Streifen im Ansichts-Bogen (23.11.2026).

Befund am 23.11.2026: Vodafone 0 von 576 und 1&1 0 von 980 Preiszeilen hatten einen
vollständigen Beleg (Gerät, Speicher, Tarif, Raten, Preis). Jetzt nimmt der Klick-Lauf
Produktseite und Tarifauswahl auf. Gleiche Bilder (die Produktseite einer Startseite
gilt für alle Tarife) liegen nur einmal als Streifen im Bogen ``…__bogen-ansicht__…``
des Paares; welche Position welchen Streifen nutzt, steht im Klick-Ergebnis
(``bildfolge[i].ansicht``). Ein Upload je Bogen statt je Bild (Ratenlimit des Tokens).
Das Manifest ordnet jeder Position ihre Streifen zu, die Quote zählt sie als
vollständig. Feste Daten, ohne Netz und ohne Uhr.
"""

from __future__ import annotations

import hashlib
import json

import pytest
from beleg_attrappe import AttrappeReleases
from test_belege_je_zeile_ablage import (
    GERAET,
    HEUTE,
    ansicht_von,
    baue_aufbau,
    beleg,
    hochgeladen,
    satz,
    webp,
)

from telco_radar.beleg_ansichten import ANSICHT
from telco_radar.beleg_archiv import lies_releases
from telco_radar.beleg_bildfolge import fremd_zur_kennung
from telco_radar.beleg_bildfolge import normalisiere as normalisiere_bildfolge
from telco_radar.beleg_folgen import Folgeninfo
from telco_radar.beleg_manifest import baue_manifest
from telco_radar.beleg_regeln import (
    KENNUNG_ANSICHT,
    bogen_dateiname,
    datum_der_datei,
    zerlege_bogenname,
)
from telco_radar.beleg_zuordnung import ergaenze
from telco_radar.report.geraete_zeilenbelege import SCHRITT_ZEIGT, klick_zeigt

PAAR = f"{GERAET}-256__vodafone__{HEUTE.isoformat()}"
TAG = f"belege-{HEUTE.isoformat()}"
SCHRITTE = ("geraet_speicher", "tarif", "laufzeit")
LIMIT = 1000


def kurz(n: int) -> str:
    return beleg(n)[:12]


def ident(text: str) -> str:
    """Die Kennung einer Ansicht (zwölf Hex-Zeichen)."""
    return hashlib.sha256(text.encode()).hexdigest()[:12]


GERAET_A, LAUFZEIT_L = ident("geraet"), ident("laufzeit")
TARIF_1, TARIF_2 = ident("tarif1"), ident("tarif2")


def bogen(schritt: str | None, *kennungen: str, breite=556, hoehe=230, paar=PAAR):
    """Name eines Bogens wörtlich nach dem Schema im Kopf von ``beleg_regeln``."""
    kopf = "bogen" if schritt is None else f"bogen-{schritt}"
    if schritt == ANSICHT:
        kennungen = tuple(k[:KENNUNG_ANSICHT] for k in kennungen)
    return f"{paar}__{kopf}__{breite:04x}{hoehe:03x}{''.join(kennungen)}.webp"


def folgen(*positionen: tuple[int, dict[str, str]]) -> dict[str, Folgeninfo]:
    """Das Klick-Ergebnis: Position (16 Zeichen) -> Kennungen ihrer Bilder."""
    return {beleg(n)[:16]: Folgeninfo(ansichten=a) for n, a in positionen}


ZWEI = folgen(
    (1, {"geraet_speicher": GERAET_A, "tarif": TARIF_1, "laufzeit": LAUFZEIT_L}),
    (2, {"geraet_speicher": GERAET_A, "tarif": TARIF_2, "laufzeit": LAUFZEIT_L}),
)
ZWEI_STREIFEN = (GERAET_A, TARIF_1, TARIF_2, LAUFZEIT_L)


@pytest.fixture
def aufbau(tmp_path, monkeypatch):
    return baue_aufbau(tmp_path, monkeypatch)


def test_der_name_eines_bogens_traegt_seinen_schritt():
    ids = [ident("eins"), ident("zwei")]
    preis = bogen_dateiname(f"{GERAET}-256", "vodafone", HEUTE, 556, 230, ids)
    kurze = [i[:KENNUNG_ANSICHT] for i in ids]
    ansicht = bogen_dateiname(
        f"{GERAET}-256", "vodafone", HEUTE, 556, 230, kurze, ANSICHT
    )
    assert preis == bogen(None, *ids), "der Preisbogen behält seinen Namen"
    assert ansicht == bogen("ansicht", *ids), "Ansichten tragen kürzere Kennungen"
    assert len(ansicht) < len(preis)
    assert zerlege_bogenname(preis).schritt == "preis"
    gelesen = zerlege_bogenname(ansicht)
    assert (gelesen.schritt, gelesen.kennungen) == (ANSICHT, tuple(kurze))
    assert datum_der_datei(ansicht) == HEUTE, "das Datum gilt auch für Ansichten"
    with pytest.raises(ValueError, match="schritt"):
        bogen_dateiname(f"{GERAET}-256", "vodafone", HEUTE, 556, 230, ids, "Tarif!")
    with pytest.raises(ValueError, match="Kennung"):
        bogen_dateiname(f"{GERAET}-256", "vodafone", HEUTE, 556, 230, ids, ANSICHT)


def _position(manifest: dict, nummer: int) -> dict:
    (eintrag,) = [b for b in manifest["belege"] if b["kennung"] == kurz(nummer)]
    return eintrag


def _zeigt(eintrag: dict) -> list[str]:
    folge = normalisiere_bildfolge(eintrag["bildfolge"], eintrag["bildfolge_fehlt"])
    return klick_zeigt(folge)


def _manifest(namen, info=ZWEI):
    return baue_manifest({TAG: namen}, HEUTE, info)


def test_jede_position_hat_alle_vier_ansichten_und_zaehlt_als_vollstaendig():
    """Vorher: nur der Preisstreifen, ``vollstaendig`` nie wahr (0 von 576). Die
    Produktseite und die Ratenwahl sind EIN Streifen für beide Positionen."""
    namen = [bogen(None, kurz(1), kurz(2)), bogen(ANSICHT, *ZWEI_STREIFEN)]
    manifest = _manifest(namen)
    assert manifest["fremd"] == 0
    eins, zwei = _position(manifest, 1), _position(manifest, 2)
    for eintrag in (eins, zwei):
        assert [s["schritt"] for s in eintrag["bildfolge"]] == [*SCHRITTE, "preis"]
        assert eintrag["bildfolge_fehlt"] == []
        assert _zeigt(eintrag) == list(SCHRITT_ZEIGT.values())
    y = {
        n: {s["schritt"]: s["ausschnitt"]["y"] for s in e["bildfolge"]}
        for n, e in ((1, eins), (2, zwei))
    }
    assert y[1]["geraet_speicher"] == y[2]["geraet_speicher"] == 0
    assert y[1]["laufzeit"] == y[2]["laufzeit"] == 3 * 230
    assert y[1]["tarif"] == 230 and y[2]["tarif"] == 2 * 230


def test_fehlt_der_streifen_im_release_ist_der_beleg_nicht_vollstaendig():
    """Gegenprobe: ohne den Streifen der Ratenwahl bleibt die Lücke benannt."""
    namen = [bogen(None, kurz(1)), bogen(ANSICHT, GERAET_A, TARIF_1)]
    eintrag = _position(_manifest(namen), 1)
    assert [s["schritt"] for s in eintrag["bildfolge"]] == [
        "geraet_speicher",
        "tarif",
        "preis",
    ]
    assert eintrag["bildfolge_fehlt"] == ["laufzeit: Bild nicht veröffentlicht"]
    assert len(_zeigt(eintrag)) == 3 != len(SCHRITT_ZEIGT)


def test_ohne_klick_ergebnis_gibt_es_keine_ansicht_aber_den_preisstreifen():
    """Die Zuordnung steht nur im Ergebnis: ohne sie wird nichts geraten."""
    namen = [bogen(None, kurz(1)), bogen(ANSICHT, *ZWEI_STREIFEN)]
    eintrag = _position(_manifest(namen, {}), 1)
    assert "bildfolge" not in eintrag and eintrag["ausschnitt"]["y"] == 0


def test_ein_streifen_gilt_nie_fuer_eine_position_eines_anderen_paares():
    """Gegenprobe zur Fremdzuordnung: das Ergebnis nennt die Kennung, aber der Bogen mit
    dem Streifen gehört einem anderen Gerät; die Position bekommt ihn nicht."""
    fremd = f"{GERAET}-512__vodafone__{HEUTE.isoformat()}"
    namen = [
        bogen(None, kurz(1)),
        bogen(ANSICHT, *ZWEI_STREIFEN, paar=fremd),
        bogen(None, kurz(9), paar=fremd),
    ]
    eintrag = _position(_manifest(namen), 1)
    assert "bildfolge" not in eintrag


def test_ein_geteilter_streifen_gilt_nur_an_seiner_stelle_im_ansichtsbogen():
    url = f"https://github.com/Antonio20045/telco_radar/releases/download/{TAG}/"
    namen = [bogen(None, kurz(1), kurz(2)), bogen(ANSICHT, *ZWEI_STREIFEN)]
    eintrag = _position(_manifest(namen), 2)
    folge = normalisiere_bildfolge(eintrag["bildfolge"], eintrag["bildfolge_fehlt"])
    assert (
        fremd_zur_kennung(eintrag["url"], folge, beleg(2), eintrag["ausschnitt"]) == ""
    )
    falsch = [
        {**s, "ansicht": ident("fremd")} if s["schritt"] == "tarif" else s
        for s in folge
    ]
    assert "nennt die Messung" in fremd_zur_kennung(
        eintrag["url"], falsch, beleg(2), eintrag["ausschnitt"]
    )
    verschoben = [
        {**s, "ausschnitt": {**s["ausschnitt"], "y": 0}}
        if s["schritt"] == "tarif"
        else s
        for s in folge
    ]
    assert "gehört nicht" in fremd_zur_kennung(
        eintrag["url"], verschoben, beleg(2), eintrag["ausschnitt"]
    )
    als_preis = [
        {**s, "url": url + namen[0]} if s["schritt"] == "tarif" else s for s in folge
    ]
    assert "gehört zum Schritt preis" in fremd_zur_kennung(
        eintrag["url"], als_preis, beleg(2), eintrag["ausschnitt"]
    )


def _lege(aufbau, tmp_path, nummern, geteilt=True, **kopf):
    """Ein Artefakt mit Preisbildern und Ansichten je Nummer; ``geteilt``: Produktseite
    und Ratenwahl haben für alle Positionen dieselbe Kennung."""
    roh = [satz(f"T{n}", 19.0 + n, beleg(n), "Vodafone") for n in nummern]
    liste = []
    for n in nummern:
        liste += [
            (
                beleg(n),
                "geraet_speicher",
                GERAET_A if geteilt else ansicht_von(beleg(n), "g"),
            ),
            (beleg(n), "tarif", ansicht_von(beleg(n), "tarif")),
            (
                beleg(n),
                "laufzeit",
                LAUFZEIT_L if geteilt else ansicht_von(beleg(n), "l"),
            ),
        ]
    aufbau.lege(roh, folgen=tuple(liste), **kopf)
    return roh


def test_die_ablage_legt_gleiche_ansichten_einmal_in_den_ansichtsbogen(
    aufbau, tmp_path
):
    _lege(aufbau, tmp_path, (1, 2, 3))
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    boegen = [zerlege_bogenname(n) for n in hochgeladen(gh)]
    assert sorted(b.schritt for b in boegen) == ["ansicht", "preis"]
    (ansicht,) = [b for b in boegen if b.schritt == "ansicht"]
    erwartet = {GERAET_A, LAUFZEIT_L} | {
        ansicht_von(beleg(n), "tarif") for n in (1, 2, 3)
    }
    assert set(ansicht.kennungen) == {k[:KENNUNG_ANSICHT] for k in erwartet}
    assert len(ansicht.kennungen) == 5, "fünf Streifen statt neun Bilder"
    assert len(hochgeladen(gh)) == 2, "ein Preisbogen, ein Ansichtsbogen"


def test_ohne_gemeinsame_bilder_hat_jede_position_ihre_eigenen_streifen(
    aufbau, tmp_path
):
    _lege(aufbau, tmp_path, (1, 2), geteilt=False)
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    (ansicht,) = [
        b for b in map(zerlege_bogenname, hochgeladen(gh)) if b.schritt == ANSICHT
    ]
    assert len(ansicht.kennungen) == 6


def test_ein_schritt_ohne_datei_hat_keinen_streifen(aufbau, tmp_path):
    """Nur Position 2 hat die Ratenwahl aufgenommen; für Position 1 gibt es keine
    Datei und damit keinen Streifen (kein Ersatz aus einer anderen Position)."""
    _lege(aufbau, tmp_path, (1, 2))
    (tmp_path / "artefakt" / "telekom" / f"{beleg(1)}_laufzeit.webp").unlink()
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    (ansicht,) = [
        b for b in map(zerlege_bogenname, hochgeladen(gh)) if b.schritt == ANSICHT
    ]
    assert LAUFZEIT_L[:KENNUNG_ANSICHT] in ansicht.kennungen, (
        "Position 2 liefert den gemeinsamen Streifen"
    )


class LimitReleases(AttrappeReleases):
    """Wie GitHub: jeder Upload und jedes Lesen kostet einen Aufruf des Limits."""

    def __init__(self, limit: int = LIMIT) -> None:
        super().__init__()
        self.limit, self.aufrufe = limit, 0

    def verbleibend(self) -> int:
        return self.limit - self.aufrufe

    def anhaenge_von(self, tags):
        self.aufrufe += len(tags)
        return super().anhaenge_von(tags)

    def hochladen(self, tag, dateien):
        self.aufrufe += len(dateien)
        super().hochladen(tag, dateien)


def _paare(aufbau, tmp_path, monkeypatch, paare):
    """``paare``: (Gerät, Positionen, Anbieter, Positionen je Startseite, Kacheln).
    Je Startseite sind Produktseite und Ratenwahl gemeinsam; von den Positionen eines
    Paares gibt es nur ``Kacheln`` verschiedene Kachelbilder (Fix und Flex gleichen
    sich)."""
    monkeypatch.setattr(aufbau.modul, "geraet_aus_sku", lambda sku, katalog: (sku, 256))
    nummer = 0
    for geraet, positionen, anbieter, je_start, kacheln in paare:
        roh, liste = [], []
        for p in range(positionen):
            nummer += 1
            eintrag = satz(f"T{nummer}", 10.0 + nummer, beleg(nummer), anbieter)
            roh.append({**eintrag, "sku_id": geraet, "device_id": geraet})
            start = p // je_start
            liste += [
                (beleg(nummer), "geraet_speicher", ident(f"{geraet}/g{start % 2}")),
                (beleg(nummer), "tarif", ident(f"{geraet}/t{p % kacheln}")),
                (beleg(nummer), "laufzeit", ident(f"{geraet}/l{start}")),
            ]
        aufbau.lege(roh, job=f"{anbieter}-{geraet}", folgen=tuple(liste))
    ordner = tmp_path / "artefakt"
    for datei in ordner.glob("*/*_*.webp"):
        datei.write_bytes(webp(1))


def test_bei_knappem_limit_verliert_kein_paar_seinen_preisbogen(
    aufbau, tmp_path, monkeypatch
):
    """Vorher sortierte der Upload nach Dateinamen: ``bogen-<schritt>`` kam vor
    ``bogen__``, ein Abbruch am Limit kostete 41 von 182 Paaren den Preisbogen."""
    _paare(
        aufbau,
        tmp_path,
        monkeypatch,
        [(f"g{n:02d}", 2, "Vodafone", 2, 2) for n in range(30)],
    )
    gh = LimitReleases(limit=250 + 43 + 5)
    assert aufbau.lauf(gh) != 0, "das Limit reicht nicht für alle Ansichten"
    boegen = [zerlege_bogenname(n) for n in hochgeladen(gh)]
    assert len([b for b in boegen if b.schritt == "preis"]) == 30
    assert 0 < len([b for b in boegen if b.schritt == ANSICHT]) < 30


def test_bei_knappem_limit_gehen_zuerst_die_paare_hoch_die_am_wenigsten_kosten(
    aufbau, tmp_path, monkeypatch
):
    """Ein Paar mit 40 Positionen braucht mehrere Ansichtsbögen, eines mit 2 nur einen.
    Reicht das Limit nicht, gehen die billigen Paare zuerst hoch (vorher entschied der
    Dateiname)."""
    paare = [("a-teuer", 40, "Vodafone", 4, 40)]
    paare += [(f"b{n:02d}", 2, "Vodafone", 2, 2) for n in range(20)]
    _paare(aufbau, tmp_path, monkeypatch, paare)
    gh = LimitReleases(limit=250 + 46)
    assert aufbau.lauf(gh) != 0
    boegen = [zerlege_bogenname(n) for n in hochgeladen(gh)]
    ansichten = [b for b in boegen if b.schritt == ANSICHT]
    assert not [b for b in ansichten if b.geraet_id.startswith("a-teuer")]
    assert len(ansichten) >= 15, "die billigen Paare sind fast vollständig"
    assert len([b for b in boegen if b.schritt == "preis"]) == 24


def test_ein_tag_wie_der_23_11_mit_allen_ansichten_bleibt_unter_dem_stundenlimit(
    aufbau, tmp_path, monkeypatch
):
    """Modell des Prüfers (Lauf 45086206738: 182 Paare, 1918 Preise, 481 Uploads):
    Telekom 78 Paare x 9 Positionen, Vodafone 34 x 8, 1&1 70 x 28 (Fix und Flex);
    die Ansichten stehen bei jedem Anbieter im Ergebnis. Gemeinsam sind je Startseite
    die Produktseite und die Ratenwahl, bei 1&1 auch die Kacheln von Fix und Flex."""
    lang = "samsung-galaxy-s26-ultra"
    paare = [(f"{lang}-tk{n:03d}", 9, "Telekom", 3, 9) for n in range(78)]
    paare += [(f"{lang}-vf{n:03d}", 8, "Vodafone", 4, 8) for n in range(34)]
    paare += [(f"{lang}-eu{n:03d}", 28, "1&1", 7, 14) for n in range(70)]
    _paare(aufbau, tmp_path, monkeypatch, paare)
    gh = LimitReleases()
    code = aufbau.lauf(gh)
    boegen = [zerlege_bogenname(n) for n in hochgeladen(gh)]
    preis = [b for b in boegen if b.schritt == "preis"]
    assert len({(b.geraet_id, b.anbieter_id) for b in preis}) == 182
    assert code == 0, f"{len(boegen)} Uploads: das Limit reicht nicht"
    assert gh.aufrufe <= LIMIT - 250 - 150, f"{gh.aufrufe} Aufrufe, Reserve unter 150"


def test_die_position_einer_grossen_aenderung_hat_ihre_ansichten_im_monatsrelease(
    aufbau, tmp_path
):
    """Die Kennzeichnung „groß“ (Monats-Release) gilt auch den Streifen der Position;
    ein Streifen, den sie mit einer anderen teilt, liegt dann in beiden Releases."""
    gestern = {**satz("M", 5.0, "alt", "Vodafone"), "pruefung": "gueltig"}
    wurzel = aufbau.lege(
        [satz("M", 20.0, beleg(1), "Vodafone"), satz("L", 25.0, beleg(2), "Vodafone")],
        folgen=(
            (beleg(1), "tarif", TARIF_1),
            (beleg(1), "laufzeit", LAUFZEIT_L),
            (beleg(2), "tarif", TARIF_2),
            (beleg(2), "laufzeit", LAUFZEIT_L),
        ),
    )
    (wurzel / aufbau.modul.TCO_DATEI).write_text(
        json.dumps({"buendel": [gestern]}), encoding="utf-8"
    )
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    monat = f"belege-gross-{HEUTE:%Y-%m}"
    im_monat = [n for t, ns in gh.hochgeladen if t == monat for n in ns]
    ansichten = {
        n: zerlege_bogenname(n) for n in set(hochgeladen(gh)) if "bogen-ansicht" in n
    }
    gross = [b for n, b in ansichten.items() if n in im_monat]
    assert [set(b.kennungen) for b in gross] == [
        {k[:KENNUNG_ANSICHT] for k in (TARIF_1, LAUFZEIT_L)}
    ]
    rest = [b for n, b in ansichten.items() if n not in im_monat]
    assert [set(b.kennungen) for b in rest] == [{TARIF_2[:KENNUNG_ANSICHT]}]


def test_das_lesen_nach_namen_findet_auch_den_ansichtsbogen():
    """Seit dem Belegarchiv liest ``beleg_archiv.lies_releases`` die Releases nach
    berechneten Namen, nie die Liste aller; der Ansichtsbogen liegt im Tages-Release
    und kommt mit, das Manifest ordnet seine Streifen der Position zu."""
    namen = [bogen(None, kurz(1), kurz(2)), bogen(ANSICHT, *ZWEI_STREIFEN)]
    gelesen, _, ungelesen = lies_releases(
        AttrappeReleases({TAG: namen}), HEUTE, archiviert=set()
    )
    assert sorted(gelesen[TAG]) == sorted(namen) and ungelesen >= 0
    eintrag = _position(baue_manifest(gelesen, HEUTE, ZWEI), 1)
    assert len(_zeigt(eintrag)) == len(SCHRITT_ZEIGT)


def test_die_ansichten_von_gestern_bleiben_auch_ohne_das_ergebnis_von_gestern():
    """Das Klick-Ergebnis im Repo trägt nur den jüngsten Lauf; die gesicherte
    Zuordnung (``beleg_zuordnung``) hält die Ansichten der Tage davor im Manifest."""
    gesichert = {k: dict(i.ansichten) for k, i in ZWEI.items()}
    namen = [bogen(None, kurz(1), kurz(2)), bogen(ANSICHT, *ZWEI_STREIFEN)]
    ohne = _position(_manifest(namen, {}), 1)
    mit = _position(_manifest(namen, ergaenze({}, gesichert)), 1)
    assert "bildfolge" not in ohne
    assert len(_zeigt(mit)) == len(SCHRITT_ZEIGT)


def test_zwei_ansichten_mit_gleichem_anfang_bekommen_beide_keinen_streifen(
    aufbau, tmp_path
):
    """Der Bogenname trägt nur die ersten Zeichen der Kennung; gleicher Anfang zweier
    verschiedener Bilder eines Paares ließe eine Position das Bild der anderen zeigen:
    darum fehlen beide (Lücke), nie eines von beiden."""
    roh = [satz(f"T{n}", 19.0 + n, beleg(n), "Vodafone") for n in (1, 2, 3)]
    folgen = (
        (beleg(1), "tarif", "aabbcc111111"),
        (beleg(2), "tarif", "aabbcc222222"),
        (beleg(3), "tarif", "ddeeff333333"),
    )
    aufbau.lege(roh, folgen=folgen)
    gh = AttrappeReleases()
    assert aufbau.lauf(gh) == 0
    (ansicht,) = [
        b for b in map(zerlege_bogenname, hochgeladen(gh)) if b.schritt == ANSICHT
    ]
    assert ansicht.kennungen == ("ddeeff",)
