"""„Frag das Archiv“ antwortet nur mit echten Meldungen und erfindet nichts."""

from pathlib import Path

import pytest

import telco_radar.report

APP_JS = Path(telco_radar.report.__file__).parent / "templates" / "app.js"
ARCHIV = [
    {
        "title": "Wechselbonus für Neukunden",
        "summary": "Anbieter A zahlt 100 Euro.",
        "operator": "Anbieter A",
        "url": "https://quelle.test/bonus",
        "date": "2026-08-01",
    },
    {
        "title": "Neue Funktürme im Norden",
        "summary": "Anbieter B baut aus.",
        "operator": "Anbieter B",
        "url": "https://quelle.test/tuerme",
        "date": "2026-08-02",
    },
    *(
        {"title": f"Netzausbau Region {n}", "url": f"https://quelle.test/{n}"}
        for n in range(10)
    ),
]


@pytest.fixture
def antwort(chromium):
    """Stellt eine Frage und gibt Text und Quellen der Antwort zurück."""
    seite = chromium.new_page()
    seite.set_content("<body><div id=ziel hidden></div></body>")
    seite.add_script_tag(path=str(APP_JS))

    def frage(text, archiv=ARCHIV):
        seite.evaluate(
            """([archiv, text]) => TelcoFrage.rendern(
                document.getElementById('ziel'), TelcoFrage.frage(archiv, text))""",
            [archiv, text],
        )
        ziel = seite.locator("#ziel")
        links = ziel.locator("a")
        return ziel.inner_text(), [
            links.nth(i).get_attribute("href") for i in range(links.count())
        ]

    yield frage
    seite.close()


def test_die_antwort_zeigt_die_passende_meldung_mit_ihrer_quelle(antwort):
    text, quellen = antwort("Gibt es einen Wechselbonus?")

    assert "Wechselbonus für Neukunden" in text
    assert quellen == ["https://quelle.test/bonus"]


@pytest.mark.parametrize(
    ("frage", "archiv"),
    [("Quantenkryptographie", ARCHIV), ("der die das", ARCHIV), ("Bonus", [])],
    ids=["Thema fehlt", "nur Füllwörter", "Archiv leer"],
)
def test_ohne_passende_meldung_nennt_die_antwort_keine(antwort, frage, archiv):
    text, quellen = antwort(frage, archiv)

    assert quellen == []
    assert len(text.splitlines()) > 1, "der Grund fehlt"
