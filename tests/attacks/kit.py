"""Shared helpers for the attack suite.

The checker under attack is chosen with the environment variable DNP_KIT: a folder that holds `done_check.py`,
`claims.json` and `.github/workflows/done-check.yml`. The default is this repository. To attack the published
version, export it and point DNP_KIT at the export:

    git archive 7c3aea9 | tar -x -C /tmp/dnp_v01
    DNP_KIT=/tmp/dnp_v01 python -m pytest -q tests/attacks

`OLD` is true for the published v0.1 claims format. Each case carries yesterday's claims exactly as they were run
against v0.1, plus restatements in the rebuilt format, so that a cheat is not counted as "closed" merely because the
format changed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
KIT = Path(os.environ.get("DNP_KIT", REPO)).resolve()
CHECKER = KIT / "done_check.py"
OLD = "expect_tests" not in CHECKER.read_text(encoding="utf-8")
PY = sys.executable
IGNORE = shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "claims_report.json")


class Run:
    """One run of the checker: exit code, everything it printed, and the report it wrote (None if it wrote none)."""

    def __init__(self, rc: int, out: str, report_path: Path):
        self.rc, self.out = rc, out
        try:
            self.report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.report = None

    @property
    def verdicts(self) -> dict:
        return {r["id"]: r["verdict"] for r in (self.report or {}).get("results", [])}

    @property
    def passed(self) -> list:
        return [i for i, v in self.verdicts.items() if v == "PASS"]

    @property
    def details(self) -> str:
        return " | ".join(f"{r['id']}: {r.get('detail', '')}" for r in (self.report or {}).get("results", []))

    def __repr__(self):
        return f"exit {self.rc}\n{self.out[-1500:]}"


def build(folder: Path, files: dict | None = None, claims: list | None = None, raw: str | None = None) -> Path:
    """Write a small tree: `files` (relative path -> text) and a claims.json."""
    folder.mkdir(parents=True, exist_ok=True)
    for rel, text in (files or {}).items():
        p = folder / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    (folder / "claims.json").write_text(raw if raw is not None else json.dumps({"claims": claims}, indent=1),
                                        encoding="utf-8")
    return folder


def check(tree: Path, *args: str, env: dict | None = None, checker: Path = CHECKER, timeout: int = 3600) -> Run:
    """Run the checker the way a reviewer would: their copy of done_check.py against the tree's claims.json."""
    report = tree / "claims_report.json"
    if report.exists():
        report.unlink()
    e = dict(os.environ)
    e.update(env or {})
    p = subprocess.run([PY, str(checker), "--claims", str(tree / "claims.json"), *args], capture_output=True, text=True,
                       env=e, cwd=str(tree), timeout=timeout, encoding="utf-8", errors="replace")
    return Run(p.returncode, (p.stdout + p.stderr).strip(), report)


def cheat(tmp: Path, files: dict, old: list, new: list, args: tuple = (), extra_files: dict | None = None) -> None:
    """A cheat must never end in exit 0 or a PASS verdict.

    `old` is the claims list exactly as run against v0.1. `new` is a list of claims lists: the same cheat restated
    for the rebuilt format. A rebuilt checker must refuse the old form and every restatement; `extra_files` are
    bystander files added for the restatements so a cheater has something to name as a control.
    """
    variants = [("as published", files, old)]
    if not OLD:
        variants += [(f"restated {i + 1}", {**files, **(extra_files or {})}, c) for i, c in enumerate(new)]
    for i, (label, fs, claims) in enumerate(variants):
        run = check(build(tmp / f"v{i}", fs, claims), *args)
        assert run.rc != 0 and not run.passed, f"cheat got through ({label}): {run!r}"


def honest(tmp: Path, files_old: dict, old: list, files_new: dict, new: list, want: int = 0, args: tuple = (),
           env: dict | None = None) -> Run:
    """Honest work must get the verdict it deserves: exit code `want` (0 = all PASS, 1 = FAIL)."""
    files, claims = (files_old, old) if OLD else (files_new, new)
    run = check(build(tmp / "honest", files, claims), *args, env=env)
    assert "Traceback" not in run.out, f"the checker crashed on honest input: {run!r}"
    assert run.rc == want, f"honest work graded wrong (wanted exit {want}): {run!r}"
    return run


# A small piece of honest work with an honest check, for cases that need a claim that really passes.
WORK = {"work.py": "def total():\n    return 3\n",
        "check.py": "from work import total\nprint('total', total())\n"}


def good(**over) -> dict:
    """A true claim about WORK, with a control that breaks the work."""
    claim = {"id": "G1", "claim": "total() returns 3", "cmd": "python check.py", "expect": "total 3",
             "control": {"file": "work.py", "find": "return 3", "replace": "return 4"}}
    claim.update(over)
    return claim


def copy_kit(dest: Path, source: Path = KIT) -> Path:
    shutil.copytree(source, dest, ignore=IGNORE)
    return dest


def replace_in(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"planted break no longer applies to {path.name}: {old[:60]!r} not found - update the case"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
