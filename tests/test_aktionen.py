"""Aktionen: gefälschte Anbieterseiten und KI-Antworten hinein, gelesene Seite heraus.

Nur ``_sammle``, ``_seite``, ``_bilanz`` und ``_echte_quellen`` kennen den Code des
Bereichs. Gefälscht ist allein das Netz (``Netz``): Anbieterseiten, Bilder und die KI.
"""

from __future__ import annotations

import io
import json
import shutil
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from bs4 import BeautifulSoup
from PIL import Image

from telco_radar import aktionen, pipeline, zusatzstufen
from telco_radar.config import load_config
from telco_radar.report import anbieter_farben, html, seit

REPO = Path(__file__).parents[1]
TAG = date(2026, 12, 1)
ALPHA = "https://alpha.test/aktionen"
ALPHA_HANDYS = "https://alpha.test/handys"
BETA = "https://beta.test/aktionen"
GAMMA = "https://gamma.test/aktionen"
EIGEN = "https://eigen.test/aktionen"
EPSILON = "https://epsilon.test/aktionen"
QUELLEN = f"""
brands:
  - {{name: Eigen, url: "{EIGEN}", tier: 1, rang: 1, internal_reference: true}}
  - {{name: Gamma, url: "{GAMMA}", tier: 2, rang: 4, reach: 1}}
  - name: Alpha
    url: "{ALPHA}"
    tier: 2
    rang: 2
    pages:
      - {{url: "{ALPHA_HANDYS}", label: Handys}}
      - {{url: "http://www.alpha.test/aktionen/", label: dieselbe Seite noch einmal}}
  - {{name: Beta, url: "{BETA}", tier: 1, rang: 3}}
  - {{name: Delta, url: "https://delta.test/aktionen", kind: skip, rang: 5}}
  - {{name: Epsilon, url: "{EPSILON}", tier: 2, rang: 6}}
"""
TEXT = "Zwei Monate lang ohne Grundgebühr surfen."
KI_BERICHT = f"""## Was diese Woche auffällt
Mehrere Anbieter locken mit Daten ([Alpha]({ALPHA})).

## Quellenbasis
- [Alpha – Bonus]({ALPHA})
"""


@dataclass
class Angebot:
    """Eine Aktion, wie sie auf der Anbieterseite steht und wie die KI sie beurteilt."""

    titel: str
    text: str = TEXT
    link: str = ""
    frist: str | None = None
    hebel: int = 1
    tiefe: int = 1
    mechanik: str = "sonstiges"
    zitat: str | None = None
    bild: str = ""
    ki_antwort: dict = field(default_factory=dict)

    def html(self) -> str:
        bild = f'<img src="{self.bild}">' if self.bild else ""
        knopf = f'<a href="{self.link}">{bild}Zum Angebot</a>' if self.link else bild
        return f"<div><h3>{self.titel}</h3><p>{self.text}</p>{knopf}</div>"


class Netz:
    """Anbieterseiten, Bilder und die KI, wie ein Lauf sie von außen sieht."""

    def __init__(self) -> None:
        self.seiten: dict[str, list[Angebot]] = {}
        self.motive: dict[str, str] = {}
        self.zusatz = "<p>Willkommen</p>"
        self.ki_kaputt: dict[str, httpx.Response] = {}
        self.ki_bericht = KI_BERICHT
        self.abrufe: list[str] = []
        self.ki_fragen: list[str] = []
        self.ki_platz: set[int] = set()

    def antworte(self, anfrage: httpx.Request) -> httpx.Response:
        url = str(anfrage.url)
        if anfrage.url.host == "ki.test":
            return self._ki(json.loads(anfrage.content))
        self.abrufe.append(url)
        if url.endswith(".jpg"):
            return _bild(url)
        if url not in self.seiten:
            return httpx.Response(404)
        inhalt = "".join(a.html() for a in self.seiten[url]) + self.zusatz
        if url in self.motive:
            inhalt += f'<section><img src="{self.motive[url]}"></section>'
        return httpx.Response(200, html=f"<main>{inhalt}</main>")

    def _ki(self, auftrag: dict) -> httpx.Response:
        text = auftrag["messages"][1]["content"]
        angebote = [a for liste in self.seiten.values() for a in liste]
        art = "lesen"
        if text.startswith("[{"):
            art = "berichten" if "anbieter" in json.loads(text)[0] else "beurteilen"
        self.ki_fragen.append(art)
        self.ki_platz.add(auftrag["max_tokens"])
        if art in self.ki_kaputt:
            return self.ki_kaputt[art]
        if art == "berichten":
            return _ki_sagt(self.ki_bericht)
        if art == "lesen":
            return _ki_sagt(
                json.dumps([_gelesen(a, text) for a in angebote if a.titel in text])
            )
        nach_titel = {a.titel: a for a in angebote}
        fragen = json.loads(text)
        return _ki_sagt(
            json.dumps([_urteil(f["id"], nach_titel[f["titel"]]) for f in fragen])
        )


def _ki_sagt(text: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


def _gelesen(a: Angebot, seitentext: str) -> dict:
    """Die KI nennt Titel, Text, Frist und die Nummer des Links neben dem Titel."""
    nummern = [
        int(zeile.split(".")[0])
        for zeile in seitentext.partition("LINK-KANDIDATEN:\n")[2].splitlines()
        if a.titel in zeile
    ]
    nummer = nummern[0] if nummern else None
    antwort = {"headline": a.titel, "description": a.text, "valid_until": a.frist}
    return antwort | {"link_index": nummer} | a.ki_antwort


def _urteil(kennung: str, a: Angebot) -> dict:
    zitat = a.text if a.zitat is None else a.zitat
    werte = {"lever": a.hebel, "depth": a.tiefe, "mechanic": a.mechanik}
    return {"id": kennung, "evidence": zitat, "reason": "Grund.", **werte}


def _bild(url: str) -> httpx.Response:
    """Ein Foto; seine Breite steht im Namen. ``weg-900.jpg`` ist nicht abrufbar,
    ``weiss-900.jpg`` zeigt nichts."""
    name, breite = url.rsplit("/", 1)[1].removesuffix(".jpg").split("-")
    if name == "weg":
        return httpx.Response(404)
    puffer = io.BytesIO()
    motiv = (
        Image.new("L", (1, 1), 255) if name == "weiss" else Image.radial_gradient("L")
    )
    foto = motiv.resize((int(breite), 500)).convert("RGB")
    foto.save(puffer, "JPEG", quality=95)
    return httpx.Response(
        200, content=puffer.getvalue(), headers={"content-type": "image/jpeg"}
    )


@pytest.fixture
def wurzel(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    (tmp_path / "config/promo_sources.yaml").write_text(QUELLEN, "utf-8")
    return tmp_path


@pytest.fixture
def netz(monkeypatch) -> Netz:
    netz = Netz()
    monkeypatch.setattr(
        httpx.HTTPTransport, "handle_request", lambda _, anfrage: netz.antworte(anfrage)
    )
    for fremd in ("ANTHROPIC_API_KEY", "AWS_BEARER_TOKEN_BEDROCK"):
        monkeypatch.delenv(fremd, raising=False)
    monkeypatch.setenv("LLM_API_BASE", "https://ki.test")
    monkeypatch.setenv("LLM_API_KEY", "platzhalter")
    return netz


def _sammle(
    wurzel: Path, tag: date = TAG, ki: bool = True, modell: str = "modell"
) -> dict:
    with zusatzstufen.aktionen_zugang({}, (modell, modell) if ki else None) as zugang:
        return aktionen.sammle(wurzel, zugang, tag)


def _bilanz(ergebnis: dict) -> dict:
    """Die Zahlen, die das Protokoll auf der Transparenzseite nennt."""
    return pipeline.promo_stats(ergebnis)


def _bestand(wurzel: Path) -> dict:
    return json.loads((wurzel / "data/state/promo_db.json").read_text("utf-8"))


def _unlesbarer_bestand(wurzel: Path) -> Path:
    datei = wurzel / "data/state/promo_db.json"
    datei.parent.mkdir(parents=True)
    datei.write_text("{halb geschrieben", "utf-8")
    return datei


def _gespeichert(wurzel: Path) -> dict[str, dict]:
    """Die Aktionen, wie Startseite, Wettbewerb, Suche und Newsletter sie bekommen."""
    return {e["headline"]: e for e in _bestand(wurzel)["entries"]}


def _seite(wurzel: Path) -> BeautifulSoup:
    """Die Aktionsseite, wie sie nach den bisherigen Läufen aussieht."""
    ansicht = aktionen.ansicht(wurzel, "")
    fertig = (
        html._env()
        .get_template("aktionen/seite.html.j2")
        .render(
            prefix="../",
            promo_view=ansicht,
            seit=seit.fuer_promo(ansicht),
            farben=anbieter_farben,
        )
    )
    return BeautifulSoup(fertig, "html.parser")


def _echte_quellen() -> list:
    return aktionen.lade_quellen(REPO)


def _text(element) -> str:
    return " ".join(element.get_text(" ").split())


def _texte(seite: BeautifulSoup, stelle: str) -> list[str]:
    return [_text(e) for e in seite.select(stelle)]


def _karten(seite: BeautifulSoup) -> dict[str, BeautifulSoup]:
    return {_text(k.select_one(".pk-titel")): k for k in seite.select(".pkarte")}


def _bericht(wurzel: Path, tag: date = TAG) -> str:
    return (wurzel / f"data/reports/promo/{tag}.md").read_text("utf-8")


# --- Lesen ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ki_antwort, ziel",
    [
        ({}, "https://alpha.test/bonus"),
        ({"link_index": " 1 "}, "https://alpha.test/bonus"),
        ({"link_index": 1.0}, "https://alpha.test/bonus"),
        ({"link_index": None}, ALPHA),
        ({"link_index": 99}, ALPHA),
        ({"link_index": 1.5}, ALPHA),
        ({"link_index": None, "url": "https://erfunden.test/"}, ALPHA),
    ],
)
def test_die_karte_fuehrt_zum_angebot_sonst_zur_gelesenen_seite(
    wurzel, netz, ki_antwort, ziel
):
    netz.seiten[ALPHA] = [Angebot("Bonus", link="/bonus", ki_antwort=ki_antwort)]
    netz.zusatz = '<section><a href="/flat">Flat</a></section>'
    _sammle(wurzel)
    assert _karten(_seite(wurzel))["Bonus"].a["href"] == ziel


def test_ein_werbelink_zu_fremden_seiten_wird_nie_zum_angebot(wurzel, netz):
    netz.seiten[ALPHA] = [Angebot("Bonus", link="https://werbenetz.test/klick")]
    _sammle(wurzel)
    assert _karten(_seite(wurzel))["Bonus"].a["href"] == ALPHA


@pytest.mark.parametrize(
    "zusatz, wird_neu_gelesen",
    [
        ('<a href="/flat?tarif=s&utm_source=mail">Flat</a>', False),
        ('<a href="/flat?tarif=s">Flat</a><nav>Neues Menü</nav>', False),
        ('<a href="/flat?tarif=s">Flat</a><script>var zeit = 2</script>', False),
        ('<a href="/flat?tarif=m">Flat</a>', True),
        ('<a href="/flat?tarif=s">Flat</a> Nur heute!', True),
    ],
    ids=["nur Zählparameter", "nur Menü", "nur Skript", "neues Ziel", "neuer Text"],
)
def test_nur_eine_geaenderte_seite_kostet_eine_ki_anfrage(
    wurzel, netz, zusatz, wird_neu_gelesen
):
    netz.seiten[ALPHA] = [Angebot("Bonus")]
    netz.zusatz = '<a href="/flat?tarif=s">Flat</a>'
    _sammle(wurzel)
    netz.ki_fragen.clear()
    netz.zusatz = zusatz
    _sammle(wurzel, TAG + timedelta(days=1))
    assert ("lesen" in netz.ki_fragen) is wird_neu_gelesen


def test_die_ki_hat_ueberall_platz_fuer_ihre_antwort(wurzel, netz):
    """Mit 8.000 Token war das Modell fertig, bevor die Antwort begann (Lauf 97)."""
    netz.seiten[ALPHA] = [Angebot("Bonus")]
    _sammle(wurzel)
    assert set(netz.ki_fragen) == {"lesen", "beurteilen", "berichten"}
    assert min(netz.ki_platz) >= 16000


def test_jede_seite_einer_marke_wird_einmal_gelesen_und_gesperrte_nie(wurzel, netz):
    netz.seiten = {ALPHA: [Angebot("Bonus")], ALPHA_HANDYS: [Angebot("Gerätedeal")]}
    _sammle(wurzel)
    assert sorted(netz.abrufe) == sorted(
        [ALPHA, ALPHA_HANDYS, BETA, GAMMA, EIGEN, EPSILON]
    )
    assert set(_karten(_seite(wurzel))) == {"Bonus", "Gerätedeal"}


# --- Auslaufen -----------------------------------------------------------------------


def _verlauf(wurzel: Path, netz: Netz, tage: str) -> None:
    """``da weg da``: je Tag eine geänderte Seite mit oder ohne das Angebot."""
    for n, zustand in enumerate(tage.split()):
        netz.seiten[ALPHA] = [Angebot("Bonus")] if zustand == "da" else []
        netz.zusatz = f"<p>Ausgabe {n}</p>"
        _sammle(wurzel, TAG + timedelta(days=n))


@pytest.mark.parametrize(
    "tage, zustand",
    [
        ("da", "aktiv"),
        ("da weg", "evtl. ausgelaufen"),
        ("da weg weg", "ausgelaufen"),
        ("da weg da", "aktiv"),
        ("da weg da weg", "evtl. ausgelaufen"),
        ("da weg weg da", "aktiv"),
    ],
)
def test_eine_aktion_gilt_erst_nach_zwei_fehltreffern_in_folge_als_beendet(
    wurzel, netz, tage, zustand
):
    _verlauf(wurzel, netz, tage)
    assert _gespeichert(wurzel)["Bonus"]["status"] == zustand


def test_eine_vermutlich_beendete_aktion_steht_nicht_mehr_auf_der_seite(wurzel, netz):
    netz.seiten[ALPHA] = [Angebot("Bonus"), Angebot("Gratis Kopfhörer")]
    _sammle(wurzel)
    netz.seiten[ALPHA] = [Angebot("Gratis Kopfhörer")]
    _sammle(wurzel, TAG + timedelta(days=1))
    seite = _seite(wurzel)
    assert list(_karten(seite)) == ["Gratis Kopfhörer"]
    assert _text(seite.select_one(".pw-text")).startswith("1 Aktionen")


@pytest.mark.parametrize(
    "hindernis",
    [
        "Seite weg",
        "Seite leer",
        "KI aus",
        "KI wirr",
        "KI ohne Liste",
        "ohne KI",
        "andere Seite",
    ],
)
def test_wer_nicht_gelesen_wurde_gilt_nicht_als_beendet(wurzel, netz, hindernis):
    netz.seiten = {ALPHA: [Angebot("Bonus")], ALPHA_HANDYS: [Angebot("Gerätedeal")]}
    _sammle(wurzel)
    netz.seiten[ALPHA_HANDYS if hindernis == "andere Seite" else ALPHA] = []
    if hindernis == "Seite weg":
        del netz.seiten[ALPHA]
    if hindernis == "Seite leer":
        netz.zusatz = ""
    if hindernis == "KI aus":
        netz.ki_kaputt["lesen"] = httpx.Response(401)
    if hindernis == "KI wirr":
        netz.ki_kaputt["lesen"] = _ki_sagt("Dazu kann ich nichts sagen.")
    if hindernis == "KI ohne Liste":
        netz.ki_kaputt["lesen"] = _ki_sagt('{"fehler": "zu lang"}')
    _sammle(wurzel, TAG + timedelta(days=1), ki=hindernis != "ohne KI")
    assert _gespeichert(wurzel)["Bonus"]["status"] == "aktiv"


@pytest.mark.parametrize("ki_an", [True, False], ids=["KI gestört", "ohne KI"])
def test_eine_ungelesene_seite_kommt_am_naechsten_tag_dran(wurzel, netz, ki_an):
    netz.seiten[ALPHA] = [Angebot("Bonus")]
    netz.ki_kaputt["lesen"] = httpx.Response(401)
    _sammle(wurzel, ki=ki_an)
    netz.ki_kaputt.clear()
    _sammle(wurzel, TAG + timedelta(days=1))
    assert list(_karten(_seite(wurzel))) == ["Bonus"]


def test_ein_unlesbarer_bestand_wird_nicht_ueberschrieben(wurzel, netz):
    datei = _unlesbarer_bestand(wurzel)
    with pytest.raises(ValueError):
        _sammle(wurzel)
    assert datei.read_text("utf-8") == "{halb geschrieben"


def test_die_fassung_vor_dem_umzug_erkennt_den_bestand_wieder(wurzel, netz):
    _sammle(wurzel)
    assert _bestand(wurzel)["idSchluessel"] == "marke-zielseite-konditionen"


def test_eine_alte_aktion_ohne_vermerkte_seite_gehoert_zur_hauptseite(wurzel, netz):
    """Bis August 2026 hatte jede Marke nur eine Seite; der Bestand hat noch solche."""
    netz.seiten[ALPHA] = [Angebot("Bonus")]
    _sammle(wurzel)
    bestand = _bestand(wurzel)
    del bestand["entries"][0]["source_url"]
    (wurzel / "data/state/promo_db.json").write_text(json.dumps(bestand), "utf-8")
    netz.seiten[ALPHA] = []
    _sammle(wurzel, TAG + timedelta(days=1))
    assert _gespeichert(wurzel)["Bonus"]["status"] == "evtl. ausgelaufen"


# --- Dasselbe Angebot oder ein neues -------------------------------------------------


def _heute_und_spaeter(wurzel: Path, netz: Netz, erst: Angebot, dann: Angebot) -> dict:
    netz.seiten[ALPHA] = [erst]
    _sammle(wurzel)
    netz.seiten[ALPHA] = [dann]
    _sammle(wurzel, TAG + timedelta(days=20))
    return {titel: e["first_seen"] for titel, e in _gespeichert(wurzel).items()}


@pytest.mark.parametrize(
    "erst, dann",
    [
        (Angebot("Bonus für neue Kunden"), Angebot("Bonus für alle neuen Kunden")),
        (Angebot("Bonus", "5 GB", "/a"), Angebot("Mehr Daten", "Nun 5 GB", "/a")),
        (Angebot("Bonus", "5 GB", "/a"), Angebot("Bonus", "Nun 9 GB", "/a")),
    ],
    ids=["anderer Titel", "gleiches Ziel und gleiche Zahlen", "neue Zahlen im Text"],
)
def test_ein_umformuliertes_angebot_gilt_nicht_als_neu(wurzel, netz, erst, dann):
    assert _heute_und_spaeter(wurzel, netz, erst, dann) == {dann.titel: "2026-12-01"}


@pytest.mark.parametrize(
    "erst, dann",
    [
        (Angebot("Bonus", "5 GB", "/a"), Angebot("Mehr Daten", "Nun 9 GB", "/a")),
        (Angebot("Bonus 10 GB extra"), Angebot("Bonus 20 GB extra")),
        (Angebot("Gratis Uhr", "x", "/a"), Angebot("Flat halber Preis", "y", "/b")),
    ],
    ids=["anderer Titel und andere Zahlen", "andere Zahl im Titel", "anderes Ziel"],
)
def test_ein_anderes_angebot_wird_eine_eigene_aktion(wurzel, netz, erst, dann):
    assert _heute_und_spaeter(wurzel, netz, erst, dann) == {
        erst.titel: "2026-12-01",
        dann.titel: "2026-12-21",
    }


def test_zwei_angebote_mit_gleichem_ziel_bleiben_zwei(wurzel, netz):
    netz.seiten[ALPHA] = [
        Angebot("Gratis Kopfhörer"),
        Angebot("Allnet Flat halber Preis"),
    ]
    _sammle(wurzel)
    netz.zusatz = "<p>Neuer Text</p>"
    bilanz = _bilanz(_sammle(wurzel, TAG + timedelta(days=1)))
    assert (bilanz["promo_angebote_neu"], bilanz["promo_angebote_bestaetigt"]) == (0, 2)
    assert set(_karten(_seite(wurzel))) == {
        "Gratis Kopfhörer",
        "Allnet Flat halber Preis",
    }


def _auf_zwei_seiten(netz: Netz, erste: str, zweite: str, bild: str = "") -> None:
    netz.seiten = {
        ALPHA: [Angebot("Rabatt auf Allnet Flat", hebel=2, mechanik=erste)],
        ALPHA_HANDYS: [
            Angebot("Rabatt auf die Allnet Flat", mechanik=zweite, link="/b", bild=bild)
        ],
    }


@pytest.mark.parametrize("zweite_mechanik", ["datenbonus", "sonstiges"])
def test_dieselbe_aktion_auf_zwei_seiten_steht_einmal_da_mit_bild(
    wurzel, netz, zweite_mechanik
):
    _auf_zwei_seiten(netz, "datenbonus", zweite_mechanik, bild="/foto-900.jpg")
    _sammle(wurzel)
    assert [_bildbreite(k) for k in _seite(wurzel).select(".pkarte")] == ["900"]


def test_aehnliche_titel_mit_anderer_art_von_vorteil_sind_zwei_aktionen(wurzel, netz):
    _auf_zwei_seiten(netz, "datenbonus", "preisnachlass")
    _sammle(wurzel)
    assert len(_seite(wurzel).select(".pkarte")) == 2


# --- Bewertung -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "vorteil",
    [
        {"hebel": 3},
        {"tiefe": 3},
        {"frist": "10.12.2026"},
        {"mechanik": "datenbonus"},
    ],
    ids=[
        "lockt zum Wechsel",
        "größerer Vorteil",
        "endet bald",
        "andere Marken ziehen mit",
    ],
)
def test_die_staerkere_aktion_steht_vorn(wurzel, netz, vorteil):
    netz.seiten = {
        ALPHA: [
            Angebot("Gewöhnlich"),
            Angebot("Stark", "Ein Vorteil mehr.", **vorteil),
        ],
        BETA: [Angebot("Fremd", mechanik="datenbonus")],
    }
    _sammle(wurzel)
    assert _texte(_seite(wurzel), "#marke-alpha .pk-titel") == ["Stark", "Gewöhnlich"]


@pytest.mark.parametrize(
    "anbieter, angebot, mitziehende, achsen",
    [
        (BETA, {"hebel": 3, "tiefe": 2, "frist": "2026-12-15"}, 1, (3, 2, 3, 1, 3)),
        (
            GAMMA,
            {"hebel": 1, "tiefe": 0, "frist": "nur kurze Zeit"},
            2,
            (1, 0, 1, 2, 1),
        ),
        (ALPHA, {"hebel": 0, "tiefe": 3, "frist": "16.12.2026"}, 4, (0, 3, 2, 3, 2)),
        (ALPHA, {"hebel": 2, "tiefe": 2, "frist": "30.11.2026"}, 0, (2, 2, 2, 0, 0)),
        (ALPHA, {"hebel": 2, "tiefe": 2, "frist": "6. Dezember"}, 0, (2, 2, 2, 0, 3)),
        (ALPHA, {"hebel": 2, "tiefe": 2, "frist": "31.01."}, 0, (2, 2, 2, 0, 2)),
        (ALPHA, {"hebel": 2, "tiefe": 2, "frist": "29.11. 11 Uhr"}, 0, (2, 2, 2, 0, 0)),
        (
            ALPHA,
            {"hebel": 2, "tiefe": 2, "frist": "01.11. bis 31.12.2026"},
            0,
            (2, 2, 2, 0, 2),
        ),
    ],
    ids=[
        "Netzbetreiber",
        "kleine Reichweite",
        "ganzer Markt zieht mit",
        "Frist vorbei",
        "Frist mit Monatsnamen",
        "Frist im nächsten Jahr",
        "Frist ohne Jahr vorbei",
        "Zeitspanne",
    ],
)
def test_die_punktzahl_folgt_der_festen_formel(
    wurzel, netz, anbieter, angebot, mitziehende, achsen
):
    """Je 0 bis 3 Punkte: 30 % Wechselhebel, 25 % Vorteil, 20 % Reichweite,
    15 % mitziehende Marken, 10 % Frist."""
    netz.seiten = {anbieter: [Angebot("Geprüft", mechanik="zugabe", **angebot)]}
    andere = [url for url in (ALPHA, BETA, GAMMA, EIGEN, EPSILON) if url != anbieter]
    for url in andere[:mitziehende]:
        netz.seiten[url] = [Angebot(f"Auch {url}", mechanik="zugabe")]
    _sammle(wurzel)
    erwartet = sum(g * a for g, a in zip((30, 25, 20, 15, 10), achsen, strict=True)) / 3
    assert _gespeichert(wurzel)["Geprüft"]["score"] == round(erwartet)


def test_eine_dezemberfrist_ist_im_januar_vorbei(wurzel, netz):
    netz.seiten = {
        ALPHA: [Angebot("Vorbei", frist="31.12.")],
        ALPHA_HANDYS: [Angebot("Läuft", frist="31.12.2027")],
    }
    _sammle(wurzel, date(2027, 1, 2))
    vorbei, laeuft = (_gespeichert(wurzel)[t]["score"] for t in ("Vorbei", "Läuft"))
    assert vorbei < laeuft


def test_eine_nicht_mehr_beobachtete_marke_kostet_keine_ki_anfrage(wurzel, netz):
    netz.seiten[ALPHA] = [Angebot("Bonus")]
    netz.ki_kaputt["beurteilen"] = httpx.Response(401)
    _sammle(wurzel)
    netz.ki_fragen.clear()
    liste = wurzel / "config/promo_sources.yaml"
    liste.write_text(f'brands: [{{name: Beta, url: "{BETA}"}}]', "utf-8")
    _sammle(wurzel, TAG + timedelta(days=1))
    assert "beurteilen" not in netz.ki_fragen


@pytest.mark.parametrize("zitat", ["steht nirgends auf der Seite", ""])
def test_ein_urteil_ohne_beleg_im_text_zaehlt_wenig(wurzel, netz, zitat):
    netz.seiten[ALPHA] = [
        Angebot("Behauptet", hebel=3, tiefe=3, zitat=zitat),
        Angebot("Belegt", hebel=2, tiefe=1),
    ]
    _sammle(wurzel)
    assert _texte(_seite(wurzel), ".pk-titel") == ["Belegt", "Behauptet"]


@pytest.mark.parametrize(
    "text, modell, neues_urteil",
    [
        (TEXT, "modell", False),
        ("Jetzt drei Monate gratis.", "modell", True),
        (TEXT, "neu", True),
    ],
    ids=["unverändert", "neuer Angebotstext", "neues Modell"],
)
def test_ein_urteil_gilt_bis_sich_text_oder_modell_aendert(
    wurzel, netz, text, modell, neues_urteil
):
    netz.seiten[ALPHA] = [Angebot("Bonus")]
    _sammle(wurzel)
    netz.ki_fragen.clear()
    netz.seiten[ALPHA] = [Angebot("Bonus", text)]
    netz.zusatz = "<p>Neue Fußnote</p>"
    _sammle(wurzel, TAG + timedelta(days=1), modell=modell)
    assert ("beurteilen" in netz.ki_fragen) is neues_urteil


PUNKTE = {
    70: Angebot("Bonus", hebel=3, tiefe=2, frist="10.12.2026"),
    67: Angebot("Bonus", hebel=3, tiefe=2, frist="31.01.2027"),
    58: Angebot("Bonus", "Nur noch kurz gratis.", hebel=3, tiefe=1, frist="31.01.2027"),
}


@pytest.mark.parametrize(
    "punkte, hervorgehoben",
    [([70], True), ([67], False), ([70, 67], True), ([70, 58], False)],
)
def test_hervorgehoben_ab_68_punkten_und_erst_unter_60_nicht_mehr(
    wurzel, netz, punkte, hervorgehoben
):
    for tag, zahl in enumerate(punkte):
        netz.seiten[ALPHA] = [PUNKTE[zahl]]
        netz.zusatz = f"<p>Ausgabe {tag}</p>"
        _sammle(wurzel, TAG + timedelta(days=tag))
    gespeichert = _gespeichert(wurzel)["Bonus"]
    assert (gespeichert["score"], gespeichert["highlight"]) == (
        punkte[-1],
        hervorgehoben,
    )


def test_ohne_urteil_bleibt_die_aktion_sichtbar_und_wird_spaeter_beurteilt(
    wurzel, netz
):
    netz.seiten[ALPHA] = [Angebot("Bonus")]
    netz.ki_kaputt["beurteilen"] = httpx.Response(401)
    _sammle(wurzel)
    assert list(_karten(_seite(wurzel))) == ["Bonus"]
    netz.ki_kaputt.clear()
    _sammle(wurzel, TAG + timedelta(days=1))
    assert _gespeichert(wurzel)["Bonus"]["score"] is not None


def test_ein_unsinniges_urteil_haelt_den_lauf_nicht_auf(wurzel, netz):
    netz.seiten[ALPHA] = [Angebot("Bonus", hebel=float("inf"))]
    _sammle(wurzel)
    assert list(_karten(_seite(wurzel))) == ["Bonus"]


# --- Bericht und Protokoll -----------------------------------------------------------


def test_der_bericht_der_ki_wird_veroeffentlicht(wurzel, netz):
    netz.seiten[ALPHA] = [Angebot("Bonus")]
    _sammle(wurzel)
    assert _bericht(wurzel).strip() == KI_BERICHT.strip()


@pytest.mark.parametrize(
    "ki_bericht",
    [
        KI_BERICHT.replace("Mehrere Anbieter locken", "Vodafone sollte kontern"),
        KI_BERICHT.replace(f"]({ALPHA})", "]"),
        KI_BERICHT.replace("## Quellenbasis", ""),
    ],
    ids=["gibt Rat", "ohne Links", "ohne Quellenteil"],
)
def test_ein_unbrauchbarer_bericht_wird_durch_die_liste_ersetzt(
    wurzel, netz, ki_bericht
):
    netz.seiten[ALPHA] = [Angebot("Bonus", link="/bonus", frist="31.12.2026")]
    netz.ki_bericht = ki_bericht
    _sammle(wurzel)
    bericht = _bericht(wurzel)
    assert "Für diesen Lauf liegt kein Redaktionstext vor." in bericht
    assert (
        "[Alpha – Bonus](https://alpha.test/bonus) · gueltig bis 31.12.2026" in bericht
    )


def test_die_liste_nennt_nur_laufende_aktionen(wurzel, netz):
    _verlauf(wurzel, netz, "da weg")
    bericht = _bericht(wurzel, TAG + timedelta(days=1))
    assert "Bonus" not in bericht
    assert "keine belegte aktive Aktion" in bericht


def test_das_protokoll_trennt_neue_bestaetigte_und_gescheiterte(wurzel, netz):
    netz.seiten = {ALPHA: [Angebot("Bonus")], BETA: [Angebot("Flat")]}
    _sammle(wurzel)
    netz.seiten[ALPHA] = [Angebot("Bonus"), Angebot("Gratis Kopfhörer")]
    erwartet = {
        "promo_seiten_gelesen": 2,
        "promo_angebote_neu": 1,
        "promo_angebote_bestaetigt": 1,
        "promo_extraktion_fehler": 0,
    }
    assert _bilanz(_sammle(wurzel, TAG + timedelta(days=1))) == erwartet
    netz.zusatz = "<p>Neuer Text</p>"
    netz.ki_kaputt["lesen"] = httpx.Response(401)
    gescheitert = _bilanz(_sammle(wurzel, TAG + timedelta(days=2)))
    assert gescheitert == dict.fromkeys(erwartet, 0) | {
        "promo_seiten_gelesen": 2,
        "promo_extraktion_fehler": 2,
    }


def test_ohne_lauf_nennt_das_protokoll_keine_zahlen():
    assert _bilanz({}) == {}


# --- Bilder --------------------------------------------------------------------------


def _bildbreite(karte) -> str | None:
    bild = karte.select_one(".pk-bild img")
    return bild["width"] if bild else None


@pytest.mark.parametrize(
    "neben_dem_angebot, anderswo, breite",
    [
        (
            '<a href="/bonus"><img src="/foto-900.jpg"></a>',
            '<img src="/foto-800.jpg">',
            "900",
        ),
        ('<a href="/bonus?farbe=rot"><img src="/foto-900.jpg"></a>', "", "900"),
        (
            '<img src="/foto-900.jpg" alt="Kinderuhr">',
            '<img src="/foto-800.jpg">',
            "900",
        ),
        ('<a href="/bonus"><img src="/klein-400.jpg"></a>', "", None),
        ('<a href="/bonus"><img src="/weiss-900.jpg"></a>', "", None),
        (
            '<a href="/bonus"><img src="/weg-900.jpg"><img src="/foto-800.jpg"></a>',
            "",
            "800",
        ),
        ('<img src="/foto-900.jpg" alt="Testsieger-Siegel">', "", None),
        ('<a href="/bonus"><img src="/energielabel-900.jpg"></a>', "", None),
        (
            '<a href="/bonus"><img src="/foto-600.jpg" '
            'srcset="/foto-600.jpg 600w, /foto-1200.jpg 1200w"></a>',
            "",
            "1200",
        ),
        (
            '<a href="/bonus"><picture><source srcset="/foto-1100.jpg 1100w">'
            '<img src="/foto-600.jpg"></picture></a>',
            "",
            "1100",
        ),
        ('<header><a href="/bonus"><img src="/foto-900.jpg"></a></header>', "", "900"),
        ('<nav><a href="/bonus"><img src="/foto-900.jpg"></a></nav>', "", None),
        ('<footer><a href="/bonus"><img src="/foto-900.jpg"></a></footer>', "", None),
    ],
    ids=[
        "im Link des Angebots",
        "Link mit anderem Parameter",
        "Bildtext nennt das Angebot",
        "zu klein",
        "weiße Fläche",
        "erstes nicht abrufbar",
        "Siegel",
        "Energielabel",
        "größte Fassung",
        "Fassung für große Bildschirme",
        "im Seitenkopf",
        "im Menü",
        "in der Fußzeile",
    ],
)
def test_die_karte_zeigt_das_bild_ihres_angebots(
    wurzel, netz, neben_dem_angebot, anderswo, breite
):
    netz.seiten[ALPHA] = [Angebot("Kinderuhr", link="/bonus")]
    netz.zusatz = f"<section>{anderswo}</section><section>{neben_dem_angebot}</section>"
    _sammle(wurzel)
    karte = _karten(_seite(wurzel))["Kinderuhr"]
    assert _bildbreite(karte) == breite


@pytest.mark.parametrize(
    "motiv",
    [
        '<section><img src="/foto-1000.jpg"></section>',
        '<meta property="og:image" content="/foto-1000.jpg">',
    ],
    ids=["Bild der Seite", "Vorschaubild der Seite"],
)
def test_die_grosse_karte_zeigt_das_allgemeine_motiv(wurzel, netz, motiv):
    schwach = [Angebot("Gratis Kopfhörer"), Angebot("Flat halber Preis")]
    netz.seiten[ALPHA] = [Angebot("Stark", hebel=3), *schwach]
    netz.zusatz = motiv
    _sammle(wurzel)
    stark, *andere = _seite(wurzel).select(".pkarte")
    assert (_text(stark.select_one(".pk-titel")), _bildbreite(stark)) == (
        "Stark",
        "1000",
    )
    assert [_bildbreite(karte) for karte in andere] == [None, None]


def test_eine_kaputte_bildadresse_kostet_nur_dieses_bild(wurzel, netz):
    netz.seiten = {
        ALPHA: [
            Angebot("Bonus", link="/a", bild="https://bild.test:port/foto-900.jpg")
        ],
        BETA: [Angebot("Kinderuhr", link="/b", bild="/foto-800.jpg")],
    }
    _sammle(wurzel)
    breiten = {titel: _bildbreite(k) for titel, k in _karten(_seite(wurzel)).items()}
    assert breiten == {"Bonus": None, "Kinderuhr": "800"}


def test_ein_bild_mit_link_zur_startseite_belegt_kein_angebot(wurzel, netz):
    start = "https://gamma.test/"
    quellen = wurzel / "config/promo_sources.yaml"
    quellen.write_text(quellen.read_text("utf-8").replace(GAMMA, start), "utf-8")
    netz.seiten[start] = [Angebot("Allnet halber Preis"), Angebot("Kinderuhr")]
    netz.zusatz = (
        '<section><a href="/#app"><img src="/foto-600.jpg" '
        'srcset="/foto-600.jpg 600w" alt="App laden"></a></section>'
    )
    _sammle(wurzel)
    breiten = [_bildbreite(karte) for karte in _seite(wurzel).select(".pkarte")]
    assert breiten == [None, None]


def test_von_zwei_gleich_gut_belegten_bildern_gewinnt_das_breitere(wurzel, netz):
    netz.seiten[ALPHA] = [Angebot("Kinderuhr")]
    netz.zusatz = "".join(
        f'<section><img srcset="/foto-{breite}.jpg {breite}w" '
        'alt="Kinderuhr ohne Grundgebühr"></section>'
        for breite in (510, 1200)
    )
    _sammle(wurzel)
    assert _bildbreite(_karten(_seite(wurzel))["Kinderuhr"]) == "1200"


def test_das_motiv_einer_seite_geht_nur_an_eine_aktion_dieser_seite(wurzel, netz):
    netz.seiten = {
        ALPHA: [Angebot("Stark", hebel=3), Angebot("Ohne Bild", hebel=2)],
        ALPHA_HANDYS: [Angebot("Gerätedeal")],
    }
    netz.motive = {ALPHA: "/foto-900.jpg", ALPHA_HANDYS: "/foto-1000.jpg"}
    _sammle(wurzel)
    breiten = {titel: _bildbreite(k) for titel, k in _karten(_seite(wurzel)).items()}
    assert breiten == {"Stark": "900", "Ohne Bild": None, "Gerätedeal": "1000"}


def test_ein_verschwundenes_bild_wird_zur_schriftkachel(wurzel, netz):
    for n, bild in enumerate(["/foto-900.jpg", "/weg-900.jpg"]):
        netz.seiten[ALPHA] = [Angebot("Bonus", link="/a", bild=bild)]
        _sammle(wurzel, TAG + timedelta(days=n))
    karte = _karten(_seite(wurzel))["Bonus"]
    assert _bildbreite(karte) is None
    assert _text(karte.select_one(".pk-typo-zahl")) == "Aktion"


def test_ein_bildtext_den_jedes_bild_traegt_belegt_kein_angebot(wurzel, netz):
    titel = ["Tarif Rot", "Tarif mit Uhr", "Tarif zum Verschenken"]
    netz.seiten[ALPHA] = [Angebot(t, hebel=3 - n) for n, t in enumerate(titel)]
    netz.zusatz = "".join(
        f'<section><img src="/foto-{breite}.jpg" alt="Tarif"></section>'
        for breite in (900, 910, 920, 930, 940)
    )
    _sammle(wurzel)
    breiten = [_bildbreite(karte) for karte in _seite(wurzel).select(".pkarte")]
    assert breiten == ["900", None, None], "nur das allgemeine Motiv ist belegt"


def test_ein_motiv_steht_nur_auf_einer_karte(wurzel, netz):
    netz.seiten = {
        ALPHA: [Angebot("Bonus", link="/a", bild="https://bilder.test/foto-900.jpg")],
        BETA: [Angebot("Flat", link="/b", bild="https://bilder.test/foto-900.jpg")],
    }
    _sammle(wurzel)
    karten = _karten(_seite(wurzel))
    assert [_bildbreite(karten[t]) for t in ("Bonus", "Flat")] == ["900", None]


def test_ein_bekanntes_bild_wird_nicht_noch_einmal_geholt(wurzel, netz):
    netz.seiten[ALPHA] = [Angebot("Bonus", link="/a", bild="/foto-900.jpg")]
    _sammle(wurzel)
    _sammle(wurzel, TAG + timedelta(days=1))
    assert netz.abrufe.count("https://alpha.test/foto-900.jpg") == 1


def test_ein_ersetztes_bild_wird_geloescht(wurzel, netz):
    for n, bild in enumerate(["/foto-900.jpg", "/foto-800.jpg"]):
        netz.seiten[ALPHA] = [Angebot("Bonus", link="/a", bild=bild)]
        _sammle(wurzel, TAG + timedelta(days=n))
    abgelegt = list((wurzel / "data/state/promo_images").glob("*.jpg"))
    assert [Image.open(bild).width for bild in abgelegt] == [800]


# --- Seite ---------------------------------------------------------------------------


def test_die_anbieter_stehen_nach_rang_und_der_eigene_als_vergleich_am_ende(
    wurzel, netz
):
    netz.seiten = {
        GAMMA: [Angebot("Sehr stark", hebel=3, tiefe=3)],
        EIGEN: [Angebot("Eigene Aktion")],
        ALPHA: [Angebot("Bonus")],
    }
    _sammle(wurzel)
    seite = _seite(wurzel)
    assert _texte(seite, ".pmarke-name") == ["Alpha", "Gamma", "Eigen"]
    assert _texte(seite, ".pmarke-zusatz")[-1] == "Vergleich"
    assert (
        _text(seite.select_one(".promo-ruhe"))
        == "Ohne bestätigte Aktion: Beta · Epsilon"
    )


def test_die_kopfzahl_zaehlt_nur_aktionen_der_wettbewerber(wurzel, netz):
    netz.seiten = {
        ALPHA: [Angebot("Gratis Kopfhörer"), Angebot("Flat halber Preis")],
        BETA: [Angebot("Bonus")],
        EIGEN: [Angebot("Eigene Aktion")],
    }
    _sammle(wurzel)
    kopf = _seite(wurzel).select_one(".pw-text")
    assert _text(kopf).startswith("3 Aktionen bei 2 Marken 3 neu diese Woche")


def test_eine_marke_ohne_bestaetigte_aktion_wird_so_genannt(wurzel, netz):
    netz.seiten = {ALPHA: [Angebot("Bonus")], BETA: [Angebot("Kinderuhr")]}
    _sammle(wurzel)
    netz.seiten[ALPHA] = []
    _sammle(wurzel, TAG + timedelta(days=1))
    namen = _texte(_seite(wurzel), ".promo-ruhe a")
    assert namen == ["Alpha", "Gamma", "Epsilon", "Eigen"]


def test_die_marktlage_zaehlt_marken_und_nicht_angebote(wurzel, netz):
    netz.seiten = {
        ALPHA: [
            Angebot("Gratis Kopfhörer", mechanik="zugabe"),
            Angebot("Uhr geschenkt", mechanik="zugabe"),
        ],
        BETA: [Angebot("Mehr Daten", mechanik="datenbonus")],
        GAMMA: [
            Angebot("Daten doppelt", mechanik="datenbonus"),
            Angebot("Allerlei", mechanik="sonstiges"),
        ],
        EIGEN: [Angebot("Eigene Zugabe", mechanik="zugabe")],
    }
    _sammle(wurzel)
    zeilen = _texte(_seite(wurzel), ".lage-zeile")
    assert zeilen == ["mehr Datenvolumen 2 Marken", "Gratis-Zugabe 1 Marke"]


@pytest.mark.parametrize(
    "titel, mechanik, kachel",
    [
        ("20 GB für 6,99 € im Monat", "datenbonus", "20 GB · 6,99 €"),
        ("Jahrestarife: einmal zahlen", "zugabe", "Jahrestarife"),
        ("Gratis Kopfhörer dazu", "zugabe", "Gratis-Zugabe"),
        ("Gratis Kopfhörer dazu", "sonstiges", "Aktion"),
    ],
)
def test_ohne_bild_traegt_die_karte_den_kern_des_angebots(
    wurzel, netz, titel, mechanik, kachel
):
    netz.seiten[ALPHA] = [Angebot(titel, mechanik=mechanik)]
    _sammle(wurzel)
    assert _texte(_seite(wurzel), ".pk-typo-zahl") == [kachel]


def test_eine_aktion_ohne_bestimmte_art_nennt_keine(wurzel, netz):
    netz.seiten[ALPHA] = [Angebot("20 GB geschenkt", mechanik="sonstiges")]
    _sammle(wurzel)
    assert "sonstiges" not in _text(_seite(wurzel))


def test_zwei_karten_einer_marke_tragen_nicht_dieselbe_kachel(wurzel, netz):
    netz.seiten[ALPHA] = [
        Angebot("Jahrestarif: 10 € sparen", hebel=3),
        Angebot("Wechselprämie: 10 € geschenkt"),
    ]
    _sammle(wurzel)
    assert _texte(_seite(wurzel), ".pk-typo-zahl") == ["10 €", "Wechselprämie"]


@pytest.mark.parametrize(
    "tage_danach, frist, hinweise",
    [
        (0, None, ["Neu"]),
        (9, None, ["Neu"]),
        (10, None, []),
        (20, "28.12.2026", ["Endet bald"]),
        (20, "29.12.2026", []),
        (30, "05.01.", ["Endet bald"]),
        (30, "24. Dezember", []),
        (20, "nur kurze Zeit", []),
    ],
)
def test_neue_und_bald_endende_aktionen_sind_markiert(
    wurzel, netz, tage_danach, frist, hinweise
):
    netz.seiten[ALPHA] = [Angebot("Bonus", frist=frist)]
    _sammle(wurzel)
    _sammle(wurzel, TAG + timedelta(days=tage_danach))
    assert _texte(_seite(wurzel), ".pk-flag") == hinweise


# --- Ausgelieferte Konfiguration und gebaute Website ---------------------------------


def test_jede_marke_hat_ihren_eigenen_platz_und_jede_seite_steht_einmal_da():
    quellen = _echte_quellen()
    raenge = [q.rang for q in quellen]
    seiten = [seite.url.rstrip("/") for q in quellen for seite in q.pages]
    netzbetreiber = [q.rang for q in quellen if q.tier == 1]
    assert None not in raenge
    assert sorted(raenge)[: len(netzbetreiber)] == sorted(netzbetreiber)
    assert sorted(set(raenge)) == sorted(raenge), "zwei Marken teilen sich einen Rang"
    assert sorted(set(seiten)) == sorted(seiten), "eine Seite ist doppelt eingetragen"


@pytest.fixture
def website(wurzel, netz) -> Path:
    """Die ganze gebaute Website mit einer bebilderten und zwei bildlosen Aktionen."""
    netz.seiten[ALPHA] = [
        Angebot("Bonus", link="/a", bild="/foto-900.jpg"),
        Angebot("20 GB geschenkt"),
        Angebot("Flat für 9,99 €"),
    ]
    _sammle(wurzel)
    echt = shutil.copytree(REPO / "config", wurzel / "config", dirs_exist_ok=True)
    (echt / "promo_sources.yaml").write_text(QUELLEN, "utf-8")
    html.render_site(wurzel / "site", wurzel / "data/reports", load_config(wurzel))
    return wurzel / "site/promo"


def test_die_gebaute_website_zeigt_aktionen_bilder_bericht_und_quellen(website):
    seite = BeautifulSoup((website / "index.html").read_text("utf-8"), "html.parser")
    karten = _karten(seite)
    bilder = [karte.select_one(".pk-bild img")["src"] for karte in karten.values()]
    assert len(set(bilder)) == 3, "ohne eigenes Bild zeigt jede Karte ein anderes Foto"
    assert all((website / bild).is_file() for bild in bilder)
    assert _text(karten["20 GB geschenkt"].select_one(".pk-zahl")) == "20 GB"
    assert "Mehrere Anbieter locken" in _text(seite.select_one("#promo-wochentext"))
    quellen = (website / "quellen.html").read_text("utf-8")
    assert ALPHA_HANDYS in quellen and "https://delta.test/aktionen" in quellen


def test_ein_unlesbarer_bestand_steht_als_ausfall_auf_der_seite(wurzel):
    _unlesbarer_bestand(wurzel)
    shutil.copytree(REPO / "config", wurzel / "config", dirs_exist_ok=True)
    (wurzel / "data/reports").mkdir()
    html.render_site(wurzel / "site", wurzel / "data/reports", load_config(wurzel))
    gebaut = (wurzel / "site/promo/index.html").read_text("utf-8")
    seite = _text(BeautifulSoup(gebaut, "html.parser"))
    assert "Die Aktionen sind gerade nicht lesbar." in seite
    assert "bei keinem beobachteten" not in seite, (
        "ein Ausfall ist kein leeres Ergebnis"
    )
