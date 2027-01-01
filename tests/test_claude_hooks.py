import importlib
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
claude_hooks = importlib.import_module("claude_hooks")


def _bash(befehl):
    return claude_hooks.befehl({"tool_input": {"command": befehl}})


@pytest.mark.parametrize(
    "befehl",
    [
        "git commit --no-verify -m x",
        "git push --no-verify",
        "git push --no-ver",
        'bash -c "git push --no-verify origin main"',
        "git -c core.hooksPath=/dev/null push",
        "git config CORE.HOOKSPATH /tmp",
        "git commit -n -m x",
        "git commit -nm x",
        "git commit -m x -n",
        "git add a && git commit -an",
        'git commit --no-"verify" -m x',
        'git config core.hooks"Path" /dev/null',
        "sh -c 'git commit -n -m x'",
        'bash -c "git commit -nm x"',
        "git -c alias.ci=commit ci -n -m x",
        "chmod -x .githooks/pre-commit",
        "git push origin main --force",
        "git push --force-with-lease",
        "git push origin +main",
        "git push -fu origin main",
        "git add --all",
        "git add -A",
        "git add .",
    ],
)
def test_befehle_die_hooks_umgehen_sind_gesperrt(befehl):
    assert _bash(befehl) is not None


@pytest.mark.parametrize(
    "befehl",
    [
        "git status",
        "git commit -m x",
        "git commit -am x",
        'git commit -m "-n im Text"',
        "git commit -mn",
        "git push origin HEAD:main",
        "grep -n --no-messages x y",
        "grep -rn core.hooksPath scripts/",
        "git commit -m x -- -n",
        "git add scripts/a.py tests/b.py",
        "git -C /tmp/x status",
        "git restore site data",
    ],
)
def test_gewoehnliche_befehle_laufen(befehl):
    assert _bash(befehl) is None


def _datei(tmp_path, zeilen):
    pfad = tmp_path / "gross.py"
    pfad.write_text("x = 1\n" * zeilen, "utf-8")
    return str(pfad)


def test_grosse_datei_ohne_limit_ist_gesperrt(tmp_path):
    pfad = _datei(tmp_path, claude_hooks.GROSS_AB_ZEILEN + 1)
    grund = claude_hooks.datei_lesen({"tool_input": {"file_path": pfad}})
    assert grund.startswith("gross.py hat 801 Zeilen")


def test_grosse_datei_mit_kleinem_limit_ist_frei(tmp_path):
    pfad = _datei(tmp_path, 5000)
    eingabe = {"file_path": pfad, "limit": claude_hooks.GROSS_AB_ZEILEN}
    assert claude_hooks.datei_lesen({"tool_input": eingabe}) is None
    eingabe["limit"] = claude_hooks.GROSS_AB_ZEILEN + 1
    assert claude_hooks.datei_lesen({"tool_input": eingabe}) is not None


def test_binaerdateien_sind_frei(tmp_path):
    bild = tmp_path / "shot.png"
    bild.write_bytes(b"\x89PNG\0" + b"\n" * 5000)
    assert claude_hooks.datei_lesen({"tool_input": {"file_path": str(bild)}}) is None


def test_kleine_und_fehlende_dateien_sind_frei(tmp_path):
    pfad = _datei(tmp_path, claude_hooks.GROSS_AB_ZEILEN)
    assert claude_hooks.datei_lesen({"tool_input": {"file_path": pfad}}) is None
    fehlt = str(tmp_path / "fehlt.py")
    assert claude_hooks.datei_lesen({"tool_input": {"file_path": fehlt}}) is None


def test_unlesbares_ereignis_ist_leer():
    assert claude_hooks.lies_ereignis("kaputt") == {}
    assert claude_hooks.lies_ereignis("[1]") == {}


def test_sitzungsende_und_edit_halten_nie_auf():
    assert claude_hooks.main(["stop"]) == 0
    assert claude_hooks.main(["nach_edit"]) == 0


def test_sitzung_schaltet_keine_git_hooks_ein(tmp_path):
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").touch()
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    vorher = (tmp_path / ".git" / "config").read_text("utf-8")
    assert claude_hooks.sitzung({}, tmp_path) is None
    assert (tmp_path / ".git" / "config").read_text("utf-8") == vorher


def test_sitzung_ohne_venv_nennt_das_scheitern(tmp_path, capsys):
    assert claude_hooks.sitzung({}, tmp_path) is None
    assert "make venv gescheitert" in capsys.readouterr().out
