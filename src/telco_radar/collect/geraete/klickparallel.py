"""Parallellauf-Prüfung der Klick-Erkundung über die GitHub-API.

Die Erkundung ruft dieselben Hosts ab wie ``geraete.yml`` und ``radar.yml``. Zwei Läufe
zugleich hielten zusammen nur den halben Crawl-delay (CLAUDE.md Regel 4). Vor jeder
Seite fragt die Erkundung deshalb eine ``Laufpruefung``: ``None`` heißt frei, sonst
nennt sie den Grund, und der Anbieter ist ``verschoben``. ``GithubLaeufe`` fragt je
Workflow, ob ein Lauf ``queued`` oder ``in_progress`` ist, mit dem ``GITHUB_TOKEN`` des
Workflows (``actions: read``). Ist die API nicht erreichbar, antwortet sie nicht mit 200
oder ist die Antwort unlesbar, ist das ebenso ein Grund: nie still weiter. Das Token
steht in keiner Meldung. Die Erkundung weicht auch dem Klick-Tageslauf (``klick.yml``,
seit 07.10.2026 auf main) aus; der Tageslauf selbst fragt nach ``TAGESLAUF_WORKFLOWS``.

Ein Lauf, der länger als ``WARTET_HOECHSTENS`` nur ``queued`` steht, hängt bei GitHub
und sperrt nichts: Gerätelauf #89 vom 07.10.2026 16:57 stand so über 13 Stunden, ließ
sich weder abbrechen noch löschen und verschob den ersten Klick-Tageslauf ganz. Eine
legitime Wartezeit endet spätestens mit dem längsten Job einer Gruppe (``radar.yml``,
180 min). Das Alter zählt ab ``run_started_at``, dem Beginn des jüngsten Versuchs: ein
neu gestarteter alter Lauf behält ``created_at`` und wartet zu Recht. Übergangen wird
nur, was die Antwort mit lesbarem Zeitpunkt auflistet, jede ``id`` einmal; was sie
nicht auflistet oder ohne lesbaren Zeitpunkt, sperrt weiter; ohne ``uhr`` (die
Einstiege reichen ihre herein) sperrt jeder wartende Lauf. Jeder übergangene Lauf
steht als Warnung im Protokoll.

Eine „läuft“-Antwort gibt einen Shard erst auf, wenn sie belegt ist (Nachtlauf
23.11.2026: zwei Shards verschoben 37 Seiten wegen eines Radarlaufs, der nie lief; die
anderen Shards bekamen von derselben API „frei“). Belegt heißt: die volle Liste führt
den Lauf, er ist jünger als ``LAUF_HOECHSTENS`` (6 h, die GitHub-Grenze eines Jobs), die
Einzelabfrage ``runs/<id>`` nennt ihn nicht ``completed``, und bis zu ``NACHFRAGEN``
Fragen nach je ``NACHFRAGE_PAUSE_S`` bestätigen ihn. Jede Pause rechnet gegen die
Restzeit des Jobs (``rest``, mit ``RESERVE_S``); ohne ``rest`` keine Nachfrage. Das
Protokoll nennt den sperrenden Lauf mit Kennung, Beginn, Zweig und Anlass. Der Filter
ist der Workflow (``workflows/<datei>/runs``); Zweig oder Anlass filtert er nicht, ein
von Hand auf einem anderen Zweig gestarteter Lauf teilt dieselben Hosts und sperrt.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .. import http

WORKFLOWS = {
    "geraete.yml": "Gerätelauf",
    "klick.yml": "Klick-Tageslauf",
    "radar.yml": "Radarlauf",
}
TAGESLAUF_WORKFLOWS = {
    "geraete.yml": "Gerätelauf",
    "klick-erkundung.yml": "Klick-Erkundung",
    "radar.yml": "Radarlauf",
}
ZUSTAENDE = ("queued", "in_progress")
WARTEND = "queued"
WARTET_HOECHSTENS = timedelta(hours=4)
SEITE_WARTEND = 100
LAUF_HOECHSTENS = timedelta(hours=6)
NACHFRAGEN = 2
NACHFRAGE_PAUSE_S = 15.0
RESERVE_S = 60.0
API = "https://api.github.com"
API_FRIST_S = 15.0
GRUND_API = "GitHub-API nicht lesbar"
REPO_VARIABLE = "GITHUB_REPOSITORY"
TOKEN_VARIABLE = "GITHUB_TOKEN"
API_VARIABLE = "GITHUB_API_URL"
ANNAHME = "application/vnd.github+json"

Laufpruefung = Callable[[], str | None]
Holer = Callable[[str, dict[str, str]], tuple[int, str]]
Uhr = Callable[[], datetime]

log = logging.getLogger(__name__)


def hole(url: str, kopf: dict[str, str]) -> tuple[int, str]:
    """Ein GET an die GitHub-API: Status und Text."""
    antwort = http.get(url, headers=kopf, timeout=API_FRIST_S)
    return antwort.status_code, antwort.text


@dataclass(frozen=True)
class GithubLaeufe:
    """Fragt, ob ein Lauf von ``workflows`` ansteht oder läuft; Grund oder ``None``."""

    repo: str
    token: str = field(repr=False)
    api: str = API
    holer: Holer = hole
    workflows: Mapping[str, str] = field(default_factory=lambda: WORKFLOWS)
    uhr: Uhr | None = None
    pause: Callable[[float], None] = time.sleep
    rest: Callable[[], float] | None = None

    def __call__(self) -> str | None:
        """Grund, wenn ein Lauf ansteht oder läuft oder die API nicht lesbar ist.

        Eine „läuft“-Antwort gilt erst, wenn sie belegt ist (``_beleg``) und eine
        Nachfrage nach ``NACHFRAGE_PAUSE_S`` sie bestätigt; höchstens ``NACHFRAGEN``
        Nachfragen, jede nur, wenn die Restzeit des Jobs (``rest``) die Pause samt
        ``RESERVE_S`` trägt. Ohne ``rest`` gibt es keine Nachfrage."""
        kopf = {
            "Authorization": f"Bearer {self.token}",
            "Accept": ANNAHME,
            "User-Agent": http.BOT_UA,
        }
        fragen = 1
        grund, lauf = self._runde(kopf)
        while lauf is not None and fragen <= NACHFRAGEN:
            if not self._zeit_fuer_nachfrage():
                log.warning(
                    "%s: %s - nicht nachgefragt, Restzeit des Jobs zu knapp",
                    grund,
                    lauf,
                )
                return grund
            self.pause(NACHFRAGE_PAUSE_S)
            fragen += 1
            grund, lauf = self._runde(kopf)
        if lauf is not None:
            log.warning("%s: %s - bestätigt nach %d Fragen", grund, lauf, fragen)
        elif fragen > 1 and grund is None:
            log.info("Parallellauf-Prüfung: nach %d Fragen frei", fragen)
        return grund

    def _zeit_fuer_nachfrage(self) -> bool:
        return self.rest is not None and self.rest() >= NACHFRAGE_PAUSE_S + RESERVE_S

    def _runde(self, kopf: dict[str, str]) -> tuple[str | None, str | None]:
        """Eine Runde über alle Workflows: (Grund, Beschreibung des Laufs). Hat ein
        Grund keine Beschreibung (``None``), ist es die unlesbare API: sie wird nie
        nachgefragt, sondern sofort gemeldet."""
        for datei, name in self.workflows.items():
            for zustand in ZUSTAENDE:
                seite = SEITE_WARTEND if zustand == WARTEND else 1
                url = (
                    f"{self.api}/repos/{self.repo}/actions/workflows/{datei}/runs"
                    f"?status={zustand}&per_page={seite}"
                )
                grund = self._frage(url, kopf, datei, zustand)
                if isinstance(grund, str):
                    return grund, None
                if grund > 0:
                    beleg = self._beleg(url, kopf, datei, zustand)
                    if beleg is None:
                        continue
                    if beleg[0] == "api":
                        return beleg[1], None
                    return f"{name} läuft ({datei}, {zustand})", beleg[1]
        return None, None

    def _lies(self, url: str, kopf: dict[str, str], datei: str) -> dict | str:
        """Antwort mit ``total_count`` oder der Grund, warum sie unlesbar ist."""
        try:
            status, text = self.holer(url, kopf)
        except http.HttpFehler as fehler:
            return f"{GRUND_API} ({datei}: {type(fehler).__name__})"
        if status != 200:
            return f"{GRUND_API} ({datei}: HTTP {status})"
        try:
            antwort = json.loads(text)
            int(antwort["total_count"])
        except (ValueError, KeyError, TypeError):
            return f"{GRUND_API} ({datei}: Antwort ohne total_count)"
        return antwort

    def _frage(
        self, url: str, kopf: dict[str, str], datei: str, zustand: str
    ) -> int | str:
        """Zahl der Läufe oder der Grund, warum sie nicht lesbar ist."""
        antwort = self._lies(url, kopf, datei)
        if isinstance(antwort, str):
            return antwort
        anzahl = int(antwort["total_count"])
        if zustand != WARTEND:
            return anzahl
        return anzahl - len(self._haengende(antwort, datei))

    def _beleg(
        self, url: str, kopf: dict[str, str], datei: str, zustand: str
    ) -> tuple[str, str] | None:
        """Belegt die volle Liste den Lauf? ``None``: alle aufgelisteten Läufe sind
        widerlegt (zu alt oder laut Einzelabfrage ``completed``). Sonst ``("lauf",
        Beschreibung)``; ein Lauf, den die Liste nicht auflistet, widerlegt nichts."""
        antwort = self._lies(
            url.rsplit("per_page=", 1)[0] + f"per_page={SEITE_WARTEND}", kopf, datei
        )
        if isinstance(antwort, str):
            return "api", antwort
        gesamt = int(antwort["total_count"])
        aufgelistet: dict[object, dict] = {}
        laeufe = antwort.get("workflow_runs")
        for lauf in laeufe if isinstance(laeufe, list) else []:
            if isinstance(lauf, dict) and lauf.get("id") is not None:
                aufgelistet.setdefault(lauf["id"], lauf)
        haengend = (
            self._haengende(antwort, datei, melden=False) if zustand == WARTEND else {}
        )
        uebrig = [
            lauf
            for kennung, lauf in aufgelistet.items()
            if kennung not in haengend
            and not self._widerlegt(lauf, datei, zustand, kopf)
        ]
        offen = gesamt - len(aufgelistet)
        if not uebrig and offen <= 0:
            return None
        if uebrig:
            return "lauf", _beschreibung(uebrig[0], zustand)
        return "lauf", f"{offen} Lauf ohne Eintrag in der Liste (total_count {gesamt})"

    def _widerlegt(
        self, lauf: dict, datei: str, zustand: str, kopf: dict[str, str]
    ) -> bool:
        """Ist dieser aufgelistete Lauf zu alt oder laut ``runs/<id>`` beendet?"""
        kennung = lauf["id"]
        start = _zeitpunkt(lauf.get("run_started_at"))
        if (
            zustand != WARTEND
            and self.uhr is not None
            and start is not None
            and start < self.uhr() - LAUF_HOECHSTENS
        ):
            log.warning(
                "%s: Lauf %s läuft laut Liste seit %s, länger als %s - gilt nicht",
                datei,
                kennung,
                lauf.get("run_started_at"),
                LAUF_HOECHSTENS,
            )
            return True
        url = f"{self.api}/repos/{self.repo}/actions/runs/{kennung}"
        try:
            status, text = self.holer(url, kopf)
            einzel = json.loads(text) if status == 200 else None
        except (http.HttpFehler, ValueError):
            einzel = None
        if isinstance(einzel, dict) and einzel.get("status") == "completed":
            log.warning(
                "%s: Lauf %s steht in der Liste als %s, die Einzelabfrage nennt ihn "
                "beendet (%s) - gilt nicht",
                datei,
                kennung,
                zustand,
                einzel.get("conclusion"),
            )
            return True
        return False

    def _haengende(
        self, antwort: dict, datei: str, melden: bool = True
    ) -> dict[object, dict]:
        """Aufgelistete Läufe je ``id``, die länger als ``WARTET_HOECHSTENS`` warten."""
        if self.uhr is None:
            return {}
        grenze = self.uhr() - WARTET_HOECHSTENS
        haengend: dict[object, dict] = {}
        laeufe = antwort.get("workflow_runs")
        for lauf in laeufe if isinstance(laeufe, list) else []:
            if not isinstance(lauf, dict) or lauf.get("id") is None:
                continue
            versuch = _zeitpunkt(lauf.get("run_started_at"))
            if versuch is not None and versuch < grenze:
                haengend[lauf["id"]] = lauf
        for kennung, lauf in haengend.items() if melden else ():
            log.warning(
                "%s: Lauf %s wartet seit %s - hängt, sperrt nicht",
                datei,
                kennung,
                lauf.get("run_started_at"),
            )
        return haengend


def _beschreibung(lauf: dict, zustand: str) -> str:
    """Welcher Lauf sperrt: Kennung, Zustand, Beginn, Zweig und Anlass."""
    beginn = lauf.get("run_started_at") or lauf.get("created_at") or "unbekannt"
    return (
        f"Lauf {lauf.get('id')} ({lauf.get('status') or zustand}) seit {beginn}, "
        f"Zweig {lauf.get('head_branch') or 'unbekannt'}, "
        f"Anlass {lauf.get('event') or 'unbekannt'}"
    )


def _zeitpunkt(wert: object) -> datetime | None:
    """Ein Zeitpunkt der API; unlesbar oder ohne Zeitzone ist ``None``."""
    if not isinstance(wert, str):
        return None
    try:
        zeit = datetime.fromisoformat(wert)
    except ValueError:
        return None
    return zeit if zeit.tzinfo is not None else None


def aus_umgebung(
    umgebung: Mapping[str, str],
    workflows: Mapping[str, str] = WORKFLOWS,
    uhr: Uhr | None = None,
    rest: Callable[[], float] | None = None,
) -> Laufpruefung:
    """Die Prüfung aus den Variablen des Workflows; fehlt eine, ist das der Grund."""
    repo = umgebung.get(REPO_VARIABLE, "")
    token = umgebung.get(TOKEN_VARIABLE, "")
    fehlt = [n for n, w in ((REPO_VARIABLE, repo), (TOKEN_VARIABLE, token)) if not w]
    if fehlt:
        grund = f"{GRUND_API} ({', '.join(fehlt)} fehlt)"
        return lambda: grund
    api = umgebung[API_VARIABLE] if umgebung.get(API_VARIABLE) else API
    return GithubLaeufe(repo, token, api, workflows=workflows, uhr=uhr, rest=rest)
