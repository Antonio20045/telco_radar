"""Themenseiten: wie sie aussehen. Wie ein Thema entsteht: test_meldungen_bewerten."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

from telco_radar import meldungen
from telco_radar.report.html import render_site


def _meldung(
    url: str,
    titel: str,
    quelle: str,
    *,
    summary: str = "",
    relevance: int = 4,
    datum: str = "2026-08-07",
    image_w: int = 0,
) -> dict:
    h = {
        "url": url,
        "title": titel,
        "headline": titel,
        "operator": "",
        "source": quelle,
        "summary": summary or titel,
        "relevance": relevance,
        "date": datum,
    }
    if image_w:
        h |= {
            "image": f"{url.rsplit('/', 1)[-1]}.jpg",
            "image_w": image_w,
            "image_h": round(image_w * 9 / 16),
        }
    return h


LAUNCH = [
    _meldung(
        "https://a.example/1",
        "Samsung stellt Galaxy Fold8 vor",
        "Quelle A",
        image_w=1200,
    ),
    _meldung(
        "https://b.example/2",
        "Galaxy Fold8 kommt mit neuem Scharnier",
        "Quelle B",
        image_w=900,
    ),
    _meldung(
        "https://c.example/3",
        "Vorbestellungen fuer Galaxy Fold8 auf Rekordhoehe",
        "Quelle C",
    ),
    _meldung(
        "https://d.example/4",
        "Operator bewirbt Galaxy Fold8 mit Inzahlungnahme",
        "Quelle D",
    ),
    _meldung(
        "https://a.example/5", "Preis des Galaxy Fold8 in Europa bekannt", "Quelle A"
    ),
    _meldung("https://b.example/6", "Galaxy Fold8 startet in Korea", "Quelle B"),
]
_RAUSCHTITEL = [
    "Regulierer versteigert Frequenzen im Sechs-Gigahertz-Band",
    "Betreiber Alpha meldet Gewinnsprung im zweiten Quartal",
    "Glasfaserausbau in Norwegen kommt schneller voran",
    "Uebernahme zweier Rechenzentren in Brasilien genehmigt",
    "Roaminggebuehren im Pazifikraum sinken erneut",
    "Behoerde untersagt Werbung mit unbelegten Netzversprechen",
    "Neuer Chipsatz halbiert Stromverbrauch von Basisstationen",
    "Streit um Einspeiseentgelte landet vor Gericht",
    "Kabelnetzbetreiber verliert Kundschaft an Funkanschluesse",
    "Notrufsystem faellt in Portugal fuer Stunden aus",
    "Reisetarif buendelt Datenpakete fuer Nordafrika",
    "Bahnstrecken bekommen durchgehende Mobilfunkabdeckung",
]
RAUSCHEN = [
    _meldung(
        f"https://n.example/{i}",
        titel,
        f"Quelle N{i}",
        summary=f"{titel}, berichtet die Fachpresse.",
    )
    for i, titel in enumerate(_RAUSCHTITEL)
]


URTEIL = {
    "i": 0,
    "thema": True,
    "titel": "Samsung Galaxy Fold8 kommt",
    "leitsatz": "Samsung bringt sein neues Falt-Handy auf den Markt.",
    "suchwoerter": ["Samsung", "Fold8", "Galaxy"],
}


def _pflege(wurzel: Path, highlights: list[dict], tag: str = "2026-08-07") -> None:
    """Ein Lauf der Themenpflege; die KI hält jede Gruppe für den Launch."""
    daten = wurzel / "data"
    meldungen.pflege_themen(
        highlights,
        daten / "state",
        daten / "reports",
        date.fromisoformat(tag),
        lambda anweisung, text: json.dumps([URTEIL]),
    )


def test_slug_ist_stabil_und_kommt_aus_dem_titel():
    """Die Seite heisst nach ihrem Titel, und zwar in jedem Lauf gleich -
    der Link steht in Mails."""
    from telco_radar.report.html import _slug
    from telco_radar.textwerkzeug import slug

    assert slug is _slug
    assert slug("Samsung Galaxy Fold8 kommt") == "samsung-galaxy-fold8-kommt"
    assert slug("Übernahme: IHS Towers & MTN") == "uebernahme-ihs-towers-mtn"
    assert slug("Samsung Galaxy Fold8 kommt") == slug(" samsung  galaxy fold8 kommt ")


def _projekt(tmp_path, highlights):
    """Ein Projektverzeichnis mit einer Ausgabe und den Bilddateien dazu."""
    from telco_radar.report.bilder import bildordner

    reports = tmp_path / "data" / "reports"
    reports.mkdir(parents=True)
    ordner = bildordner(tmp_path)
    ordner.mkdir(parents=True, exist_ok=True)
    for h in highlights:
        if h.get("image"):
            (ordner / h["image"]).write_bytes(b"kein echtes Bild")
    (reports / "2026-08-07.json").write_text(
        json.dumps(
            {
                "date": "2026-08-07",
                "generated_with_llm": True,
                "stats": {"new": 200},
                "briefing_md": "## Auf einen Blick\n\nText.",
                "regions": {"Global": {"region_summary": "", "highlights": highlights}},
                "competitors": [],
                "run": {
                    "duration_seconds": 900.0,
                    "models": {"analyst": "m", "editor": "m"},
                    "phases": [],
                    "analysts": [],
                    "sources": [],
                    "source_summary": {"ok": 1, "empty": 0, "failed": 0},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return reports


def test_aktives_thema_bekommt_eine_seite_ein_beendetes_nicht(tmp_path):
    reports = _projekt(tmp_path, LAUNCH + RAUSCHEN)
    _pflege(tmp_path, LAUNCH + RAUSCHEN)

    site = tmp_path / "site"
    render_site(site, reports)
    seite = site / "thema" / "samsung-galaxy-fold8-kommt.html"
    assert seite.exists()

    soup = BeautifulSoup(seite.read_text(encoding="utf-8"), "html.parser")
    assert soup.select_one("h1").get_text(strip=True) == "Samsung Galaxy Fold8 kommt"
    schlagzeilen = [e.get_text(" ", strip=True) for e in soup.select(".szl")]
    assert len(schlagzeilen) == len(LAUNCH) == len(set(schlagzeilen))
    assert "thema/samsung-galaxy-fold8-kommt.html" in (site / "index.html").read_text(
        encoding="utf-8"
    )
    assert "thema/samsung-galaxy-fold8-kommt.html" not in (
        site / "reports" / "2026-08-07.html"
    ).read_text(encoding="utf-8")

    for datum in ("2026-08-11", "2026-08-14", "2026-08-18", "2026-08-21"):
        _pflege(tmp_path, [], datum)
    render_site(site, reports)
    assert not seite.exists()
    assert "thema/" not in (site / "index.html").read_text(encoding="utf-8")


def test_themenseite_zeigt_nur_belegbare_aktionen(tmp_path):
    _projekt(tmp_path, LAUNCH)
    _pflege(tmp_path, LAUNCH)
    thema = meldungen.lade_themen(tmp_path / "data" / "state")[0]

    from telco_radar.report.thema import build_thema_view

    angebote = [
        {
            "brand": "Marke A",
            "headline": "Galaxy Fold8 mit Vertrag",
            "description": "Das neue Samsung-Modell im Tarif.",
            "status": "aktiv",
            "url": "https://promo.example/a",
        },
        {
            "brand": "Marke B",
            "headline": "Samsung-Aktion",
            "description": "Rabatt auf Zubehoer.",
            "status": "aktiv",
            "url": "https://promo.example/b",
        },
        {
            "brand": "Marke C",
            "headline": "Galaxy Fold8 zum Sparpreis",
            "description": "Samsung Falt-Handy guenstiger.",
            "status": "ausgelaufen",
            "url": "https://promo.example/c",
        },
    ]
    view = build_thema_view(thema, angebote)
    assert [a["url"] for a in view["aktionen"]] == ["https://promo.example/a"]


def test_themenseite_verweist_nicht_auf_geloeschte_bilder(tmp_path):
    """Wie bei den Archivwochen: `raeume_auf()` loescht die Bilder aelterer
    Ausgaben, die Verweise bleiben im Speicher stehen."""
    reports = _projekt(tmp_path, LAUNCH)
    _pflege(tmp_path, LAUNCH)
    from telco_radar.report.bilder import bildordner

    for bild in bildordner(tmp_path).iterdir():
        bild.unlink()

    site = tmp_path / "site"
    render_site(site, reports)
    html = (site / "thema" / "samsung-galaxy-fold8-kommt.html").read_text(
        encoding="utf-8"
    )
    assert "images/" not in html


def test_kein_zu_kleines_bild_in_einer_grossen_position(tmp_path):
    """Abnahmekriterium 6 des Portals, als Test.

    Der Aufmacher stellt sein Bild rund 500 px breit dar, die zweite Reihe
    rund 580 px. Ein schmaleres Bild in dieser Position wird hochskaliert -
    genau der Befund vom 06.08.2026, nur eine Seite weiter.
    """
    from telco_radar.report.thema import MIND_BREITE_BILD, build_thema_view

    schmal = [
        dict(h, image=f"klein{i}.jpg", image_w=320, image_h=180)
        for i, h in enumerate(LAUNCH)
    ]
    _pflege(tmp_path, schmal)
    view = build_thema_view(meldungen.lade_themen(tmp_path / "data/state")[0])

    assert view["aufmacher"] is not None, "die Position bleibt besetzt"
    assert "image" not in view["aufmacher"], "nur das Bild faellt weg"
    assert all("image" not in h for h in view["zwei"])

    breit = (
        schmal[:3]
        + [dict(schmal[3], image="gross.jpg", image_w=MIND_BREITE_BILD, image_h=400)]
        + schmal[4:]
    )
    _pflege(tmp_path / "b", breit)
    view = build_thema_view(meldungen.lade_themen(tmp_path / "b/data/state")[0])
    assert view["aufmacher"]["image"] == "gross.jpg"
