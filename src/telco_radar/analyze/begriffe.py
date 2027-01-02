"""Feste Begriffe der Analyse, die auch die Seite braucht.

Das Modul importiert weder das LLM noch das Netz, damit `report/` es lesen
darf, ohne über den Analyseweg an `httpx` zu hängen.
"""

from __future__ import annotations

MECHANICS: dict[str, str] = {
    "wechselpraemie": "Wechsel- oder Altgerätprämie",
    "geraetesubvention": "Gerät vergünstigt",
    "preisnachlass": "Preisnachlass auf den Tarif",
    "datenbonus": "mehr Datenvolumen",
    "gebuehrenerlass": "Gebühren erlassen",
    "zugabe": "Gratis-Zugabe",
    "bindungsfrei": "ohne Bindung",
    "zielgruppe": "Zielgruppentarif",
    "sonstiges": "sonstiges",
}

DIGEST_MARKER = "Für diesen Lauf liegt kein Redaktionstext vor."

THEMES = [
    ("ki", "KI & Assistenten"),
    ("entertainment", "Entertainment & Streaming"),
    ("garantie", "Garantie & Service-Versprechen"),
    ("geraete", "Geräte-Programme & Zubehör"),
    ("security", "Security & Betrugsschutz"),
    ("fintech", "Fintech & Payment"),
    ("superapp", "Super-App & Ökosystem"),
    ("cloud", "Cloud & Speicher"),
    ("smarthome", "Smart Home & IoT"),
    ("gaming", "Gaming"),
    ("loyalty", "Loyalty & Perks"),
    ("health", "Health & Wellbeing"),
]
THEME_LABEL = dict(THEMES)
