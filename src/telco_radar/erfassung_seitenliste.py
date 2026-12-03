"""Der Satz zur Seitenliste eines Anbieters (1&1, 22.11.2026).

Ein Klick-Lauf plant seine Seiten aus den Kacheln der Übersicht des Vortags oder, ohne
sie, aus den besuchten Seiten (``collect.geraete.klickliste_kacheln``). Die Seite sagt
dazu nur, wie alt die Liste ist („1&1: Seitenliste vom 21.11.2026“) und wie viele
Modelle heute nicht gelesen wurden; die Störungen des Vortags bleiben in der
Ergebnisdatei. Der Satz ist kein Ausfall. Rein, ohne Netz, ohne Klick-Module (der
Zähler des Geräteangebots lädt sie nicht).
"""

from __future__ import annotations

SATZ_SEITENLISTE = "{anbieter}: Seitenliste vom {datum}"
SATZ_UEBERSICHT_HEUTE = "{anbieter}: Übersicht heute gestört"
SATZ_SEITENLISTE_ALT = "{anbieter}: Seitenliste nicht von heute"
SEITENLISTE_MARKE = ": Seitenliste"
GRUND_SEITENLISTE = "heute nicht gelesen ({liste})"
HINWEIS_SEITENLISTE = "{vermerk}, {n} {modelle} heute nicht gelesen"


def ist_seitenliste(vermerk: object, anbieter: str) -> bool:
    """Wahr, wenn ``vermerk`` der Satz zur Seitenliste von ``anbieter`` ist
    (``SATZ_SEITENLISTE``): eine Auskunft über den Stand der Liste, keine Störung."""
    return str(vermerk or "").startswith(f"{anbieter}{SEITENLISTE_MARKE}")


def luecken_grund(anbieter: str, vermerk: object) -> str:
    """Der Grund einer Lücke aus dem Vermerk des Anbieters. Der Satz zur Seitenliste
    sagt, was heute fehlt, nicht den Vermerk selbst."""
    if ist_seitenliste(vermerk, anbieter):
        liste = str(vermerk).removeprefix(f"{anbieter}: ")
        return GRUND_SEITENLISTE.format(liste=liste)
    return str(vermerk)


def hinweis_seitenliste(anbieter: str, vermerk: object, gruende: list[str]) -> str:
    """Der kurze Satz zur Seitenliste mit der Zahl der Modelle, deren Lücke diesen Grund
    trägt (``luecken_grund``); eine Lücke mit eigenem Grund (nicht im Katalog, nicht im
    Angebot) zählt nicht. Leer ohne eine solche Lücke."""
    n = gruende.count(luecken_grund(anbieter, vermerk))
    if not n:
        return ""
    modelle = "Modell" if n == 1 else "Modelle"
    return HINWEIS_SEITENLISTE.format(vermerk=vermerk, n=n, modelle=modelle)
