"""Claude-Code-Hooks: sperren gefährliche Git-Befehle und richten ``.venv`` ein.

Aufruf aus ``.claude/settings.json`` als ``claude_hooks.py <hook>`` mit dem Ereignis
als JSON auf stdin. Exit 2 blockiert das Werkzeug, die Begründung steht auf stderr.
Ob der Code stimmt, prüft allein die CI.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]
BLOCKIERT = 2
GROSS_AB_ZEILEN = 800
BINAER_PROBE = 8192
NIE_UEBERSPRINGEN = "--no-verify"
HOOKS_PFAD = re.compile(r"\bgit\b[^;&|\n]*core\.hookspath", re.IGNORECASE)
HOOKS_ORDNER = re.compile(
    r"\b(chmod|rm|mv|ln|cp|truncate|tee)\b[^;&|\n]*\.githooks|>\s*\S*\.githooks"
)
LANGE_OPTION = re.compile(r"(?<![\w-])--no-v[a-z]*")
QUOTING = str.maketrans("", "", "'\"\\")
TRENNER = frozenset({";", "&&", "||", "|", "&"})
GIT_OPTIONEN_MIT_WERT = frozenset({"-c", "-C", "--git-dir", "--work-tree"})
COMMIT_OPTIONEN_MIT_WERT = frozenset("mFcCt")


def befehl(ereignis: dict) -> str | None:
    """PreToolUse Bash: sperrt Befehle, die Git-Hooks abschalten oder überspringen,
    force-pushen oder alles vormerken; auch hinter Quoting und ``sh -c``."""
    text = str(ereignis.get("tool_input", {}).get("command", ""))
    flach = text.translate(QUOTING)
    if HOOKS_PFAD.search(flach):
        return "core.hooksPath ändert nur Antonio von Hand; die Hooks bleiben an."
    if HOOKS_ORDNER.search(flach):
        return "Die Git-Hooks unter .githooks ändert nur Antonio von Hand."
    for treffer in LANGE_OPTION.finditer(flach):
        if NIE_UEBERSPRINGEN.startswith(treffer.group()):
            return f"{NIE_UEBERSPRINGEN} ist gesperrt; mach die Prüfung grün."
    for global_optionen, unterbefehl, argumente in _git_aufrufe(_woerter(text)):
        if any(o.startswith("alias.") for o in global_optionen):
            return "git -c alias.… ist gesperrt; rufe den Git-Befehl direkt."
        if unterbefehl == "commit" and _kurzoption(argumente, "n"):
            return "git commit -n überspringt den pre-commit und ist gesperrt."
        if unterbefehl == "push" and (
            _kurzoption(argumente, "f")
            or any(a.startswith(("--force", "+")) or ":+" in a for a in argumente)
        ):
            return "Force-Push ist gesperrt; erst git pull --rebase origin main."
        if unterbefehl == "add" and (
            _kurzoption(argumente, "A") or {".", "--all"} & set(argumente)
        ):
            return "git add nur mit Dateinamen, nie -A, --all oder ."
    return None


def _woerter(text: str, tiefe: int = 3) -> list[str]:
    try:
        woerter = shlex.split(text, posix=True)
    except ValueError:
        woerter = text.split()
    innen = [w for w in woerter if tiefe and any(z.isspace() for z in w)]
    return woerter + [";"] + [x for w in innen for x in [*_woerter(w, tiefe - 1), ";"]]


def _git_aufrufe(woerter: list[str]) -> list[tuple[list[str], str, list[str]]]:
    aufrufe = []
    for start, wort in enumerate(woerter):
        if wort.rsplit("/", 1)[-1] != "git":
            continue
        teil = []
        for folgend in woerter[start + 1 :]:
            if folgend in TRENNER:
                break
            teil.append(folgend.rstrip(";"))
            if folgend.endswith(";"):
                break
        global_optionen, stelle = [], 0
        while stelle < len(teil) and teil[stelle].startswith("-"):
            if teil[stelle] in GIT_OPTIONEN_MIT_WERT and stelle + 1 < len(teil):
                global_optionen.append(teil[stelle + 1])
                stelle += 1
            stelle += 1
        if stelle < len(teil):
            aufrufe.append((global_optionen, teil[stelle], teil[stelle + 1 :]))
    return aufrufe


def _kurzoption(argumente: list[str], buchstabe: str) -> bool:
    rest = iter(argumente)
    for option in rest:
        if option == "--":
            return False
        if option.startswith("--") or not option.startswith("-"):
            continue
        for stelle, zeichen in enumerate(option[1:], start=2):
            if zeichen == buchstabe:
                return True
            if zeichen in COMMIT_OPTIONEN_MIT_WERT:
                if stelle == len(option):
                    next(rest, None)
                break
    return False


def datei_lesen(ereignis: dict) -> str | None:
    """PreToolUse Read: große Dateien nur mit ``limit`` bis ``GROSS_AB_ZEILEN``."""
    eingabe = ereignis.get("tool_input", {})
    pfad = Path(str(eingabe.get("file_path", "")))
    try:
        inhalt = pfad.read_bytes()
    except OSError:
        return None
    if b"\0" in inhalt[:BINAER_PROBE]:
        return None
    zeilen = inhalt.count(b"\n")
    limit = eingabe.get("limit")
    if zeilen <= GROSS_AB_ZEILEN or (
        isinstance(limit, int) and 0 < limit <= GROSS_AB_ZEILEN
    ):
        return None
    return (
        f"{pfad.name} hat {zeilen} Zeilen: lies mit offset und limit "
        f"(höchstens {GROSS_AB_ZEILEN}) oder suche mit grep."
    )


def sitzung(ereignis: dict, wurzel: Path = WURZEL) -> str | None:
    """SessionStart: legt ``.venv`` nach ``.python-version`` an, wenn sie fehlt."""
    if (wurzel / ".venv" / "bin" / "python").exists():
        return None
    lauf = subprocess.run(["make", "venv"], cwd=wurzel, capture_output=True, text=True)
    if lauf.returncode == 0:
        print("Telco Radar: make venv fertig")
        return None
    letzte = "".join((lauf.stdout + lauf.stderr).strip().splitlines()[-1:])
    print(f"Telco Radar: make venv gescheitert ({letzte}{_python_fehlt(wurzel)})")
    return None


def _python_fehlt(wurzel: Path) -> str:
    """Gibt den Installationshinweis, wenn das Python aus ``.python-version`` fehlt."""
    try:
        version = (wurzel / ".python-version").read_text("utf-8").strip()
    except OSError:
        return ""
    if not version or shutil.which(f"python{version}"):
        return ""
    return f"; python{version} fehlt, auf dem Mac: brew install python@{version}"


OHNE_WIRKUNG = frozenset({"nach_edit", "stop"})
"""Hooks der gelöschten Prüfleiter; ``.claude/settings.json`` ruft sie noch."""

HOOK: dict[str, Callable[[dict], str | None]] = {
    "befehl": befehl,
    "datei_lesen": datei_lesen,
    "sitzung": sitzung,
}


def lies_ereignis(roh: str) -> dict:
    """Gibt das Ereignis aus stdin; ein unlesbares Ereignis ist leer."""
    try:
        ereignis = json.loads(roh or "{}")
    except ValueError:
        return {}
    return ereignis if isinstance(ereignis, dict) else {}


def main(argv: list[str]) -> int:
    """Führt den Hook ``argv[0]`` aus; Exit 2 mit Grund auf stderr blockiert."""
    if len(argv) == 1 and argv[0] in OHNE_WIRKUNG:
        return 0
    if len(argv) != 1 or argv[0] not in HOOK:
        print(f"Aufruf: claude_hooks.py {{{','.join(HOOK)}}}", file=sys.stderr)
        return 1
    grund = HOOK[argv[0]](lies_ereignis(sys.stdin.read()))
    if grund is None:
        return 0
    print(grund, file=sys.stderr)
    return BLOCKIERT


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
