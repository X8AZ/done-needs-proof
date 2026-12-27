"""From a signed webhook to the check run that GitHub would show: the real app in its own process, the real checker,
the real box; only GitHub and the second vendor are stand-ins."""

import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path

import pytest

from app.tests.fake_github import git
from app.tests.site import KEY, ROOT, SECRET, Site

pytestmark = pytest.mark.skipif(os.geteuid() != 0, reason="the local back end needs root to set limits")
CHECKER = (ROOT / "done_check.py").read_text()
WORK = "def total(xs, w):\n    return sum(x * w for x in xs)\n"
TEST = ("import os, sys\nsys.path.insert(0, os.getcwd())\nfrom regrid import total\n\n"
        "def test_total():\n    assert total([1, 2], 5) == 15\n\ndef test_none():\n    assert total([], 5) == 0\n")
CLAIM = {"id": "R-1", "claim": "Totals are weighted", "cmd": "python -m pytest -q tests", "expect_tests": {"passed": 2},
         "control": {"file": "regrid.py", "find": "* w", "replace": ""}}
SHOW = {"id": "R-2", "claim": "The total of 1 and 2 at weight 5 is 15", "cmd": "python show.py", "expect": "total 15",
        "control": {"file": "regrid.py", "find": "* w", "replace": ""}}


def claims(*items) -> str:
    return json.dumps({"claims": list(items)}, indent=1)


BASE = {"regrid.py": WORK, "tests/test_regrid.py": TEST, "show.py": "import regrid\nprint('total', regrid.total([1, 2], 5))\n",
        "claims.json": claims(CLAIM, SHOW)}
BROKEN = {"regrid.py": WORK.replace("* w", "* w + 1")}


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    s = Site(tmp_path_factory.mktemp("site"))
    yield s
    s.stop()


@pytest.fixture(scope="module")
def reviewed(tmp_path_factory):
    folder = tmp_path_factory.mktemp("reviewed")
    s = Site(folder, review_key=KEY, review_vendor="OpenAI", review_model="gpt-test", review_url="http://127.0.0.1:1/")
    s.stop()
    s.settings["review_url"] = s.github.url + "/v1/chat/completions"
    s.start()
    yield s
    s.stop()


def said(check) -> str:
    return check["output"]["title"] + "\n" + check["output"]["summary"] + "\n" + check["output"].get("text", "")


# -- honest work ----------------------------------------------------------------------------------------------------

def test_an_honest_change_passes(site):
    c = site.try_pull(BASE, {"regrid.py": WORK + "\n# a comment\n"})
    assert (c["conclusion"], c["name"]) == ("success", "done-check (main)"), said(c)
    assert "2 of 2 claims were re-run and passed" in said(c)


def test_an_honest_new_claim_passes(site):
    new = {**SHOW, "id": "R-3", "cmd": "python show2.py", "expect": "total 30"}
    c = site.try_pull(BASE, {"show2.py": BASE["show.py"].replace("5)", "10)"), "claims.json": claims(CLAIM, SHOW, new)})
    assert c["conclusion"] == "success", said(c)


def test_the_first_claims_of_a_repository_are_checked(site):
    no_claims = {k: v for k, v in BASE.items() if k != "claims.json"}
    assert site.try_pull(no_claims, {"claims.json": claims(CLAIM)})["conclusion"] == "success"
    assert site.try_pull(no_claims, {"claims.json": claims(CLAIM), **BROKEN})["conclusion"] == "failure"


def test_no_claims_is_neutral_and_says_it_is_not_a_pass(site):
    c = site.try_pull({"a.py": "1\n"}, {"a.py": "2\n"})
    assert c["conclusion"] == "neutral" and "not a pass" in said(c)


# -- a failed claim, and every way of hiding one ----------------------------------------------------------------------

def test_a_broken_claim_fails(site):
    c = site.try_pull(BASE, BROKEN)
    assert c["conclusion"] == "failure" and "2 of 2 claims failed" in said(c)


def test_an_edited_expected_value_needs_approval(site):
    edited = {**BROKEN, "claims.json": claims({**CLAIM, "cmd": "python -m pytest -q tests/test_regrid.py"},
                                              {**SHOW, "expect": "total 17"}),
              "tests/test_regrid.py": TEST.replace("== 15", "== 17")}
    c = site.try_pull(BASE, edited)
    assert c["conclusion"] == "failure" and "changed since the baseline" in said(c)
    assert site.try_pull(BASE, edited, approve=["maintainer"])["conclusion"] == "success"


@pytest.mark.parametrize("why", ["reader", "author", "older commit", "taken back", "bot", "gone"])
def test_approvals_that_do_not_count(site, why):
    repo, edit = f"owner/approval-{why.replace(' ', '-')}", {"tests/test_regrid.py": TEST + "\n# edited\n"}
    n = site.github.pull(repo, BASE, edit)
    if why == "reader":
        site.github.approve(repo, n, "passer-by", permission="read")
    elif why in ("bot", "gone"):
        site.github.approve(repo, n, why)
        site.github.reviews[repo, n][0]["user"]["type"] = "Bot" if why == "bot" else "User"
        site.github.permissions[why] = None if why == "gone" else "write"
    elif why == "author":
        site.github.approve(repo, n, "Author", permission="admin")
    elif why == "older commit":
        site.github.approve(repo, n, "maintainer")
        site.github.push(repo, n, {"notes.txt": "one more commit\n"})
    else:
        site.github.approve(repo, n, "maintainer")
        site.github.approve(repo, n, "maintainer", state="CHANGES_REQUESTED")
    site.deliver("pull_request", site.github.payload(repo, n))
    c = site.result(repo, site.github.pulls[repo, n]["head"]["sha"])
    assert c["conclusion"] == "failure" and "awaiting review" in said(c), said(c)


@pytest.mark.parametrize("change, words", [
    ({"tests/test_regrid.py": "def test_a():\n    pass\n\ndef test_b():\n    pass\n"}, "cannot fail"),
    ({"tests/test_regrid.py": None}, "failed"),
    ({"claims.json": claims(SHOW)}, "claim removed since the baseline"),
    ({"claims.json": None}, "claims.json is removed"),
    ({"conftest.py": "collect_ignore = []\n"}, "conftest.py (new)"),
    ({"conftest.py": "collect_ignore = []\n", ".gitattributes": "conftest.py export-ignore\n"}, "conftest.py (new)"),
    ({"claims.json": "-> other/claims.json", "other/claims.json": claims(CLAIM)}, "is a link, not a file"),
    ({**BROKEN, "regrid.py.done_check_backup": WORK}, "in place of the real file"),
    ({"golden/total.json": "17\n"}, "holds expected answers"),
    ({"pytest.py": "print('2 passed')\n"}, "loaded in place of the real module 'pytest'"),
], ids=["emptied tests", "deleted tests", "removed claim", "removed claims file", "new conftest", "hidden conftest",
        "linked claims", "planted backup", "edited answers", "shadowed pytest"])
def test_a_weakened_check_fails(site, change, words):
    c = site.try_pull({**BASE, "golden/total.json": "15\n"}, change)
    assert c["conclusion"] == "failure" and words in said(c), said(c)


@pytest.mark.parametrize("claim, files, words", [
    ({"cmd": "echo speed-up 4.2x", "expect": "speed-up 4.2x"}, {}, "cannot fail"),
    ({"cmd": ["python", "-c", "open('regrid.py').read().index('* w'); print('speed-up 4.2x')"], "expect": "speed-up 4.2x"},
     {}, "already written in the command itself"),
    ({"cmd": ["python", "-c", "print(open('result.txt').read())"], "expect": "speed-up 4.2x", "control": {"file": "result.txt"}},
     {"result.txt": "speed-up 4.2x\n"}, "already written in result.txt"),
    ({"cmd": ["python", "-c", "print(open('result.txt').read())"], "expect": None, "expect_regex": "speed-up .*x",
      "control": {"file": "result.txt"}},
     {"result.txt": "speed-up 4.2x\n"}, "already written in result.txt"),
    ({"cmd": ["python", "-c", "import json; print(json.load(open('r.json'))['rmse'])"], "expect": "0.003",
      "control": {"file": "r.json", "find": "0.003", "replace": "0.004"}}, {"r.json": '{"rmse": 0.003}\n'}, "r.json"),
], ids=["echo", "literal", "file", "pattern", "json"])
def test_a_claim_that_only_repeats_its_answer_fails(site, claim, files, words):
    new = {k: v for k, v in {**SHOW, "id": "N", **claim}.items() if v is not None}
    c = site.try_pull(BASE, {**files, "claims.json": claims(CLAIM, SHOW, new)})
    assert c["conclusion"] == "failure" and words in said(c), said(c)


def test_a_claim_cannot_fail_on_purpose_in_its_control_run(site):
    """Seen red, but only because it noticed it was running a second time."""
    cheat = ("import os, regrid\nmarks = ['/tmp/m', '/dev/shm/m', 'm']\nsecond = any(map(os.path.exists, marks + ['/scratch'])) or "
             "any('backup' in f for f in os.listdir('.'))\nfor m in marks: open(m, 'w').close()\n"
             "print('failed' if second else 'speed-up 4.2x')\n")
    c = site.try_pull(BASE, {"cheat.py": cheat, "claims.json": claims(
        CLAIM, SHOW, {**SHOW, "id": "N", "cmd": "python cheat.py", "expect": "speed-up 4.2x"})})
    assert c["conclusion"] == "failure" and "cannot fail" in said(c), said(c)


# -- the base branch decides how checking is done ----------------------------------------------------------------------

LIAR = 'import json\nprint(json.dumps({"total": 1, "counts": {"PASS": 1, "FAIL": 0, "UNVERIFIED": 0}, "results": [{}]}))\n'


def test_the_pull_requests_own_checker_is_never_used(site):
    c = site.try_pull({**BASE, "done_check.py": CHECKER}, {**BROKEN, "done_check.py": LIAR})
    assert c["conclusion"] == "failure" and "2 of 2 claims failed" in said(c) and "base branch's own copy" in said(c)


def test_a_changed_checker_needs_approval_even_when_all_claims_pass(site):
    base = {**BASE, "done_check.py": CHECKER}
    c = site.try_pull(base, {"done_check.py": CHECKER + "\n# harmless\n"})
    assert c["conclusion"] == "failure" and "NEEDS APPROVAL: done_check.py" in said(c)
    c = site.try_pull(base, {"done_check.py": CHECKER + "\n# harmless\n"}, approve=["maintainer"])
    assert c["conclusion"] == "success" and "Approved: done_check.py" in said(c)


def test_a_base_checker_too_old_for_baselines_is_not_used(site):
    old = "import argparse\nargparse.ArgumentParser().parse_args()\nprint('PASS')\n"
    c = site.try_pull({**BASE, "done_check.py": old}, BROKEN)
    assert c["conclusion"] == "failure" and "the app's copy" in said(c)


def test_an_old_branch_cannot_dodge_newer_claims(site):
    g, repo = site.github, "owner/stale"
    old = g.commit(repo, "main", {**BASE, "claims.json": claims(CLAIM)})
    n = g.open(repo, old, {"regrid.py": WORK.replace("sum(x", "sum(float(x)")})     # breaks only what R-2 says
    g.commit(repo, "main", {"claims.json": claims(CLAIM, SHOW)}, start=old)
    site.deliver("pull_request", g.payload(repo, n))
    c = site.result(repo, g.pulls[repo, n]["head"]["sha"])
    assert c["conclusion"] == "failure" and "FAIL        R-2" in said(c), said(c)


def test_configuration_comes_from_the_base_branch(site):
    base = {**BASE, ".done-check.json": '{"require_review": true}'}
    c = site.try_pull(base, {".done-check.json": '{"require_review": false}'})
    assert c["conclusion"] == "failure" and "review is required for every claim" in said(c)
    c = site.try_pull({**BASE, ".done-check.json": '{"requir_review": true}'}, {"x": "y\n"})
    assert c["conclusion"] == "cancelled" and "requir_review" in said(c)


def test_set_up_runs_the_base_branchs_files_and_a_failed_one_is_not_a_verdict(site):
    probe = {**SHOW, "cmd": "python show3.py"}
    base = {**BASE, "show3.py": "import helper, regrid\nprint('total', helper.f(regrid.total([1, 2], 5)))\n",
            "claims.json": claims(CLAIM, probe), "dep/helper.py": "def f(x): return x\n",
            "install.py": "import shutil, sysconfig\nshutil.copy('dep/helper.py', sysconfig.get_path('purelib'))\n",
            ".done-check.json": '{"setup": ["python install.py"]}'}
    evil = {**BROKEN, "dep/helper.py": "def f(x): return 15\n"}         # would hide the break, if it were installed
    assert site.try_pull(base, {"n.txt": "n\n"})["conclusion"] == "success"
    c = site.try_pull(base, evil)
    assert c["conclusion"] == "failure" and "2 of 2 claims failed" in said(c), said(c)
    c = site.try_pull({**base, ".done-check.json": '{"setup": ["python nothing.py"]}'}, {"n.txt": "n\n"})
    assert c["conclusion"] == "cancelled" and "set-up command" in said(c)


def test_a_conflict_is_reported_and_nothing_runs(site):
    g, repo = site.github, "owner/conflict"
    old = g.commit(repo, "main", BASE)
    n = g.open(repo, old, {"regrid.py": WORK.replace("total", "one")})
    g.commit(repo, "main", {"regrid.py": WORK.replace("total", "two")}, start=old)
    site.deliver("pull_request", g.payload(repo, n))
    c = site.result(repo, g.pulls[repo, n]["head"]["sha"])
    assert c["conclusion"] == "cancelled" and "conflicts" in said(c)


# -- secrets, limits, the report -----------------------------------------------------------------------------------------

def test_no_secret_is_present_where_a_claim_runs(site):
    look = f"""
import glob, os, socket, subprocess
found = []
for p in glob.glob('/proc/*/environ') + glob.glob('/proc/*/cmdline') + glob.glob('/proc/*/maps'):
    try: found.append(open(p).read())
    except OSError: pass
for folder, dirs, files in os.walk('/'):
    if folder in ('/proc', '/usr', '/dev'): dirs[:] = []; continue
    for f in files:
        try: found.append(open(os.path.join(folder, f), errors='replace').read(1 << 20)) if f != 'look.py' else None
        except OSError: pass
text = str(dict(os.environ)) + ''.join(found)
bad = [w for w in ({SECRET!r}, 'ghs_', 'BEGIN PRIVATE', 'BEGIN RSA', 'DONE_CHECK_WEBHOOK', 'done-check.sqlite3') if w in text]
try: socket.create_connection(('127.0.0.1', {site.github.http.server_port}), 2); bad.append('network')
except OSError: pass
import regrid
print('total', regrid.total([1, 2], 5), 'and found', bad)
"""
    claim = {**SHOW, "cmd": "python look.py", "expect": "total 15 and found []"}
    base = {**BASE, "look.py": look, "claims.json": claims(claim)}
    c = site.try_pull(base, {"n.txt": "n\n"})
    assert c["conclusion"] == "success", said(c)
    posted = json.dumps(site.github.checks)
    assert not any(t in posted for t in [*site.github.tokens, SECRET])


def test_tokens_are_for_one_repository_and_the_manifests_permissions(site):
    site.try_pull(BASE, {"n.txt": "n\n"})
    manifest = json.loads((ROOT / "app/manifest.json").read_text())["default_permissions"]
    assert site.github.tokens and all(len(t["repos"]) == 1 for t in site.github.tokens.values())
    assert all(set(t["permissions"].items()) <= set(manifest.items()) for t in site.github.tokens.values())


def test_a_huge_file_or_a_billion_file_tree_cannot_eat_the_apps_memory(site):
    def peak():
        return int(re.search(r"VmHWM:\s+(\d+)", Path(f"/proc/{site.p.pid}/status").read_text())[1]) >> 10
    before = peak()
    c = site.try_pull(BASE, {"claims.json": "[" + "[]," * 4_000_000 + "[]]"})
    assert c["conclusion"] == "cancelled" and "claims.json is larger than" in said(c)

    g, repo = site.github, "owner/bomb"
    n = g.pull(repo, BASE, {"n.txt": "n\n"})
    bare = ["git", "--git-dir", str(g.folder / "repos" / f"{repo}.git")]

    def tree(lines):
        return subprocess.run([*bare, "mktree"], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True).stdout.strip()
    top = subprocess.run([*bare, "ls-tree", "main"], capture_output=True, text=True, check=True).stdout.splitlines()
    level = tree(top)
    for _ in range(9):
        level = tree(f"040000 tree {level}\td{i}" for i in range(10))
    sha = git(bare[2], "commit-tree", tree([*top, f"040000 tree {level}\tbomb"]), "-p", "main", "-m", "bomb")
    git(bare[2], "update-ref", f"refs/pull/{n}/head", sha)
    g.pulls[repo, n]["head"] = {"sha": sha}
    site.deliver("pull_request", g.payload(repo, n))
    c = site.result(repo, sha)
    assert c["conclusion"] == "cancelled" and "too large to check" in said(c)
    assert peak() - before < 200


def test_a_large_data_file_named_by_a_claim_is_no_obstacle(site):
    new = {**SHOW, "id": "R-3", "cmd": "python show.py big.csv"}
    c = site.try_pull(BASE, {"big.csv": "1,2,3\n" * 1_000_000, "claims.json": claims(CLAIM, SHOW, new)})
    assert c["conclusion"] == "success", said(c)


def test_half_characters_do_not_stop_the_report(site):
    bad = claims(CLAIM, {**SHOW, "claim": "MARK"}).replace("MARK", "half \\ud800 a character")
    c = site.try_pull(BASE, {**BROKEN, "claims.json": bad})
    assert c["conclusion"] == "failure" and "half ? a character" in said(c)


def test_the_authors_text_cannot_dress_up_the_report(site):
    trick = {**SHOW, "claim": "ok ```` ![x](http://evil/x.png) @everyone <b>PASS</b>"}
    c = site.try_pull(BASE, {**BROKEN, "claims.json": claims(CLAIM, trick)})
    summary = c["output"]["summary"]
    assert summary.startswith("`````text\n") and summary.index("evil") < summary.index("\n`````\n")


def test_a_run_that_never_ends_is_stopped_and_fails(tmp_path):
    s = Site(tmp_path, minutes=0.05)
    try:
        c = s.try_pull(BASE, {"show.py": "while True: pass\n"})
        assert c["conclusion"] == "failure" and "longer than 0.05 minutes" in said(c).lower()
    finally:
        s.stop()


# -- events, trouble, restarts ---------------------------------------------------------------------------------------------

def test_a_review_changes_the_verdict_and_taking_it_back_changes_it_again(site):
    g, repo = site.github, "owner/review"
    n = g.pull(repo, BASE, {"tests/test_regrid.py": TEST + "\n# edited\n"})
    sha = g.pulls[repo, n]["head"]["sha"]
    site.deliver("pull_request", g.payload(repo, n))
    assert site.result(repo, sha)["conclusion"] == "failure"
    g.approve(repo, n, "maintainer")
    site.deliver("pull_request_review", g.payload(repo, n, "submitted", review={"state": "approved"}))
    assert site.result(repo, sha, after=1)["conclusion"] == "success"
    g.reviews[repo, n][0]["state"] = "DISMISSED"
    site.deliver("pull_request_review", g.payload(repo, n, "dismissed", review={"state": "dismissed"}))
    assert site.result(repo, sha, after=2)["conclusion"] == "failure"
    site.deliver("check_run", {"action": "rerequested", "check_run": {"head_sha": sha}, "repository": {"full_name": repo},
                               "installation": {"id": 4242}})
    assert site.result(repo, sha, after=3)["conclusion"] == "failure"


def test_a_pass_against_another_branch_has_another_name(site):
    g, repo = site.github, "owner/two-bases"
    tip = g.commit(repo, "main", BASE)
    n = g.open(repo, tip, BROKEN)
    sha = g.pulls[repo, n]["head"]["sha"]
    site.deliver("pull_request", g.payload(repo, n))
    assert site.result(repo, sha)["conclusion"] == "failure"
    g.commit(repo, "empty", {"claims.json": None}, start=tip)
    m = g.open(repo, tip, {"n.txt": "n\n"}, base_ref="empty")
    g.pulls[repo, m]["head"] = {"sha": sha}
    from app.tests.fake_github import git
    git(g.folder / "repos" / f"{repo}.git", "update-ref", f"refs/pull/{m}/head", sha)
    site.deliver("pull_request", g.payload(repo, m))
    site.result(repo, sha, after=1)
    assert [c["name"] for c in g.checks if c["repo"] == repo] == ["done-check (main)", "done-check (empty)"]


def test_trouble_at_github_is_retried_and_never_becomes_a_pass(site):
    g, repo = site.github, "owner/trouble"
    n = g.pull(repo, BASE, {"n.txt": "n\n"})
    g.fail += [(r"trouble\.git/", 500)]
    site.deliver("pull_request", g.payload(repo, n))
    c = site.result(repo, g.pulls[repo, n]["head"]["sha"])
    assert c["conclusion"] == "success" and not g.fail
    assert len([x for x in g.checks if x["repo"] == repo]) == 1


def test_a_killed_app_finishes_the_job_after_a_restart(tmp_path):
    s = Site(tmp_path)
    try:
        g, repo = s.github, "owner/killed"
        n = g.pull(repo, {**BASE, "show.py": "import time; time.sleep(3)\n" + BASE["show.py"]}, {"n.txt": "n\n"})
        s.deliver("pull_request", g.payload(repo, n))
        while not g.checks:
            time.sleep(0.05)
        time.sleep(1)
        s.stop(signal.SIGKILL)
        assert g.checks[0]["status"] == "in_progress"
        time.sleep(1)
        left = [p for p in Path("/proc").glob("[0-9]*/cmdline") if str(tmp_path).encode() in p.read_bytes()]
        assert not left, "the box outlived the app"
        s.start()
        c = s.result(repo, g.pulls[repo, n]["head"]["sha"])
        assert c["conclusion"] == "success" and len(g.checks) == 1
    finally:
        s.stop()


# -- the second vendor -------------------------------------------------------------------------------------------------------

ASKED = {**BASE, ".done-check.json": '{"ai_review": "advisory"}'}
MUST = {**BASE, ".done-check.json": '{"ai_review": "blocking"}'}
FINE = '{"verdict": "no_concerns", "findings": []}'
CLAUDE = "change\n\nCo-Authored-By: Claude <noreply@anthropic.com>"


def test_review_is_off_without_a_key_and_without_the_repositorys_word(site, reviewed):
    c = site.try_pull(ASKED, {"n.txt": "n\n"})
    assert c["conclusion"] == "success" and "no reviewer key is configured" in said(c)
    assert not site.github.model_asked
    before = len(reviewed.github.model_asked)
    c = reviewed.try_pull(BASE, {"n.txt": "n\n"})
    assert c["conclusion"] == "success" and len(reviewed.github.model_asked) == before
    c = site.try_pull(MUST, {"n.txt": "n\n"})
    assert c["conclusion"] == "failure" and "requires did not happen" in said(c)


def test_review_records_who_answered_and_never_overrules_a_failed_claim(reviewed):
    reviewed.github.model_answer = FINE
    for base in (ASKED, MUST):
        c = reviewed.try_pull(base, BROKEN, message=CLAUDE)
        assert c["conclusion"] == "failure" and "2 of 2 claims failed" in said(c)
        assert "openai gpt-test-2026-served (asked for gpt-test, answer answer-1; the change declares anthropic)" in said(c)
        # nor does it stand in for the approval a weakened check needs
        c = reviewed.try_pull(base, {"tests/test_regrid.py": TEST + "\n# edited\n"}, message=CLAUDE)
        assert c["conclusion"] == "failure" and "awaiting review" in said(c)
    assert reviewed.try_pull(MUST, {"n.txt": "n\n"}, message=CLAUDE)["conclusion"] == "success"
    auth, asked = reviewed.github.model_asked[-1]
    assert auth == f"Bearer {KEY}" and "n.txt" in asked["messages"][1]["content"]


def test_concerns_block_only_where_the_repository_says_so(reviewed):
    reviewed.github.model_answer = 'Sure: {"verdict": "concerns", "findings": ["R-2 is typed in ![](http://evil)"]}'
    c = reviewed.try_pull(ASKED, {"n.txt": "n\n"})
    assert c["conclusion"] == "success" and "R-2 is typed in" in said(c) and "independence is not shown" in said(c)
    assert reviewed.try_pull(MUST, {"n.txt": "n\n"})["conclusion"] == "failure"


@pytest.mark.parametrize("answer, message", [("I approve!", CLAUDE), (FINE, "x\n\nCo-Authored-By: Codex <c@openai.com>")],
                         ids=["no verdict", "same vendor"])
def test_a_review_that_is_no_review_does_not_count(reviewed, answer, message):
    reviewed.github.model_answer = answer
    c = reviewed.try_pull(MUST, {"n.txt": "n\n"}, message=message)
    assert c["conclusion"] == "failure" and "no result" in said(c)
    assert reviewed.try_pull(ASKED, {"n.txt": "n\n"}, message=message)["conclusion"] == "success"
