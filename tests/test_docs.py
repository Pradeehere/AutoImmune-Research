"""The documents people follow today name only commands, options, files and headings that exist.
Records of earlier phases are not checked: they describe the code of their time."""
import argparse
import re
from functools import lru_cache
from pathlib import Path

import pytest

from pipeline import __main__ as cli
from pipeline import admin
from tools import platform_ctl

ROOT = Path(__file__).resolve().parents[1]
CURRENT = sorted([ROOT / "README.md", ROOT / "SUBMISSION.md", ROOT / "docs" / "DEMO.md", ROOT / "docs" / "RUNBOOK.md",
                  ROOT / "docs" / "final_upgrade" / "LOCAL_PLATFORM.md", *(ROOT / "docs" / "upgrade").glob("*.md"),
                  *(ROOT / "experiments").glob("*/README.md")])
LINK = re.compile(r"\]\(([^)\s]+)\)")
COMMAND = re.compile(r"(?:python(?:\.exe)?|platform\.ps1)\s+(?:-m\s+pipeline\b|-m\s+tools\.\w+|tools[\\/]\w+\.py|[a-z])[^\n`|]*"
                     r"|\badmin [a-z]+-[a-z]+[^\n`|]*")
FENCE = re.compile(r"^\s*(```|~~~).*?^\s*\1\s*$", re.M | re.S)


class _Built(Exception):
    pass


def _parser(main, argv, monkeypatch) -> argparse.ArgumentParser:
    """The parser `main` builds, caught before it reads anything: no command runs."""
    def stop(self, *_args, **_kwargs):
        raise _Built(self)
    with monkeypatch.context() as patch:
        patch.setattr(argparse.ArgumentParser, "parse_args", stop)
        with pytest.raises(_Built) as caught:
            main(argv)
    return caught.value.args[0]


def _wrong(parser: argparse.ArgumentParser, words: list[str]) -> list[str]:
    """What in `words` (a command and its options) the parser does not know."""
    subs = next(a.choices for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    if not words or words[0].startswith(("-", "<", "[")):
        return []
    if words[0] not in subs:
        return [f"unknown command {words[0]}"]
    known = {o for p in (parser, subs[words[0]]) for a in p._actions for o in a.option_strings}
    used = {w.split("=")[0] for w in words[1:] if re.fullmatch(r"--[a-z][a-z-]*(=.*)?", w)}
    return [f"{words[0]} has no option {o}" for o in sorted(used - known)]


def problems(text: str, parsers: dict) -> list[str]:
    found = []
    for command in COMMAND.findall(re.sub(r"`\s*\r?\n\s*", " ", text)):         # PowerShell continues a line with a backtick
        words = [w.strip("[](),.;:'\"*") for w in re.split(r"\s#|\s\|", command)[0].split()]
        if words[0] == "admin":
            found += _wrong(parsers["admin"], words[1:])
        elif words[0].endswith("platform.ps1"):
            found += _wrong(parsers["platform"], words[1:])
        elif words[1:3] == ["-m", "pipeline"]:
            found += _wrong(parsers["admin"], words[4:]) if words[3:4] == ["admin"] else _wrong(parsers["pipeline"], words[3:])
        else:
            name = words[2] if words[1] == "-m" else words[1]
            if not name.startswith(("tools.", "tools/", "tools\\")):
                continue
            tool = ROOT / "tools" / (re.split(r"[./\\]", name)[1] + ".py")
            if not tool.is_file():
                found.append(f"{name} does not exist")
                continue
            source = tool.read_text(encoding="utf-8")
            found += [f"{name} has no option {w}" for w in words[2:] if re.fullmatch(r"--[a-z][a-z-]*", w) and f'"{w}"' not in source]
    return found


@pytest.fixture
def parsers(monkeypatch) -> dict:
    return {"pipeline": _parser(cli.main, [], monkeypatch), "admin": _parser(admin.main, [], monkeypatch),
            "platform": platform_ctl.parser()}


@pytest.mark.parametrize("path", CURRENT, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_command_in_a_current_document_exists(path, parsers):
    assert problems(path.read_text(encoding="utf-8"), parsers) == []


def test_a_command_that_does_not_exist_is_noticed(parsers):
    text = ("`.\\platform.ps1 admin token create`, `python tools\\warm_m2.py`, `python -m pipeline approve --run-id x`, "
            "`python -m pipeline run --fault F06 --fast`, `admin token-destroy x`, `python tools/oracle.py --publish`\n")
    assert problems(text, parsers) == ["unknown command admin", "tools\\warm_m2.py does not exist", "unknown command approve",
                                       "run has no option --fast", "unknown command token-destroy",
                                       "tools/oracle.py has no option --publish"]
    assert problems("`python -m pipeline run --fault F06 --diag-mode rule`, `.\\platform.ps1 setup --demo`", parsers) == []


@lru_cache
def _anchors(path: Path) -> set[str]:
    """The names GitHub gives the headings of a document."""
    seen: dict[str, int] = {}
    names = set()
    for heading in re.findall(r"^#{1,6}\s+(.+?)\s*#*\s*$", FENCE.sub("", path.read_text(encoding="utf-8")), re.M):
        plain = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", heading).lower()
        slug = re.sub(r"[^\w\- ]", "", plain).replace(" ", "-")
        names.add(slug if slug not in seen else f"{slug}-{seen[slug]}")
        seen[slug] = seen.get(slug, 0) + 1
    return names


@pytest.mark.parametrize("path", [*CURRENT, *sorted((ROOT / "docs" / "production").glob("*.md")), ROOT / "docs" / "TRACEABILITY.md"],
                         ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_link_in_a_current_document_leads_somewhere(path):
    broken = []
    for link in LINK.findall(FENCE.sub("", path.read_text(encoding="utf-8"))):
        if re.match(r"[a-z]+:", link):                                          # another site, or file:/// of the first computer
            continue
        name, _, anchor = link.partition("#")
        target = (path.parent / name).resolve() if name else path
        if not target.exists() or (anchor and target.suffix == ".md" and anchor not in _anchors(target)):
            broken.append(link)
    assert broken == []
