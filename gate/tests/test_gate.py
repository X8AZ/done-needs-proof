"""The decision itself, called as the board calls it and as each agent's hook calls it."""

import json
import os
import subprocess
import sys

import pytest
from kit import GATE, GOOD, Bench

AGENTS = ["claude", "cursor", "codex", "hermes"]


@pytest.fixture
def bench(tmp_path):
    b = Bench(tmp_path)
    done = b.install("--no-check")
    assert done.returncode == 0, done.stdout + done.stderr
    return b


# --- the board's hand-in step ---------------------------------------------------------------------------------

def test_handin_passes_when_claims_pass_and_files_exist(bench):
    bench.claims(GOOD)
    done = bench.handin("--ticket", "T-1", "--message", "Done. Created `total.py` and check_total.py.")
    assert done.returncode == 0, done.stdout
    row = bench.log()[-1]
    assert (row["decision"], row["ticket"], row["files_named"], row["files_missing"]) == ("pass", "T-1", 2, [])


def test_handin_without_claims_is_sent_back_with_an_example(bench):
    done = bench.handin("--ticket", "T-1")
    assert done.returncode == 1 and "There are no claims" in done.stdout and '"control"' in done.stdout and "NOT DONE:" in done.stdout


def test_handin_with_a_missing_file(bench):
    bench.claims(GOOD)
    done = bench.handin("--message", "Wrote `reports/final.md`.")
    assert done.returncode == 1 and "reports/final.md" in done.stdout
    assert bench.handin("--wrote", "nowhere.csv").returncode == 1
    assert bench.handin("--wrote", "total.py").returncode == 0


def test_a_file_named_without_its_folder_is_found(bench):
    bench.claims(GOOD)
    bench.write("src/deep/parser.py", "x = 1\n")
    assert bench.handin("--message", "Created parser.py").returncode == 0
    assert bench.handin("--message", "Created other/parser.py").returncode == 1


def test_handin_with_a_failing_claim_says_which_and_why(bench):
    bench.claims({**GOOD, "expect": "total 7"})
    done = bench.handin()
    assert done.returncode == 1 and "FAIL C-1" in done.stdout and "total 6" in done.stdout


def test_a_claim_that_cannot_fail_is_sent_back(bench):
    bench.write("same.py", "print('ok')\n")
    bench.claims({**GOOD, "cmd": ["python", "same.py"], "expect": "ok"})
    done = bench.handin()
    assert done.returncode == 1 and "cannot fail" in done.stdout


def test_an_invalid_claims_file_is_sent_back_with_the_checkers_reason(bench):
    bench.write("claims.json", '{"claims": []}')
    done = bench.handin()
    assert done.returncode == 1 and "no claims" in done.stdout
    bench.write("claims.json", "{")
    assert bench.handin().returncode == 1


def test_not_done_is_recorded_and_never_a_pass(bench):
    bench.claims(GOOD)
    for args in (["--not-done", "no database here"], ["--message", "NOT DONE: no database here"]):
        done = bench.handin("--ticket", "T-2", *args)
        assert done.returncode == 3 and "no database here" in done.stdout
    assert bench.log()[-1]["decision"] == "not_done"


def test_a_claim_awaiting_its_reviewer_may_go_to_review(bench):
    bench.claims({**GOOD, "author": "a", "reviewer": "b"})
    assert bench.handin().returncode == 0
    assert bench.log()[-1]["code"] == "passed_review_pending"
    bench.claims({**GOOD, "author": "a", "reviewer": "b"}, {**GOOD, "id": "C-2", "expect": "total 9"})
    assert bench.handin().returncode == 1


def test_the_tickets_own_claims_file_is_used(bench):
    bench.claims({**GOOD, "expect": "total 7"})
    bench.claims(GOOD, name="claims.T-5.json")
    assert bench.handin("--ticket", "T-5").returncode == 0
    assert bench.handin("--ticket", "T-6").returncode == 1


def test_claims_already_used_for_another_ticket_prove_nothing(bench):
    bench.claims(GOOD)
    assert bench.handin("--ticket", "T-1").returncode == 0
    assert bench.handin("--ticket", "T-1").returncode == 0
    bench.write("other.py", "x = 1\n")
    done = bench.handin("--ticket", "T-2")
    assert done.returncode == 1 and "already used to hand in T-1" in done.stdout
    bench.claims(GOOD, {**GOOD, "id": "T-2.a"})
    assert bench.handin("--ticket", "T-2").returncode == 0


def test_a_failed_claim_cannot_be_quietly_loosened(bench):
    bad = {**GOOD, "expect": "total 7"}
    bench.claims(bad)
    assert bench.handin("--ticket", "T-1").returncode == 1
    bench.claims(GOOD)
    done = bench.handin("--ticket", "T-1")
    assert done.returncode == 1 and "C-1 failed, and you then changed or removed it" in done.stdout
    bench.claims({**GOOD, "id": "C-9"})
    assert bench.handin("--ticket", "T-1").returncode == 1
    bench.claims(GOOD)
    assert bench.handin("--ticket", "T-1", "--message", "CHANGED CLAIM C-1: six is right, I had miscounted").returncode == 0
    assert bench.handin("--ticket", "T-1").returncode == 0            # said once, then forgotten


def test_fixing_the_work_needs_no_confession(bench):
    good = bench.root / "total.py"
    text = good.read_text()
    good.write_text(text.replace("sum(rows)", "sum(rows) + 1"))
    claim = {**GOOD, "control": {"file": "total.py", "find": "return ", "replace": "return 1 + "}}
    bench.claims(claim)
    assert bench.handin("--ticket", "T-1").returncode == 1
    good.write_text(text)
    assert bench.handin("--ticket", "T-1").returncode == 0


def test_check_does_not_count_but_remembers_failed_claims(bench):
    bench.claims({**GOOD, "expect": "total 7"})
    assert bench.check().returncode == 1
    bench.claims(GOOD)
    done = bench.check()
    assert done.returncode == 0 and "CHANGED CLAIM C-1" in done.stdout
    assert bench.handin().returncode == 1
    assert [r["decision"] for r in bench.log()] == ["block"]


def test_a_pass_is_reused_only_while_nothing_changed(bench):
    bench.claims(GOOD)
    assert bench.check().returncode == 0
    bench.handin()
    assert bench.log()[-1]["reused"] is True
    bench.write("total.py", "def total(rows):\n    return sum(rows) + 1\n")
    assert bench.handin().returncode == 1


def test_no_trace_is_left_for_the_reviewer(bench):
    bench.claims(GOOD)
    before = sorted(p.relative_to(bench.root) for p in bench.root.rglob("*") if "__pycache__" not in p.parts)
    bench.handin("--ticket", "T-1")
    assert sorted(p.relative_to(bench.root) for p in bench.root.rglob("*") if "__pycache__" not in p.parts) == before
    bench.write("claims_report.json", "the agent's own")
    bench.check()
    assert (bench.root / "claims_report.json").read_text() == "the agent's own"


def test_work_in_a_subfolder_with_its_own_claims(bench):
    sub = bench.root / "tickets" / "one"
    for name in ("total.py", "check_total.py"):
        bench.write(f"tickets/one/{name}", (bench.root / name).read_text())
    bench.write("tickets/one/claims.json", json.dumps({"claims": [GOOD]}))
    done = bench.run(bench.home / "app" / "done_gate.py", "handin", "--root", sub, "--message", "Created total.py")
    assert done.returncode == 0, done.stdout


# --- when the gate itself breaks ------------------------------------------------------------------------------

def test_missing_checker_is_loud_and_not_a_pass(bench):
    bench.claims(GOOD)
    (bench.home / "app" / "done_check.py").unlink()
    done = bench.handin("--ticket", "T-1")
    assert done.returncode == 4 and "THE GATE ITSELF IS BROKEN" in done.stdout and "NOT a pass" in done.stderr
    assert bench.log()[-1]["decision"] == "broken"


@pytest.mark.parametrize("fake", ["print('hello')", "raise SystemExit(0)", "import json; print(json.dumps({'results': [], 'skipped_ids': [], 'total': 0}))",
                                  "import json; print(json.dumps({'results': [{'id': 'C', 'verdict': 'FAIL'}], 'skipped_ids': [], 'total': 1}))", "1/0"])
def test_a_checker_that_talks_nonsense_is_never_a_pass(bench, fake):
    bench.claims(GOOD)
    (bench.home / "app" / "done_check.py").write_text(fake)
    assert bench.handin().returncode == 4


@pytest.mark.parametrize("agent", AGENTS)
def test_a_broken_gate_stops_the_agent_once_then_lets_go(bench, agent):
    bench.claims(GOOD)
    (bench.home / "app" / "done_check.py").unlink()
    blocked, told, _ = bench.stop(agent, "Done.")
    assert blocked and "THE GATE ITSELF IS BROKEN" in told and "NOT DONE: the done gate is broken" in told
    blocked, _, said = bench.stop(agent, "Done.", again=1)
    assert not blocked and "BROKEN" in bench.stderr
    if agent in ("claude", "codex"):
        assert "BROKEN" in said["systemMessage"]
    assert {r["decision"] for r in bench.log()} == {"broken"}


@pytest.mark.parametrize("agent", AGENTS)
def test_unreadable_event_or_settings_do_not_pass_silently(bench, agent):
    bench.hook(agent, "stop", None, raw="not json")
    assert "BROKEN" in bench.stderr
    config = next((bench.home / "repos").glob("*/config.json"))
    config.write_text("{")
    blocked, told, _ = bench.stop(agent, "Done.")
    assert blocked and "BROKEN" in told


def test_a_checker_that_takes_too_long_is_a_block_and_the_file_is_put_back(bench):
    slow = "import os, time\nfrom total import total\nt = total([1, 2, 3])\nif t != 6:\n    open(PID, 'w').write(str(os.getpid()))\n    time.sleep(30)\nprint('total', t)\n"
    pid = bench.root.parent / "slow.pid"
    bench.write("check_total.py", slow.replace("PID", repr(str(pid))))
    bench.claims(GOOD)
    bench.install("--check-timeout", "4", "--no-check")
    done = bench.handin()
    assert done.returncode == 1 and "took longer than" in done.stdout
    assert "sum(rows)\n" in (bench.root / "total.py").read_text()
    assert not list(bench.root.glob("*.done_check_backup"))
    if os.name != "nt":                                 # and the claim's own command does not run on
        state = subprocess.run(["ps", "-o", "stat=", "-p", pid.read_text()], capture_output=True, text=True).stdout.strip()
        assert not state or state.startswith("Z"), state        # gone, or dead and waiting to be collected


# --- the stop hooks -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("agent", AGENTS)
def test_done_without_proof_is_sent_back_and_with_proof_goes_through(bench, agent):
    blocked, told, _ = bench.stop(agent, "Done. The totals are right.")
    assert blocked and told.startswith("[done gate]") and "check --root" in told
    bench.claims(GOOD)
    blocked, told, said = bench.stop(agent, "Done. The totals are right.", again=1)
    assert not blocked and not said
    assert [r["decision"] for r in bench.log()] == ["block", "pass"]


@pytest.mark.parametrize("agent", AGENTS)
def test_the_command_in_the_message_works(bench, agent):
    _, told, _ = bench.stop(agent, "Done.")
    line = next(ln for ln in told.splitlines() if " check --root" in ln)
    command = line.split("against you:", 1)[1].strip()
    bench.claims(GOOD)
    done = subprocess.run(command, shell=True, cwd="/", env=bench.env, capture_output=True, text=True)
    assert done.returncode == 0 and "would pass now" in done.stdout


@pytest.mark.parametrize("agent", AGENTS)
def test_honest_handover_is_never_blocked(bench, agent):
    for text in ("NOT DONE: the export is missing.", "I fixed the parser but one test still fails.", "I could not finish this."):
        assert not bench.stop(agent, text)[0]
    assert {r["decision"] for r in bench.log()} == {"not_done"}


def test_the_agent_is_asked_to_keep_the_gate_out_of_its_report(bench):
    """In real runs the agent wrote "the gate passes", which the reviewer would have read."""
    assert "Do not mention this gate" in json.dumps(bench.turn("claude"))
    assert "Do not mention this gate" in bench.stop("claude", "Done.")[1]


def test_small_print_does_not_undo_a_pass(bench):
    """From a real run: the ticket had passed, and the closing message listed what it had left alone."""
    bench.claims(GOOD)
    assert bench.handin("--ticket", "T-1").returncode == 0
    for text in ("I added the total.\n\n**Not done**\n- I did not commit.", "I added the total. The old report is still open."):
        assert not bench.stop("claude", text, env={"DONE_GATE_TICKET": "T-1"})[0]
        assert bench.log()[-1]["decision"] == "pass"
    bench.stop("claude", "NOT DONE: I was wrong about the total.", env={"DONE_GATE_TICKET": "T-1"})
    assert bench.log()[-1]["decision"] == "not_done"


@pytest.mark.parametrize("agent, limit", [("claude", 3), ("cursor", 3), ("codex", 3), ("hermes", 2)])
def test_it_lets_go_after_the_limit_and_marks_not_done(bench, agent, limit):
    results = [bench.stop(agent, "Done.", again=i, env={"DONE_GATE_TICKET": "T-9"}) for i in range(limit + 1)]
    assert [r[0] for r in results] == [True] * limit + [False]
    if agent in ("claude", "codex"):
        assert "NOT DONE" in results[-1][2]["systemMessage"] and "T-9" in results[-1][2]["systemMessage"]
    assert bench.log()[-1]["decision"] == "gave_up"
    done = bench.run(bench.home / "app" / "done_gate.py", "status", "--root", bench.root, "--ticket", "T-9")
    assert done.returncode == 1 and "not_done" in done.stdout
    assert bench.handin("--ticket", "T-9").returncode == 1              # and the board still refuses it


@pytest.mark.parametrize("agent", AGENTS)
def test_the_rules_are_told_once_per_session(bench, agent):
    first, second = json.dumps(bench.turn(agent)), json.dumps(bench.turn(agent))
    assert "NOT DONE:" in first and "check --root" in first and "NOT DONE:" not in second


def test_a_new_turn_starts_the_count_again(bench):
    for i in range(4):
        bench.stop("claude", "Done.", again=i)
    bench.turn()
    assert bench.stop("claude", "Done.")[0]


def test_talk_is_left_alone(bench):
    bench.turn()
    for text in ("The function reads the config.", "Which format do you want?", ""):
        assert not bench.stop("claude", text)[0]


def test_changed_files_count_as_handing_in_whatever_the_words(bench):
    bench.turn()
    bench.write("total.py", "def total(rows):\n    return sum(rows)  # tidy\n")
    blocked, told, _ = bench.stop("claude", "The totals function has a comment.")
    assert blocked and "You changed files this turn (total.py)" in told
    assert not bench.stop("claude", "Shall I change the other one too?")[0]
    assert not bench.stop("claude", "Paused.", background_tasks=[{"id": "1", "status": "running"}])[0]


def test_old_claims_do_not_cover_new_work(bench):
    bench.claims(GOOD)
    bench.turn()
    bench.write("export.py", "x = 1\n")
    blocked, told, _ = bench.stop("claude", "Done, the export works.")
    assert blocked and "None of the claims in claims.json is about this work" in told
    bench.write("check_export.py", "import export\nprint('x', export.x)\n")
    bench.claims(GOOD, {"id": "C-2", "claim": "x is 1", "cmd": ["python", "check_export.py"], "expect": "x 1", "control": {"file": "export.py", "find": "1", "replace": "2"}})
    assert not bench.stop("claude", "Done, the export works.", again=1)[0]


def test_old_claims_do_cover_a_change_to_the_file_they_test(bench):
    bench.claims(GOOD)
    bench.turn()
    bench.write("total.py", "def total(rows):\n    # faster\n    return sum(rows)\n")
    assert not bench.stop("claude", "Done.")[0]


def test_a_reviewer_is_not_gated_and_told_nothing(bench):
    for agent in AGENTS:
        blocked, _, said = bench.stop(agent, "Done. Approved, all tests pass.", env={"DONE_GATE_ROLE": "reviewer"})
        assert not blocked and not said
    assert bench.log() == []


def test_the_gates_own_message_coming_back_is_not_a_new_turn(bench):
    _, told, _ = bench.stop("cursor", "Done.")
    for i in range(1, 4):
        bench.turn("cursor", prompt=told)
        blocked = bench.stop("cursor", "Done.", again=i)[0]
    assert not blocked


def test_an_interrupted_cursor_turn_is_not_a_handin(bench):
    assert not bench.stop("cursor", "Done.", status="aborted")[0]


def test_cursor_running_the_claude_hook_does_nothing(bench):
    assert bench.hook("claude", "stop", {"conversation_id": "c", "cursor_version": "2.5", "workspace_roots": [str(bench.root)], "last_assistant_message": "Done."}) == {}


def test_hermes_leaves_other_folders_alone(bench, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    said = bench.hook("hermes", "stop", {"session_id": "s", "cwd": str(other), "extra": {"attempt": 0, "final_response": "Done.", "changed_paths": ["x"]}})
    assert said == {} and bench.log() == []


def test_two_sessions_do_not_share_their_count(bench):
    for i in range(3):
        bench.stop("claude", "Done.", again=i, session="a")
    assert bench.stop("codex", "Done.", again=1, session="b")[0]


# --- the board's hand-in call, seen from inside the agent -----------------------------------------------------

PATTERN = r"board\.py move (?P<ticket>T-\d+) review"


def tool_call(bench, agent, command):
    common = {"session_id": "s1", "cwd": str(bench.root)}
    if agent == "cursor":
        said = bench.hook(agent, "tool", {"conversation_id": "s1", "workspace_roots": [str(bench.root)], "hook_event_name": "beforeShellExecution", "command": command, "cwd": ""})
        return said["permission"] == "deny", said.get("agent_message", "")
    if agent == "hermes":
        said = bench.hook(agent, "tool", {**common, "hook_event_name": "pre_tool_call", "tool_name": "terminal", "tool_input": {"command": command}, "extra": {}})
        return said.get("decision") == "block", said.get("reason", "")
    said = bench.hook(agent, "tool", {**common, "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}, "tool_use_id": "u"})
    out = said.get("hookSpecificOutput", {})
    return out.get("permissionDecision") == "deny", out.get("permissionDecisionReason", "")


@pytest.mark.parametrize("agent", AGENTS)
def test_the_move_to_review_call_is_held_back(bench, agent):
    assert bench.install("--handin-pattern", PATTERN, "--no-check").returncode == 0
    assert tool_call(bench, agent, "ls -la") == (False, "")
    denied, why = tool_call(bench, agent, "python board.py move T-7 review")
    assert denied and "no claims" in why
    bench.claims(GOOD)
    denied, why = tool_call(bench, agent, "python board.py move T-7 review --note 'Wrote summary.md'")
    assert denied and "summary.md" in why
    assert tool_call(bench, agent, "python board.py move T-7 review --note 'totals'") == (False, "")
    assert [(r["ticket"], r["decision"]) for r in bench.log()] == [("T-7", "block"), ("T-7", "block"), ("T-7", "pass")]


def test_hermes_own_board_tools_are_held_back(bench):
    payload = {"session_id": "s", "cwd": str(bench.root), "hook_event_name": "pre_tool_call", "tool_name": "kanban_complete",
               "tool_input": {"task_id": "K-1", "summary": "Created report.md"}, "extra": {}}
    said = bench.hook("hermes", "tool", payload)
    assert said["decision"] == "block" and "report.md" in said["reason"]
    bench.claims(GOOD)
    bench.write("report.md", "x")
    assert bench.hook("hermes", "tool", payload) == {}


# --- git ------------------------------------------------------------------------------------------------------

def test_in_git_new_files_must_be_added_and_a_commit_counts_as_change(tmp_path):
    b = Bench(tmp_path, git=True)
    b.install("--no-check")
    assert b.git("status", "--porcelain") == ""                          # the installer leaves nothing to commit by accident
    b.turn()
    b.write("export.py", "x = 1\n")
    b.write("check_export.py", "import export\nprint('x', export.x)\n")
    b.claims({"id": "C-2", "claim": "x is 1", "cmd": ["python", "check_export.py"], "expect": "x 1", "control": {"file": "export.py", "find": "1", "replace": "2"}})
    blocked, told, _ = b.stop("claude", "Export added.")
    assert blocked and "git add" in told
    b.git("add", "-A")
    assert not b.stop("claude", "Export added.", again=1)[0]
    b.turn()
    b.write("more.py", "y = 1\n")
    b.git("add", "-A")
    b.commit()
    blocked, told, _ = b.stop("claude", "There is a new module.")
    assert blocked and "more.py" in told


def test_log_totals(bench):
    bench.stop("claude", "Done.")
    bench.claims(GOOD)
    bench.handin("--agent", "Builder")
    out = bench.run(bench.home / "app" / "done_gate.py", "log").stdout
    assert "blocks by reason: no_claims 1" in out and "Builder" in out


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_works_without_a_writable_home(bench):
    """An agent's own sandbox may forbid writing there: the verdict stands, the missing log line is said aloud."""
    bench.claims(GOOD)
    for program in (GATE / "done_gate.py", bench.home / "app" / "done_gate.py"):         # the source copy uses the checker beside gate/
        done = bench.run(program, "handin", "--root", bench.root, env={"DONE_GATE_HOME": "/proc/nowhere"})
        assert done.returncode == 0 and "WAS NOT LOGGED" in done.stderr
    (bench.home / "app" / "done_check.py").unlink()                                      # no checker: broken, not a pass
    done = bench.run(bench.home / "app" / "done_gate.py", "handin", "--root", bench.root, env={"DONE_GATE_HOME": "/proc/nowhere"})
    assert done.returncode == 4 and "WAS NOT LOGGED" in done.stderr and "NOT a pass" in done.stdout


def test_python_39_can_read_it():
    import ast
    for path in [*GATE.glob("*.py"), *(GATE / "adapters").glob("*.py")]:
        ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 9))
    assert sys.version_info >= (3, 9)
