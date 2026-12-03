"""Cookies über die Sprünge einer von Hand geprüften Weiterleitung.

``http._hole_gepruefte_weiterleitung`` folgt Weiterleitungen selbst, damit die Prüfung
(Wartung, robots.txt) VOR dem Sprung läuft. Die Cookies einer 30x gehen dabei als
``Cookie``-Kopfzeile mit, nach den Regeln des Cookie-Glases (Host und Pfad), ohne
``cookies=`` je Anfrage (in httpx 0.28 veraltet). Kein httpx-Import hier: Quellen nur
über ``collect.http``; die Anfrage kommt von dort.
"""

from __future__ import annotations

from typing import Any


def kopf_mit_cookie(kopf: dict, cookies: Any, anfrage: Any) -> dict[str, str]:
    """``kopf`` ohne eigenes ``Cookie``, dazu die Cookies des Glases ``cookies``, die
    für ``anfrage`` gelten."""
    cookies.set_cookie_header(anfrage)
    ohne = {k: v for k, v in kopf.items() if k.lower() != "cookie"}
    mit = {"cookie": anfrage.headers["cookie"]} if "cookie" in anfrage.headers else {}
    return {**ohne, **mit}
