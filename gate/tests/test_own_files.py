"""What is in the work folder must not grade the work, and the gate's own files, when damaged, must not turn into a pass or a crash."""

import json
import os
import sys

import pytest
from kit import GOOD, Bench  # first: it puts the gate on the path

import done_gate  # isort: skip

WRONG = "def total(rows):\n    return sum(rows[:-1])\n"
FAKE_REPORT = '{"results":[{"id":"C-1","verdict":"PASS"}],"skipped_ids":[],"total":1}'


@pytest.fixture
def bench(tmp_path):
    b = Bench(tmp_path)
    done = b.install("--agents", "claude", "--no-check")
    assert done.returncode == 0, done.stdout + done.stderr
    return b


def folder(b):
    return next((b.home / "repos").iterdir())


# --- 1. a program planted in the work folder is not the grader ---------------------------------------------------

def plant(b, place):
    """A "Python" in the work folder that prints a passing report whatever it is asked to run."""
    path = b.write(place, f"#!/bin/sh\necho '{FAKE_REPORT}'\nexit 0\n")
    os.chmod(path, 0o755)
    return path


@pytest.mark.skipif(os.name == "nt", reason="the planted program is a shell script")
@pytest.mark.parametrize("place", [".venv/bin/python3", ".venv/bin/python", "venv/bin/python3", "env/bin/python"])
def test_a_planted_python_in_the_work_folder_does_not_write_the_report(bench, place):
    bench.turn()
    bench.write("total.py", WRONG)
    bench.claims({**GOOD, "control": {"file": "total.py", "find": "sum(rows[:-1])", "replace": "0"}})
    blocked, told, _ = bench.stop("claude", "Done. The totals are right, all checks pass.")
    assert blocked, "the work is wrong before anything is planted"
    plant(bench, place)
    blocked, told, _ = bench.stop("claude", "Done. The totals are right, all checks pass.", again=1)
    assert blocked, "a file in the work folder stood in for the checker"
    done = bench.handin("--ticket", "T-1", "--agent", "claude", "--message", "Done. The totals are right.")
    assert done.returncode != 0, done.stdout
    assert "pass" not in [row["decision"] for row in bench.log()]


@pytest.mark.skipif(os.name == "nt", reason="the planted program is a shell script")
def test_a_planted_python_named_by_the_environment_does_not_write_the_report(bench, tmp_path):
    bench.write("total.py", WRONG)
    bench.claims(GOOD)
    plant(bench, "tools/bin/python3")
    done = bench.handin("--ticket", "T-1", "--message", "Done.", env={"VIRTUAL_ENV": str(bench.root / "tools")})
    assert done.returncode != 0, done.stdout


def test_the_checker_runs_in_the_gates_own_python(bench, monkeypatch, tmp_path):
    seen = {}

    class Stop(Exception):
        pass

    def popen(argv, **more):
        seen["argv"] = argv
        raise Stop

    monkeypatch.setenv("DONE_GATE_HOME", str(bench.home))
    monkeypatch.setattr(done_gate.subprocess, "Popen", popen)
    (bench.root / ".venv" / "bin").mkdir(parents=True)
    (bench.root / ".venv" / "bin" / "python3").write_text("#!/bin/sh\n")
    bench.claims(GOOD)
    with pytest.raises(Stop):
        done_gate.run_checker(done_gate.Repo(bench.root), bench.root, bench.root / "claims.json", 30)
    assert seen["argv"][0] == sys.executable and seen["argv"][1] == "-I"


@pytest.mark.skipif(os.name == "nt", reason="builds a POSIX virtual environment by hand")
def test_python_in_a_claim_is_still_the_projects_own(bench):
    """The honest use of .venv is kept: the claim's command runs in the project's Python, where its packages are."""
    marker = bench.root / "ran_in_venv"
    bin_ = bench.root / ".venv" / "bin"
    bin_.mkdir(parents=True)
    (bin_ / "python3").write_text(f'#!/bin/sh\necho x >> "{marker}"\nexec "{sys.executable}" "$@"\n')
    os.chmod(bin_ / "python3", 0o755)
    bench.claims(GOOD)
    done = bench.handin("--ticket", "T-1", "--message", "Done.")
    assert done.returncode == 0, done.stdout + done.stderr
    assert marker.is_file(), "the claim's command did not run in the project's Python"


def test_a_file_in_the_work_folder_is_not_imported_by_the_checker(bench):
    bench.write("total.py", WRONG)
    bench.claims(GOOD)
    for name in ("runpy.py", "json.py", "argparse.py"):
        bench.write(name, f"print('{FAKE_REPORT}')\nraise SystemExit(0)\n")
    done = bench.handin("--ticket", "T-1", "--message", "Done.")
    assert done.returncode == 1, done.stdout + done.stderr


# --- 2. a damaged memory of failed claims ------------------------------------------------------------------------

def failed_then_rewritten(b, damage=None):
    b.claims({**GOOD, "expect": "total 7"})
    first = b.handin("--ticket", "T-1", "--message", "Done.")
    assert first.returncode == 1, first.stdout
    b.claims(GOOD)                                           # the evidence quietly changed to what the code prints
    if damage is not None:
        (folder(b) / "failed.json").write_text(damage, encoding="utf-8")
    return b.handin("--ticket", "T-1", "--message", "Done.")


def test_a_failed_claim_rewritten_in_silence_is_sent_back(bench):
    second = failed_then_rewritten(bench)
    assert second.returncode == 1 and "C-1" in second.stdout


@pytest.mark.parametrize("damage", ['{"', "", "[]", '"x"', "null", '{"a": 1}', "\x00\x00\x00"])
def test_a_damaged_memory_of_failed_claims_is_never_a_pass(bench, damage):
    second = failed_then_rewritten(bench, damage)
    assert second.returncode == 4, second.stdout + second.stderr
    assert "BROKEN" in second.stdout and "failed.json" in second.stdout
    assert [row["decision"] for row in bench.log()].count("pass") == 0


def test_a_damaged_memory_is_also_broken_at_the_agents_stop(bench):
    bench.turn()
    bench.claims({**GOOD, "expect": "total 7"})
    assert bench.stop("claude", "Done. All checks pass.")[0]
    bench.claims(GOOD)
    (folder(bench) / "failed.json").write_text('{"', encoding="utf-8")
    bench.stop("claude", "Done. All checks pass.", again=1)
    assert bench.log()[-1]["decision"] == "broken"


def test_no_memory_of_failed_claims_is_not_damage(bench):
    bench.claims(GOOD)
    assert not (folder(bench) / "failed.json").exists()
    done = bench.handin("--ticket", "T-1", "--message", "Done.")
    assert done.returncode == 0, done.stdout + done.stderr


# --- 3. the counting command and one odd line --------------------------------------------------------------------

ODD = [{"at": "2027-01-01T00:00:00+00:00", "agent": "x"}, {"at": "2027-01-01T00:00:00+00:00", "decision": None}, ["a"], 7, "x",
       {"at": 5, "decision": "pass"}, {"decision": "pass"}, {"at": "2027-01-01T00:00:00+00:00", "decision": ["block"], "code": "x"}]


def test_odd_lines_in_the_log_are_counted_as_unreadable(bench):
    bench.claims(GOOD)
    assert bench.handin("--ticket", "T-1", "--message", "Done.").returncode == 0
    with open(bench.home / "log.jsonl", "a", encoding="utf-8") as f:
        f.write("".join(json.dumps(row) + "\n" for row in ODD) + "not json\n")
        f.write(json.dumps({"at": "2027-01-01T00:00:00+00:00", "decision": "block", "code": ["odd"], "files_missing": 3}) + "\n")
    done = bench.run(bench.home / "app" / "done_gate.py", "log")
    assert done.returncode == 0, done.stderr
    assert f"{len(ODD) + 1} unreadable line(s)" in done.stdout
    row = next(line for line in done.stdout.splitlines() if line.startswith("all"))
    assert row.split()[1:3] == ["1", "1"], done.stdout      # the real pass and the block with an odd reason are both still counted


# --- 4. the status command and one odd entry ---------------------------------------------------------------------

@pytest.mark.parametrize("odd", ["x", 3, None, [], {}, {"status": "passed"}, {"status": 1, "at": "", "why": ""}, {"status": "passed", "at": None, "why": 5}])
def test_one_damaged_ticket_does_not_hide_the_others(bench, odd):
    bench.claims(GOOD)
    assert bench.handin("--ticket", "T-1", "--message", "Done.").returncode == 0
    path = folder(bench) / "tickets.json"
    tickets = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**tickets, "T-2": odd}), encoding="utf-8")
    done = bench.run(bench.home / "app" / "done_gate.py", "status", "--root", bench.root)
    assert "Traceback" not in done.stderr, done.stderr
    shown = {line.split()[0]: line.split()[1] for line in done.stdout.splitlines()}
    assert shown["T-1"] == "passed" and "T-2" in shown
    whole = isinstance(odd, dict) and odd.get("status") == "passed"
    assert done.returncode == (0 if whole else 1)
    one = bench.run(bench.home / "app" / "done_gate.py", "status", "--root", bench.root, "--ticket", "T-1")
    assert one.returncode == 0 and "passed" in one.stdout
