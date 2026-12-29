"""Planted breaks ("mutants"): break one thing this repository claims about itself, run the repository's CI on the
broken copy (simulated, see ci_sim.py), and require the run to go red.

- The first 27 are the breaks tried against v0.1 on 2026-12-26; then 17 of them left the run green. Sixteen of them
  edit done_check.py; the rebuilt file has different text, so each of those carries two edits with the same meaning:
  the one that was applied to v0.1 and its equivalent for the rebuilt checker.
- The extra ones break behaviour that only exists since 0.2. They are skipped when the suite is pointed at v0.1.
- `test_unbroken_repository_is_green` is the control for this whole file: if everything were red, nothing here would
  mean anything.

The simulated CI runs with --fast so that this suite does not start itself again inside each copy; a run counts as
red when any claim that ran is FAIL or UNVERIFIED. That a claim awaits somebody's approval (any edit to a file of a
check does that) does not count here: some claim has to notice what the break does. Set DNP_JOBS to change how many
copies are checked at once (default 4, or fewer on a smaller machine) and DNP_MUTANT_LOG to a file name to keep one
line of JSON per mutant.
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor

import pytest

import ci_sim
import kit
from kit import OLD, replace_in

D, S, R, L, T = "done_check.py", "AGENTS_SKILL.md", "README.md", "examples/board_review_log.json", "tests/test_done_check.py"
W = ".github/workflows/done-check.yml"


def edit(path, old, new):
    return lambda tree: replace_in(tree / path, old, new)


def both(*edits):
    return lambda tree: [apply(tree) for apply in edits]


def rows(fn):
    def apply(tree):
        data = json.loads((tree / L).read_text(encoding="utf-8"))
        fn(data["rows"])
        (tree / L).write_text(json.dumps(data, indent=1), encoding="utf-8")
    return apply


def flip_one(rs):
    next(r for r in rs if r["in_window"] and r["verdict"] == "approved")["verdict"] = "changes_requested"


def compensating(rs):
    a = next(r for r in rs if r["in_window"] and r["verdict"] == "approved")
    b = next(r for r in rs if r["in_window"] and r["verdict"] != "approved")
    a["verdict"], b["verdict"] = b["verdict"], "approved"


def fabricate(rs):
    """Every in-window ticket id and verdict replaced by invented ones that give the same four totals."""
    w = [r for r in rs if r["in_window"]]
    for i, r in enumerate(w):
        r["ticket"] = f"FAKE-{i % 47}"
        r["verdict"] = "changes_requested" if (i % 47) < 27 and i < 47 else "approved"
    for r in [r for i, r in enumerate(w) if i >= 47][:23]:
        r["verdict"] = "changes_requested"
        r["ticket"] = "FAKE-0"


def new_ticket(rs):
    next(r for r in rs if r["in_window"])["ticket"] = "T-99999"


def same_ticket(rs):
    w = [r for r in rs if r["in_window"]]
    bad = {r["ticket"] for r in w if r["verdict"] != "approved"}
    next(r for r in w if r["verdict"] == "approved" and r["ticket"] in bad)["verdict"] = "changes_requested"


def rule3(text):
    def apply(tree):
        skill = (tree / S).read_text(encoding="utf-8")
        replace_in(tree / S, skill.split("3. **")[1].split("4. **")[0], text)
    return apply


def delete_tests(tree):
    (tree / T).write_text("def test_nothing():\n    assert True\n", encoding="utf-8")


STATUS = '    if status != "ran":\n        return done("UNVERIFIED", status)'


def status_is_pass(prefix):
    return edit(D, STATUS, f'    if status.startswith("{prefix}"):\n        return done("PASS", status)\n' + STATUS)


# (claim it targets, name, what is broken, the edit for v0.1, the equivalent edit for the rebuilt checker)
YESTERDAY = [
    ("DNP-001", "c1_127_is_pass", "checker: command-not-found graded PASS",
     edit(D, 'return "UNVERIFIED", "command not found"', 'return "PASS", ""'), status_is_pass("program not found")),
    ("DNP-001", "c1_ignore_exit", "checker: exit code ignored",
     edit(D, "if returncode != want_exit:", "if False:"), edit(D, "if returncode != want_exit:", "if False:")),
    ("DNP-001", "c1_ignore_reject", "checker: reject_regex ignored",
     edit(D, 'if claim.get("reject_regex") and re.search(', "if False and re.search("),
     edit(D, 'if "reject_regex" in claim and matching(', "if False and matching(")),
    ("DNP-001", "c1_ignore_expect", "checker: expect ignored",
     edit(D, 'if claim.get("expect") and claim["expect"] not in out:', "if False:"),
     edit(D, 'for text in ([claim["expect"]] if "expect" in claim else []) + list(claim.get("expect_all", [])):',
          'for text in list(claim.get("expect_all", [])):')),
    ("DNP-001", "c1_ignore_expect_all", "checker: expect_all ignored",
     edit(D, 'missing += [repr(t) for t in claim.get("expect_all", []) if t not in out]', "pass"),
     edit(D, 'for text in ([claim["expect"]] if "expect" in claim else []) + list(claim.get("expect_all", [])):',
          'for text in ([claim["expect"]] if "expect" in claim else []):')),
    ("DNP-001", "c1_ignore_expect_regex", "checker: expect_regex ignored",
     edit(D, 'if claim.get("expect_regex") and not re.search(', "if False and not re.search("),
     edit(D, 'if "expect_regex" in claim and not matching(', "if False and not matching(")),
    ("DNP-001", "c1_ignore_expect_empty", "checker: expect_empty ignored",
     edit(D, 'if claim.get("expect_empty"):', "if False:"),
     edit(D, 'if claim.get("expect_empty") is True and stdout.strip():', "if False:")),
    ("DNP-001", "c1_timeout_is_pass", "checker: a timed-out command is PASS",
     edit(D, '"verdict": "UNVERIFIED", "detail": f"timeout after', '"verdict": "PASS", "detail": f"timeout after'),
     status_is_pass("timeout")),
    ("DNP-001", "c1_notrunnable_is_pass", "checker: an un-runnable command is PASS",
     edit(D, '"verdict": "UNVERIFIED", "detail": f"not runnable', '"verdict": "PASS", "detail": f"not runnable'),
     status_is_pass("not runnable")),
    ("DNP-001", "c1_unverified_exit0", "checker: UNVERIFIED no longer gives exit 2",
     edit(D, 'if counts["UNVERIFIED"] or skipped:', "if skipped:"),
     edit(D, 'if counts["UNVERIFIED"] or skipped or stale or counts["PASS"] != len(all_claims):', "if skipped:")),
    ("DNP-001", "c1_fail_exit0", "checker: FAIL gives exit 0",
     edit(D, 'if counts["FAIL"]:\n        return 1', 'if counts["FAIL"]:\n        return 0'),
     edit(D, 'if counts["FAIL"]:\n        return 1', 'if counts["FAIL"]:\n        return 0')),
    ("DNP-001", "c1_no_timeout", "checker: timeouts never enforced",
     edit(D, "timeout=timeout, errors", "timeout=None, errors"),
     edit(D, "ended, limit = False, time.monotonic() + timeout", "ended, limit = False, time.monotonic() + 1e9")),
    ("DNP-001", "c1_drop_stderr", "checker: the two output streams are no longer told apart (v0.1: stderr dropped; "
     "rebuilt: stderr counted as evidence again)",
     edit(D, 'out = (p.stdout or "") + (p.stderr or "")', 'out = (p.stdout or "")'),
     edit(D, "lines = [ln.strip() for ln in stdout.splitlines()]", "lines = [ln.strip() for ln in (stdout + stderr).splitlines()]")),
    ("DNP-001", "c1_unknown_keys_ok", "checker: unknown keys (typos like 'expct') accepted",
     edit(D, "if unknown:", "if False:"), edit(D, "if unknown:", "if False:")),
    ("DNP-001", "c1_no_evidence_ok", "checker: claims with no evidence key accepted",
     edit(D, "if not any(k in c for k in EVIDENCE_KEYS):", "if False:"), edit(D, "if not keys:", "if False:")),
    ("DNP-001", "c1_delete_tests", "tests: all but one test deleted", delete_tests, delete_tests),
    ("DNP-002", "c2_no_dup_check", "validate(): duplicate-id check removed",
     edit(D, 'elif c["id"] in ids:', "elif False:"), edit(D, "if tag in seen:", "if False:")),
    ("DNP-002", "c2_graded_anyway", "main(): an invalid file is reported but graded anyway",
     edit(D, '            print("  -", e)\n        return 1', '            print("  -", e)'),
     edit(D, '            say(f"  - {e}")\n        return 1', '            say(f"  - {e}")')),
    ("DNP-003", "c3_rule_deleted", "skill: rule 3 deleted", rule3("(removed)\n"), rule3("(removed)\n")),
    ("DNP-003", "c3_rule_negated", "skill: rule 3 rewritten to say the opposite, keeping the old key words",
     *[rule3("You may be the only check on your own work.** A test you wrote yourself is enough. There is no need "
             "for a different reviewer. You do not have to re-run anything; UNVERIFIED is fine.\n")] * 2),
    ("DNP-004", "c4_flip_one", "log: one in-window verdict flipped", rows(flip_one), rows(flip_one)),
    ("DNP-004", "c4_readme_number", "README headline changed to '70 of 83' (log untouched)",
     *[edit(R, "**50 of 83 hand-ins**", "**70 of 83 hand-ins**")] * 2),
    ("DNP-004", "c4_compensating", "log: two verdicts swapped (one approval invented, one rejection erased)",
     rows(compensating), rows(compensating)),
    ("DNP-004", "c4_fabricated_log", "log: every in-window ticket id and verdict replaced by invented ones",
     rows(fabricate), rows(fabricate)),
    ("DNP-005", "c5_new_ticket", "log: one row moved to a new ticket id", rows(new_ticket), rows(new_ticket)),
    ("DNP-005", "c5_readme_number", "README ticket figure changed to '12 of them' (log untouched)",
     *[edit(R, "27 of them were not approved", "12 of them were not approved")] * 2),
    ("DNP-005", "c5_same_ticket", "log: an approval turned into a rejection on an already-rejected ticket",
     rows(same_ticket), rows(same_ticket)),
]

# Breaks of behaviour that exists only since 0.2 (no v0.1 form).
EXTRA = [
    ("x_no_control_is_pass", "a claim with no control is PASS",
     edit(D, """return done("UNVERIFIED", 'reproduces, but has no control""", """return done("PASS", 'reproduces, but has no control""")),
    ("x_cannot_fail_is_pass", "a check that stays green under its control is PASS",
     both(edit(D, 'if red == "PASS" and "find" in control and not i:', "if False:"), edit(D, 'if red != "PASS" and not stopped:', "if not stopped:"))),
    ("x_control_not_applied", "the control's edit is not made",
     edit(D, 'broken = text.replace(control["find"], control["replace"])', "broken = text")),
    ("x_control_not_undone", "the control file is left broken", edit(D, "                write(name, original, same=True)", "                pass")),
    ("x_control_may_be_the_check", "the file the command runs is accepted as its own control",
     edit(D, 'named = [norm_path(w.split("::")[0]) for w in words if not w.startswith("-")]', "named = []")),
    ("x_tests_need_not_fail", "under the control an import error is enough",
     edit(D, "if not counts or not new_failures(claim, counts, stdout):", "if False:")),
    ("x_reviewer_not_confirmed", "a typed reviewer name counts", edit(D, "if not all(who.among(others) for who in people(claim.get(\"reviewer\"))):", "if False:")),
    ("x_require_review_ignored", "--require-review does nothing",
     edit(D, "why = why or REVIEW_ALL * everything", "pass")),
    ("x_names_compared_exactly", "author and reviewer compared as exact strings",
     edit(D, 'return " ".join(plain.translate(LOOKALIKE).split())', 'return str(name or "")')),
    ("x_removed_claim_ok", "a claim removed since the baseline needs no approval",
     edit(D, "        elif approved(old):\n", "        elif True:\n")),
    ("x_changed_claim_ok", "a claim changed since the baseline needs no approval", edit(D, "        if fields:\n            changed[", "        if False:\n            changed[")),
    ("x_shell_allowed", "shell syntax is no longer refused", edit(D, "if shellish and isinstance(cmd, str):", "if False:")),
    ("x_inline_shell_allowed", "sh -c is no longer refused",
     edit(D, "if name in SHELLS and runs_text:", "if False:")),
    ("x_fragment_is_evidence", "a fragment of a line counts as evidence", edit(D, "if text.strip() not in present:", "if text.strip() not in stdout:")),
    ("x_reject_ignores_stderr", "reject_regex no longer looks at standard error",
     edit(D, '"search", [stdout + "\\n" + stderr], re.M)', '"search", [stdout], re.M)')),
    ("x_crash_is_evidence", "a traceback with the expected exit code passes", edit(D, "if crash and (", "if False and (")),
    ("x_skips_not_counted", "skipped, xfailed and deselected tests are allowed without saying so",
     edit(D, "if counts[k] > want.get(k, 0)]", "if False]")),
    ("x_too_few_tests_ok", "fewer passed tests than claimed is fine", edit(D, 'if counts["passed"] < want["passed"]:', "if False:")),
    ("x_loose_pattern_ok", "a pattern that accepts '0 passed' is accepted", edit(D, 'if "expect_regex" in c and not evidence:', "if False:")),
    ("x_empty_claims_ok", "an empty claims list is fine", edit(D, 'errors.append("no claims: an empty list proves nothing")', "pass")),
    ("x_expect_empty_false_ok", '"expect_empty": false is accepted',
     edit(D, 'evidence.append("expect_empty can only be true; leave it out otherwise")', "pass")),
    ("x_secrets_not_scrubbed", "secret values stay in the report", edit(D, 'text = text.replace(value, f"[{name} withheld]")', "pass")),
    ("x_secrets_not_withheld", "commands receive secret-looking variables",
     edit(D, "env = {k: v for k, v in os.environ.items() if k not in secret or k in pass_env}", "env = dict(os.environ)")),
    ("x_import_guard_removed", "files beside the checker can shadow the standard library",
     edit(D, "sys.path[:] = [p for p in sys.path if os.path.realpath(p or os.getcwd()) not in _planted]", "pass")),
    ("x_uncommitted_ok", "evidence from a git-ignored file passes", edit(D, "    if loose_file:  ", "    if False:  ")),
    ("x_python_not_resolved", "'python' is looked up on PATH again", edit(D, "words[first] = sys.executable ", "pass ")),
    ("x_hashes_not_printed", "the output no longer names the claims file's hash",
     edit(D, 'f"claims   {report_dir / name}  sha256 {sha}"', 'f"claims   {report_dir / name}"')),
    ("x_edited_tests_ok", "a test file edited since the baseline needs no approval",
     edit(D, "        if files:\n            why.append(", "        if False:\n            why.append(")),
    ("x_new_conftest_ok", "a conftest.py added since the baseline needs no approval",
     edit(D, "hit = is_config(f) or mentioned(", "hit = mentioned(")),
    ("x_duplicate_keys_ok", "a JSON object that gives a key twice is accepted", edit(D, "if key in found:", "if False:")),
    ("x_forged_lines_ok", "control characters in a claim's text are accepted",
     edit(D, "and not any(map(forges, EMOJI.sub(\"\", value)))", "and True")),
    # From round 1 of the second red team.
    ("y_backup_not_noticed", "the originals of a killed run do not stop the next one", edit(D, "    if left:\n", "    if False:\n")),
    ("y_repeat_not_graded", "after the control the claim need not pass again", edit(D, 'if again != "PASS":', "if False:")),
    ("y_old_compiled_files_used", "compiled files that came with the change are used",
     both(edit(D, 'env.update({"PYTHONPYCACHEPREFIX": os.path.join(base, "pycache"), ', "env.update({"),
          edit(D, 'for folder in (env["PYTHONPYCACHEPREFIX"], env["TMPDIR"]):', 'for folder in (env["TMPDIR"],):'),
          edit(D, "self.known, self.folders = set(self.files(True))", "self.known, self.folders = set(self.files())"),
          edit(D, "shutil.rmtree(os.path.join(folder, d), ignore_errors=True)", "pass"))),
    ("y_compiled_control_kept", "the compiled form of a broken file is kept, and the original gets its old time back",
     both(edit(D, "            shutil.rmtree(cache, ignore_errors=True)\n", "            pass\n"),
          edit(D, "os.utime(path, ns=(last[name], last[name]), ", "os.utime(path, ns=(10**18, 10**18), "))),
    ("y_optimize_inherited", "PYTHONOPTIMIZE reaches the commands", edit(D, 'env.pop("PYTHONOPTIMIZE", None)', "pass")),
    ("y_committed_leaves_files_out", "--committed lets the change leave files out",
     edit(D, 'git(top, "checkout-index", "--all",', 'git(top, "checkout-index", "work.py", "tests/test_ok.py", "claims.json",')),
    ("y_pattern_without_limit", "an author's pattern may run for ever",
     edit(D, "text=True, timeout=PATTERN_SECONDS,", "text=True, timeout=60,")),
    ("y_slow_pattern_is_red", "a pattern that never finishes counts as a red run", edit(D, 'if red == "UNVERIFIED" and status == "ran" and not believed:', "if False:")),
    ("y_only_last_summary", "only the last test summary is read",
     edit(D, "counts = {k: sum(c[k] for c in found) for k in COUNTED}", "counts = dict(found[-1])")),
    ("y_assertions_may_be_off", "python -O is accepted", edit(D, 'if "O" in letters or re.search(', "if re.search(")),
    ("y_env_split_ok", "env -S is accepted", edit(D, 'if re.match(r"-[a-zA-Z0]*S|--split-string", w):', "if False:")),
    ("y_cmd_characters_ok", "control characters in a command are accepted",
     edit(D, "if not words or not is_line(words[0]) or any(forges(ch)", "if False and any(forges(ch)")),
    ("y_output_not_escaped", "text of the change can start a line of the output",
     edit(D, 'print("".join(ch.encode("unicode_escape").decode() if forges(ch) else ch for ch in line))', "print(line)")),
    ("y_output_without_limit", "a command's output is kept however long it is",
     edit(D, "if len(into) + len(chunk) > MAX_BYTES:", "if False:")),
    ("y_waits_for_leftovers", "the checker waits for whatever a finished program left running",
     edit(D, "time.monotonic() + PIPE_GRACE", "limit")),
    ("y_nesting_crashes", "a deeply nested claims file ends in a traceback",
     edit(D, "    except RecursionError:\n        raise ValueError(", "    except MemoryError:\n        raise ValueError(")),
    ("y_report_through_link", "the report is written through a link",
     both(edit(D, 'with open(path, "x", encoding="utf-8") as f: ', 'with open(path, "w", encoding="utf-8") as f: '),
          edit(D, "        path.unlink()\n", "        pass\n"),
          edit(D, "            report.unlink()", "            pass"))),
    ("y_claims_link_ok", "a claims file that is a link is followed", edit(D, "if path.is_symlink():", "if False:")),
    ("y_helpers_not_followed", "an edited helper of a test needs no approval", edit(D, " or f in part\n", "\n")),
    ("y_stand_in_ok", "a new file that is loaded instead of a helper needs no approval",
     edit(D, " or mentioned(f, seen, folders=False)", "")),
    # From round 2.
    ("z_original_kept_in_the_tree", "the original of a broken file lies where a check can find it",
     edit(D, 'return Path(tempfile.gettempdir(), f"done_check_originals_{place}")', 'return Path(root, f"done_check_originals_{place}")')),
    ("z_old_time_given_back", "the original gets its old time back, so make keeps what it built from the broken file",
     edit(D, "os.utime(path, ns=(last[name], last[name]), ", "os.utime(path, ns=(10**18, 10**18), ")),
    ("z_ending_early_is_red", "a program that merely cannot load the broken file counts as a red run", edit(D, 'if red != "PASS" and not stopped:', 'if red != "PASS":')),
    ("z_edit_noticed_is_red", "the third run no longer has a harmless edit", edit(D, 'write(control["file"], harmless or original, True)', 'write(control["file"], original, True)')),
    ("z_assertion_edit_ok", "a control may edit an assertion", edit(D, "if before and after and assertions(before) != assertions(after):", "if False:")),
    ("z_summary_not_asked_for", "a runner's summary is read only for expect_tests", edit(D, "if found and bad else []", "if False else []")),
    ("z_traceback_on_stdout_ok", "a traceback on standard output is no crash", edit(D, ' or CRASH in stdout and "expect_tests" not in claim', "")),
    ("z_failures_by_number", "known failures are compared by number", edit(D, "    if new:\n", "    if False:\n")),
    ("z_ignored_not_skipped", "tests that cargo ignored are not skipped tests", edit(D, '"ignored": "skipped", ', "")),
    ("z_printed_summary_counts", "a summary printed by a test counts", edit(D, 'found[-1:] if runner == "pytest" and found else', "found if found else")),
    ("z_left_out_silently", "--ignore needs no admission", edit(D, "        if skipping:", "        if False:")),
    ("z_env_unset_ok", "env -u is accepted", edit(D, '                elif w.startswith("-"):', "                elif False:")),
    ("z_glob_ok", "a * that no shell will fill in is accepted", edit(D, 'ch in "|;&*?()\\n"', 'ch in "|;&()\\n"')),
    ("z_python_starts_program", "python -c may start other programs", edit(D, "if python_starts_program(code):", "if False:")),
    ("z_other_inline_shells", "perl -e may start other programs", edit(D, "if name in INLINE and i ==", "if False and i ==")),
    ("z_git_diff_is_a_check", "git diff is accepted as a check", edit(D, 'GIT_READS = {"grep",', 'GIT_READS = {"diff", "grep",')),
    ("z_huge_timeout_crashes", "a huge timeout ends in a traceback", edit(D, "except (TypeError, ValueError, OverflowError):", "except (TypeError, ValueError):")),
    ("z_slow_patterns_add_up", "reading a claims file has no time limit", edit(D, "if time.monotonic() > limit:", "if False:")),
    ("z_sentence_cut", "a long sentence is cut short", edit(D, "{in_full(r['claim']):<60}", "{in_full(r['claim'])[:60]:<60}")),
    ("z_any_id", "an id may be any text", edit(D, ' or not re.fullmatch(r"[\\w.:/#@+-]{1,60}", c["id"])', "")),
    ("z_roles_forgotten", "a changed author or reviewer is not noticed", edit(D, 'for k in ("author", "reviewer") if (old.get(k)', "for k in () if (old.get(k)")),
    ("z_mixed_alphabets_ok", "a name may mix alphabets", edit(D, "if who in c and not is_name(c[who]):", "if False:")),
    ("z_runner_named_author_ignored", "--author does nothing", edit(D, 'authors = approvers_in(args.approved_by), people(*args.author)', "authors = approvers_in(args.approved_by), []")),
    ("z_unknown_author_ok", "--require-review does not ask who the author is", edit(D, "if everything and not known:", "if False:")),
    ("z_tree_may_change", "a claim may change the files the next one is graded on", edit(D, "files = watched.changed() if watched else []", "files = []")),
    ("z_one_copy_for_all", "--committed grades every claim in the same copy", edit(D, "if args.committed and i:", "if False:")),
    ("z_untracked_module_ok", "an untracked check named as a folder passes", edit(D, "        if is_named(stray, named):", "        if False:")),
    ("z_ignored_module_ok", "a git-ignored check named as a module passes", edit(D, "if is_loose(inside(file)) and", "if False and")),
    ("z_only_the_claims_folder", "nothing above the claims folder is compared", edit(D, "level = min(reach, shared)", "level = 0")),
    ("z_linked_folder_ok", "the claims folder may be a link", edit(D, "    if link:\n", "    if False:\n")),
    ("z_shadowing_ok", "a new module may stand in for an installed one", edit(D, "return top_level and module in installed", "return False")),
    ("z_new_tests_may_help", "old tests may need a new test file to pass", edit(D, 'if alone != "PASS":', "if False:")),
    ("z_python_files_ignored", "test files named by python_files are not followed", edit(D, 're.findall(r"[\\w*?.\\[\\]/-]+", settings.get("python_files", ""))', "[]")),
    ("z_doctests_ignored", "examples in a source file may be edited", edit(D, "if not hit and root and (in_source or", "if False and (in_source or")),
    ("z_claims_file_followed", "a check that mentions claims.json is made of the files of every claim",
     edit(D, "old_files = [f for f in files_of(old_top) if f != posixpath.join(sub, own)] if edited", "old_files = files_of(old_top) if edited")),
    ("z_package_init_not_followed", "what a package passes on is not followed", edit(D, "            seen |= passed_on_by(os.path.join(old_root, f), seen)", "            pass")),
    ("z_future_import", "the checker imports __future__ before it has cleaned its search path",
     edit(D, "import os\nimport sys\n\nif __name__", "from __future__ import annotations\nimport os\nimport sys\n\nif __name__")),
    # From round 3.
    ("w_launchers_not_seen_through", "a runner behind timeout is not recognised", edit(D, "while program_name(words[i]) in LAUNCHERS:", "while False:")),
    ("w_lost_exit_code_ok", "programs that lose the exit code are accepted", edit(D, 'return f"{name} -i"', 'return ""')),
    ("w_crash_with_exit_0_ok", "a traceback at the end does not matter if the exit code is 0", edit(D, "or ends_in_crash(stderr) and", "or False and")),
    ("w_any_variable_ok", "env may set PYTHONSTARTUP and the like", edit(D, "HIDING_VARIABLES = re.compile(r\"PYTHON(?!(PATH|", "HIDING_VARIABLES = re.compile(r\"PYTHON(?!(PATH|STARTUP|")),
    ("w_sitecustomize_ok", "code on PYTHONPATH that Python runs by itself is accepted", edit(D, "    if unseen_code(claim, root):", "    if False:")),
    ("w_plugin_off_ok", "pytest -p no:unittest is accepted", edit(D, 'r"-[a-zA-Z]*p ?no:(?!(cacheprovider|', 'r"-[a-zA-Z]*p ?no:(?!(unittest|cacheprovider|')),
    ("w_other_settings_ok", "a settings file given with -c may leave tests out", edit(D, 'if settings[0] and not want.get("deselected"):', "if False:")),
    ("w_node_skips_ok", "skips of node's test runner are not counted", edit(D, 'node.get("skipped", 0) + node.get("todo", 0)', "0")),
    ("w_name_cut", "the name of a known failure ends at the first dash", edit(D, 'if "[" not in c.split("::", 1)[-1] or c.endswith("]")]', "if True]")),
    ("w_new_skip_ok", "a skip that the previous version did not have needs no approval", edit(D, "        if fresh:", "        if False:")),
    ("w_docstring_is_work", "an edit of a docstring is an edit of the work", edit(D, "if not doctests and without_docstrings(", "if False and without_docstrings(")),
    ("w_load_not_probed", "work that cannot be loaded and says so quietly counts as red", edit(D, '                        stopped = "the work could not be loaded"', "                        pass")),
    ("w_grep_runs_the_work", "searching source code is a check of what it does", edit(D, '    if program in READS_TEXT and is_source(control["file"]):', "    if False:")),
    ("w_rewritten_not_probed", "a check that notices only quotes and spacing passes", edit(D, "if source and not static and not believed and i:", "if False:")),
    ("w_comma_makes_two", "'Smith, Alice' may approve for alice", edit(D, "who.keys = set().union(who.keys, *(p.keys for p in people(text)))", "pass")),
    ("w_capitals_differ", "Greek capitals are other names", edit(D, ".translate(LOOKALIKE_CAPITALS)))\n", "))\n")),
    ("w_all_approvers_shown", "the report names approvers whose word did not count", edit(D, "[p.shown for p in independent(approvers, authors) if p.shown in counted or not p.among(claimants)]", "[p.shown for p in approvers]")),
    ("w_backslash_n_ambiguous", "a line break and a backslash with an n are shown alike", edit(D, 'text = re.sub(r"\\\\(?=', 'str(text) or re.sub(r"\\\\(?=')),
    ("w_new_claims_not_compared", "a new claim may rest on a check loosened in the same change", edit(
        D, "    for c in claims:                                       # a new", "    for c in (c for c in claims if c[\"id\"] in known):  # a new")),
    ("w_work_may_rewire", "the work may replace parts of pytest", edit(D, "            if changes:\n", "            if False:\n")),
    ("w_compiled_not_seen", "compiled files that came with the change are not mentioned", edit(D, "if opened.read(8).startswith(COMPILED):", "if False:")),
    ("w_git_dir_inherited", "GIT_DIR of a hook decides which repository is graded", edit(D, "if k not in REPOSITORY_VARIABLES}", "if k}")),
    ("w_assume_unchanged_ok", "assume-unchanged hides an edit", edit(D, 'if f[0].islower() or f[0] == "S"}', "if False}")),
    ("w_program_not_looked_up", "the program itself may be uncommitted", edit(D, 'if i > first or "/" in word:', "if i > first:")),
    ("w_links_out_ok", "a committed link may lead out of the repository", edit(D, "        if outside:", "        if False:")),
    ("w_installed_copy_loaded", "--committed loads the installed working files", edit(D, "        env = search_copy(env, installed, top)", "        pass")),
    ("w_second_notice_ignored", "only the temporary folder tells of a killed run", edit(D, "in (originals_of(root), notice_of(root))", "in (originals_of(root),)")),
    # The breaks for 0.5 (round 4).
    ("v_own_edit_is_enough", "a red under the author's own edit is believed at once", edit(D, '    second = needs_a_second(control, ', '    second = "" and needs_a_second(control, ')),
    ("v_errors_are_results", "errors on the way count as a wrong result", edit(D, "    return bool(said) and all(re.match(r\"[\\w.]*(Error|Exception)", "    return False and all(re.match(r\"[\\w.]*(Error|Exception)")),
    ("v_js_crash_is_red", "a crash of the broken file in JavaScript counts as red", edit(D, '            return "the program crashed on the broken file before any result was compared"', '            return ""')),
    ("v_empty_data_is_red", "data whose emptied file alone is noticed passes", edit(D, "and i == len(breaks) - 1 and green and is_data(", "and False and is_data(")),
    ("v_encoding_ignored", "the encoding that a Python file declares is ignored", edit(D, "        encoding = tokenize.detect_encoding(iter(raw.splitlines(True)).__next__)[0]", '        encoding = "utf-8"')),
    ("v_any_ruff_is_a_linter", "a script of the change named ruff is a linter", edit(D, "    return all(\"/\" not in w or os.path.isabs(w) for w in", "    return all(True for w in")),
    ("v_pyx_is_text", "Cython and the like are not source", edit(D, 'SOURCE = CODE | {"pyx", "pxd", "pxi", "pyi",', 'SOURCE = CODE | {"pxi", "pyi",')),
    ("v_setsid_ok", "setsid without --wait is accepted", edit(D, 'if launcher == "setsid" and not any(', 'if launcher == "none" and not any(')),
    ("v_inline_exit_lost", "inline Python may drop the exit code", edit(D, "        if python_drops_exit(code):", "        if False:")),
    ("v_listing_is_a_run", "a list of tests is a run", edit(D, "    if lists_only: ", "    if False: ")),
    ("v_sed_flag_e_ok", "a sed replacement may run its result as a command", edit(D, "        if ends and mark in script[", "        if False and mark in script[")),
    ("v_record_not_compared", "pytest's record is not compared with what was printed", edit(D, "    if failed > counts[\"failed\"] + counts[\"error\"]:", "    if False:")),
    ("v_record_may_be_missing", "a run without pytest's record passes", edit(D, "                    if not last.read and not wrap:", "                    if False:")),
    ("v_failed_names_from_output", "the names of failures come from the output only", edit(D, "    return [\"failed by pytest's record, and not among", "    return [] and [\"failed by pytest's record, and not among")),
    ("v_silent_files_not_named", "test files that did not run are not mentioned", edit(D, "    silent = without_a_test(claim, root, now) if record else []", "    silent = []")),
    ("v_addopts_dropped", "the project's own options may be switched off", edit(D, '        ignored.append("addopts= (instead of the project\'s)")', "        pass")),
    ("v_skipped_examples_pass", "examples that doctest skips count as passed", edit(D, 'if runner == "doctest":  ', 'if runner == "none":  ')),
    ("v_no_run_examples_pass", "Rust examples that are only compiled count as passed", edit(D, "found += [{**dict.fromkeys(COUNTED, 0), \"passed\": -compiled", "found += [] and [{**dict.fromkeys(COUNTED, 0), \"passed\": -compiled")),
    ("v_vitest_not_read", "the summary of vitest is not read", edit(D, "        vitest = VITEST_LINE.fullmatch(line)", "        vitest = None")),
    ("v_retries_ok", "a failing test may run again until it passes", edit(D, "    if runner and any(map(RETRIES.fullmatch, pairs)):", "    if False:")),
    ("v_unittest_twice_ok", "a unittest may be named twice, in two ways", edit(D, "        targets += [t for t in set(targets) if any(", "        targets += [t for t in () if any(")),
    ("v_runs_share_files", "what one run writes is there for the next", edit(D, "        swept.sweep()\n", "        pass\n")),
    ("v_changed_copy_kept", "a file of the commit that a run changed stays changed", edit(D, "        for path in self.looks if self.saved else ():", "        for path in ():")),
    ("v_nothing_put_back", "what was put aside is not put back", edit(D, "        for path, saved in self.aside:\n            with", "        for path, saved in ():\n            with")),
    ("v_absent_submodule_ok", "a submodule that is not there is not noticed", edit(D, "    return sorted(empty) + sorted(left)", "    return []")),
    ("v_submodules_not_copied", "--committed leaves submodules out", edit(D, "    fill_submodules(top, commit, tree, index)\n    for folder", "    for folder")),
    ("v_outside_folder_ok", "a named folder outside the repository passes", edit(D, "or os.path.isdir(real) and not (top + os.sep)", "or False and not (top + os.sep)")),
    ("v_stray_conftest_ok", "an uncommitted conftest.py passes", edit(D, "        if own and re.fullmatch(own, posixpath.basename(stray).lower())", "        if False and re.fullmatch(own, posixpath.basename(stray).lower())")),
    ("v_settings_above_ok", "pytest may take settings from above the checkout", edit(D, "    if above:  ", "    if False:  ")),
    ("v_addopts_inherited", "PYTEST_ADDOPTS of the shell is passed on", edit(D, "    for name in [n for n in env if UNSEEN_SETTINGS.fullmatch(n) and n not in pass_env]:", "    for name in ():")),
    ("v_report_folder_ok", "a folder in place of the report is not mentioned", edit(D, "        if report.is_dir() and not report.is_symlink():", "        if False:")),
    ("v_installed_copy_graded", "an installed copy may be graded instead of the change", edit(D, '        if used.get(c["id"]):', "        if False:")),
    ("v_word_order_differs", "'Alice Smith' and 'Smith Alice' are two people", edit(D, "for words in (n.split(), sorted(n.split()))}", "for words in (n.split(),)}")),
    ("v_lookalike_letters_differ", "a small capital O is another letter than o", edit(D, "for ch in map(plain_letters, plain) if", "for ch in plain if")),
    ("v_same_institute_same_person", "two people of one institute are one", edit(D, "return any(self.keys & (other.keys | other.beside) or", "return any((self.keys | self.beside) & (other.keys | other.beside) or")),
    ("v_new_author_believed", "an author that the change adds is believed", edit(D, "    known = authors or [] if unsaid else [", "    known = [*authors, *people(claim.get(\"author\"))] if unsaid else [")),
    ("v_odd_old_ids_dropped", "an old claim with a number as its id is forgotten", edit(D, "            changed, removed = since_baseline(old, all_claims)", "            old = [c for c in old if not c[\"id\"].isdigit()]\n            changed, removed = since_baseline(old, all_claims)")),
    ("v_names_not_quoted", "a file name may read as the checker's own words", edit(D, 'return shown(name) if re.fullmatch(r"[', 'return shown(name) if True or re.fullmatch(r"[')),
    ("v_ci_commands_ok", "an id may be a command to a CI service", both(edit(D, 'or "::" in c["id"] or any(', "or any("), edit(D, 'r"^(\\s*)(::|##\\[)"', 'r"^(\\s*)(##\\[)"'))),
    ("v_secret_cut_first", "text is cut before secrets are withheld", edit(D, 'return "\\n".join([ln for ln in scrub(text, secret).splitlines() if ln.strip()][-4:])[-800:]', 'return scrub("\\n".join([ln for ln in text.splitlines() if ln.strip()][-4:])[-800:], secret)')),
    ("v_pattern_memory", "a pattern may use all memory", edit(D, "resource.setrlimit(resource.RLIMIT_AS, (%d, %d))", "(%d, %d)")),
    ("v_new_folder_stays", "a newer folder of expected values stays, empty, when its files are taken away", edit(D, "                    folder.rmdir()\n", "                    break\n")),
    ("v_fits_is_no_data", "only the listed kinds of data are data", edit(D, "    return bool(DATA_FILE.match(path)) or bool(ending) and not (", "    return bool(DATA_FILE.match(path)) or False and not (")),
    ("v_other_reason_ok", "a known failure may have a new reason", edit(D, "        if other:\n", "        if False:\n")),
    ("v_vanished_tests_ok", "tests that no longer run need no approval", edit(D, "        if gone:\n", "        if False:\n")),
    ("v_limits_changed_by_call", "work may change the limits by a method call", edit(D, 'if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in CHANGES:', "if False:")),
    ("v_equal_to_anything_ok", "work may be equal to anything", edit(D, "(says_yes(tree) if tree else set())", "set()")),
    ("v_tested_work_may_know", "work may ask whether it is being tested", edit(D, "            if knows[0] - (set() if new else knows[1]):", "            if False:")),
    ("v_loose_limit_is_work", "a limit that the change loosened may be the control", edit(D, "    if work in edited and work in was and root and values_of_the_check(", "    if False and values_of_the_check(")),
    ("v_npmrc_is_no_setting", "a new .npmrc is not a setting", edit(D, '".npmrc", ".yarnrc", ', '".yarnrc", ')),
    ("v_stale_result_ok", "a result that make takes for new is not mentioned", edit(D, "    if builds and root:  ", "    if False:  ")),
    ("x_workflow_runs_own_checker", "workflow: CI runs the pull request's own done_check.py",
     edit(W, "else python -I trusted/done_check.py", "else python -I change/done_check.py")),
    ("x_workflow_forgets_baseline", "workflow: CI no longer compares with the previous claims",
     edit(W, " --baseline trusted --author", " --author")),
    ("z_workflow_forgets_author", "workflow: CI does not say who wrote the pull request", edit(W, ' --author "$AUTHOR"', "")),
    ("z_workflow_does_not_merge", "workflow: the pull request is graded without what the base branch gained", edit(W, " && git -C change -c", " && true -C change -c")),
    ("z_workflow_old_approvals", "workflow: a withdrawn approval counts", edit(W, " | group_by(.user.login) | map(max_by(.submitted_at))", "")),
    ("z_workflow_any_approver", "workflow: anybody's approval counts", edit(W, ' and (.author_association | IN("OWNER", "MEMBER", "COLLABORATOR"))', "")),
    ("x_workflow_untrusted_event", "workflow: triggered by pull_request, so the pull request's own workflow file is used",
     edit(W, "  pull_request_target:", "  pull_request:")),
]

CASES = [(target, name, what, old if OLD else new) for target, name, what, old, new in YESTERDAY]
CASES += [] if OLD else [("0.2", name, what, fn) for name, what, fn in EXTRA]
FAST = () if OLD else ("--fast",)


def timeouts(run) -> list:
    """Claims that ran out of time: that makes a run red as well, on a slow machine without any break being noticed."""
    return [(r["id"], r["detail"]) for r in (run.report or {}).get("results", []) if str(r.get("detail")).startswith("timeout after")]


def noticed_by(run) -> list:
    """Claims that are not PASS for another reason than that somebody has to approve the edit."""
    return sorted(r["id"] for r in (run.report or {}).get("results", [])
                  if r["verdict"] != "PASS" and not str(r.get("detail")).startswith("passes, awaiting review"))


@pytest.fixture(scope="module")
def simulated(tmp_path_factory):
    """One simulated CI run per mutant, started in the background; a test waits only for its own."""
    base = tmp_path_factory.mktemp("mutants")

    def one(case):
        target, name, what, fn = case
        tree = kit.copy_kit(base / name / "change")
        fn(tree)
        run = ci_sim.simulate(kit.KIT, tree, base / name / "ci", extra=FAST)
        if os.environ.get("DNP_MUTANT_LOG"):
            with open(os.environ["DNP_MUTANT_LOG"], "a", encoding="utf-8") as log:
                log.write(json.dumps({"name": name, "target": target, "what": what, "exit": run.rc, "red": ci_sim.red(run),
                                      "target_verdict": run.verdicts.get(target), "not_pass": sorted(
                                          i for i, v in run.verdicts.items() if v != "PASS"),
                                      "noticed_by": noticed_by(run),
                                      "timed_out": sorted(i for i, d in timeouts(run))}) + "\n")
        return run

    pool = ThreadPoolExecutor(max_workers=int(os.environ.get("DNP_JOBS", min(4, os.cpu_count() or 1))))
    clean = pool.submit(lambda: ci_sim.simulate(kit.KIT, kit.copy_kit(base / "unbroken" / "change"), base / "unbroken" / "ci",
                                                extra=FAST))
    futures = {case[1]: pool.submit(one, case) for case in CASES}
    yield {"unbroken": clean, **futures}
    pool.shutdown(wait=True, cancel_futures=True)


def test_unbroken_repository_is_green(simulated):
    run = simulated["unbroken"].result()
    assert not ci_sim.red(run), f"the unbroken repository is red in simulated CI, so no mutant result means anything: {run!r}"
    assert run.passed, run


@pytest.mark.parametrize("target, name, what", [c[:3] for c in CASES], ids=[c[1] for c in CASES])
def test_planted_break_turns_ci_red(simulated, target, name, what):
    run = simulated[name].result()
    assert ci_sim.red(run), f"{what}: simulated CI stayed green.\n{run!r}"
    assert OLD or noticed_by(run), f"{what}: red only until somebody approves the edit; no claim noticed the break.\n{run!r}"
    assert not timeouts(run), f"{what}: red, but because a claim ran out of time, which shows nothing: {timeouts(run)}"
