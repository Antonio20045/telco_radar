"""Zerlegt das HTML einer Aktionsseite in Text, Links und Bilder."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup, Tag

MAX_ZEICHEN = 12_000
MAX_LINKS = 30
MAX_BILDER = 60
_OHNE_INHALT = ("script", "style", "noscript", "svg", "iframe", "form", "nav", "footer")
_VORSCHAUBILD = (
    ("property", "og:image:secure_url"),
    ("property", "og:image"),
    ("name", "twitter:image"),
    ("name", "twitter:image:src"),
)
_QUELLE = ("src", "data-src", "data-lazy-src", "data-original", "data-image-src")
_FASSUNGEN = ("srcset", "data-srcset")
_LEERRAUM = re.compile(r"[ \t]+")
_ZAEHLPARAMETER = re.compile(r"utm_|ff_", re.I)


@dataclass(frozen=True)
class Link:
    """Ein Link auf derselben Domain und die Worte, die zu ihm gehören."""

    url: str
    text: str


@dataclass(frozen=True)
class Bild:
    """Ein Bild der Seite ``seite``, das Ziel des Links darum und die Worte dabei.

    ``breite`` ist die angekündigte Breite, ``None`` ohne Angabe.
    """

    url: str
    seite: str
    ziel: str = ""
    text: str = ""
    breite: int | None = None


@dataclass(frozen=True)
class Anbieterseite:
    """Was von der Seite gelesen wird."""

    text: str
    links: list[Link]
    bilder: list[Bild]

    @property
    def fingerabdruck(self) -> str:
        """Ändert sich mit dem Text oder einem Linkziel, nicht mit Zählparametern."""
        inhalt = self.text
        if self.links:
            ziele = sorted(_ohne_zaehlparameter(link.url) for link in self.links)
            inhalt += "\n\x00LINKS\x00\n" + "\n".join(ziele)
        return hashlib.sha256(inhalt.encode()).hexdigest()


def zerlege(html: str, url: str) -> Anbieterseite:
    """Bilder dürfen im Seitenkopf stehen, Text und Links nicht."""
    suppe = BeautifulSoup(html, "html.parser")
    vorschau = _vorschaubild(suppe, url)
    _entferne(suppe, _OHNE_INHALT)
    bilder = _bilder(suppe, url)
    if vorschau:
        bilder.append(Bild(vorschau, url))
    _entferne(suppe, ("header",))
    zeilen = (_LEERRAUM.sub(" ", z).strip() for z in suppe.get_text("\n").splitlines())
    text = "\n".join(z for z in zeilen if z)
    return Anbieterseite(text[:MAX_ZEICHEN], _links(suppe, url), bilder)


def _adresse(seite: str, verweis: str) -> str:
    """Die volle Webadresse; leer, wenn der Verweis keine ist (``tel:``, kaputt)."""
    try:
        url = urljoin(seite, verweis)
        return url if urlsplit(url).scheme in ("http", "https") else ""
    except ValueError:
        return ""


def _entferne(suppe: BeautifulSoup, namen: tuple[str, ...]) -> None:
    for element in suppe.find_all(namen):
        element.decompose()


def _links(suppe: BeautifulSoup, seite: str) -> list[Link]:
    """Links auf dieselbe Domain, damit kein Werbenetz zum Angebot wird."""
    domain = urlsplit(seite).netloc.lower()
    gefunden: dict[str, Link] = {}
    for a in suppe.find_all("a", href=True):
        href = str(a["href"]).strip()
        ziel = _adresse(seite, href)
        if not href or href.startswith("#") or urlsplit(ziel).netloc.lower() != domain:
            continue
        text = _worte_dabei(a)
        if text and ziel not in gefunden:
            gefunden[ziel] = Link(ziel, text)
        if len(gefunden) == MAX_LINKS:
            break
    return list(gefunden.values())


def _bilder(suppe: BeautifulSoup, seite: str) -> list[Bild]:
    gefunden: dict[str, Bild] = {}
    for img in suppe.find_all("img"):
        quelle, breite = _groesste_fassung(img)
        url = _adresse(seite, quelle)
        vektor_oder_gif = urlsplit(url).path.lower().endswith((".svg", ".gif"))
        if not quelle or not url or vektor_oder_gif or url in gefunden:
            continue
        anker = img.find_parent("a", href=True)
        alt = " ".join(str(img.get("alt") or "").split())
        gefunden[url] = Bild(
            url=url,
            seite=seite,
            ziel=_adresse(seite, str(anker["href"]).strip()) if anker else "",
            text=" - ".join(t for t in (alt, _worte_dabei(img)) if t)[:200],
            breite=breite,
        )
        if len(gefunden) == MAX_BILDER:
            break
    return list(gefunden.values())


def _vorschaubild(suppe: BeautifulSoup, seite: str) -> str:
    for attribut, name in _VORSCHAUBILD:
        meta = suppe.find("meta", attrs={attribut: name})
        inhalt = str(meta.get("content") or "").strip() if meta else ""
        if inhalt:
            return _adresse(seite, inhalt)
    return ""


def _groesste_fassung(img: Tag) -> tuple[str, int | None]:
    """Die breiteste Fassung; ohne Breitenangabe die zuerst genannte."""
    elemente = [img]
    if img.parent and img.parent.name == "picture":
        elemente += img.parent.find_all("source")
    fassungen = [
        fassung
        for element in elemente
        for attribut in _FASSUNGEN
        if (fassung := _aus_srcset(str(element.get(attribut) or "")))
    ]
    einfach = next((str(img[a]).strip() for a in _QUELLE if img.get(a)), "")
    if einfach:
        fassungen.append((einfach, None))
    if not fassungen:
        return "", None
    return max(fassungen, key=lambda f: f[1] or 0)


def _aus_srcset(srcset: str) -> tuple[str, int | None] | None:
    """Aus ``a.jpg 768w, b.jpg 1920w`` die breiteste; ohne Breiten die letzte."""
    beste: tuple[str, int | None] | None = None
    for eintrag in srcset.split(","):
        url, *angabe = eintrag.split() or [""]
        zahl = re.fullmatch(r"(\d+)w", angabe[0]) if angabe else None
        breite = int(zahl[1]) if zahl else None
        if url and (beste is None or (breite or 0) >= (beste[1] or 0)):
            beste = (url, breite)
    return beste


def _worte_dabei(element: Tag) -> str:
    """Die nächste Überschrift im selben Kasten und der eigene Text.

    Der Linktext allein reicht oft nicht („Nur 27,49 EUR“), das Gerät steht in der
    Überschrift darüber. Ohne Überschrift zählt der Text des Kastens.
    """
    eigener = element.get_text(" ", strip=True)
    texte = [eigener]
    for umgebung in _umgebungen(element):
        ueberschrift = umgebung.find(["h1", "h2", "h3", "h4"])
        if ueberschrift:
            titel = ueberschrift.get_text(" ", strip=True)
            if titel != eigener:
                texte.insert(0, titel)
            break
        if umgebung.name in ("article", "li", "div", "section"):
            kasten = umgebung.get_text(" ", strip=True)
            if kasten != eigener:
                texte.append(kasten[:160])
            break
    return " ".join(" - ".join(t for t in texte if t).split())[:200]


def _umgebungen(element: Tag) -> Iterator[Tag]:
    """Die vier nächsten Elemente um ``element`` herum."""
    for _, umgebung in zip(range(4), element.parents, strict=False):
        yield umgebung


def _ohne_zaehlparameter(url: str) -> str:
    teile = urlsplit(url)
    behalten = [
        (name, wert)
        for name, wert in parse_qsl(teile.query, keep_blank_values=True)
        if not _ZAEHLPARAMETER.match(name)
    ]
    return urlunsplit((teile.scheme, teile.netloc, teile.path, urlencode(behalten), ""))
