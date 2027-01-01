"""The parts on their own: the door, the queue, the rules, the review client, the settings, the documents."""

import json
import re
import socket
import threading
import time
import uuid

import pytest

from app import pricing, rules, web, worker
from app.review import Client, Review, review, vendors_named
from app.runner import ContainerRunner, Job, Ran
from app.settings import Settings
from app.store import Store
from app.tests.fake_github import FakeGitHub
from app.tests.site import ROOT

SECRET = "s3cret"


def pr(action="opened", number=7, **more):
    return {"action": action, "pull_request": {"number": number}, "repository": {"full_name": "o/r"},
            "installation": {"id": 1}, **more}


@pytest.fixture
def door(tmp_path):
    store = Store(tmp_path)
    s = web.server("127.0.0.1:0", SECRET, store, threading.Event())
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{s.server_port}"
    yield store, lambda payload, event="pull_request", **kw: FakeGitHub.deliver(None, url, SECRET, event, payload, **kw), \
        s.server_port
    s.shutdown()


# -- the door --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("signature", ["", "sha256=", "sha256=" + "0" * 64, "sha1=abc", "\u00e9"])
def test_an_unsigned_or_wrongly_signed_delivery_is_refused(door, signature):
    store, send, _ = door
    assert send(pr(), signature=signature)[0] == 401 and store.waiting() == 0


def test_a_replay_is_ignored_even_under_a_new_delivery_number(door):
    store, send, _ = door
    first = str(uuid.uuid4())
    assert send(pr(), delivery=first)[0] == 202
    store.done(store.take())
    assert send(pr(), delivery=first) == (200, "seen before, ignored\n")
    assert send(pr())[1] == "seen before, ignored\n"              # same signed body, new unsigned number
    assert store.waiting() == 0


def test_a_burst_on_one_pull_request_is_one_job(door):
    store, send, _ = door
    for n in range(5):
        assert send(pr("synchronize", n=n))[0] == 202
    assert store.waiting() == 1
    send(pr(number=8))
    assert store.waiting() == 2


@pytest.mark.parametrize("event, payload, jobs", [
    ("pull_request", pr("closed"), 0), ("pull_request", pr("labeled"), 0), ("pull_request", pr("reopened"), 1),
    ("pull_request", pr("edited", changes={"title": {}}), 0), ("pull_request", pr("edited", changes={"base": {}}), 1),
    ("pull_request_review", pr("submitted", review={"state": "approved"}), 1),
    ("pull_request_review", pr("submitted", review={"state": "commented"}), 0),
    ("pull_request_review", pr("dismissed", review={"state": "dismissed"}), 1),
    ("ping", {"zen": "x"}, 0), ("installation", {"action": "created", "installation": {"id": 1}}, 0),
    ("push", {"repository": {"full_name": "o/r"}, "installation": {"id": 1}}, 0)])
def test_which_events_make_a_job(event, payload, jobs):
    assert len(web.jobs_from(event, payload, lambda *a: [])) == jobs


def test_a_ping_is_answered_as_the_guide_says(door):
    assert door[1]({"zen": "x", "hook_id": 1}, "ping")[0] == 202
    assert "it must now show **202**" in (ROOT / "app/DEPLOY.md").read_text()


def test_rubbish_with_a_good_signature_is_refused_politely(door):
    store, send, _ = door
    assert send([1, 2])[0] == 400 and send({**pr(), "pull_request": None})[0] == 400
    assert store.waiting() == 0


# -- the queue -------------------------------------------------------------------------------------------------------

def test_a_burst_of_deliveries_is_not_dropped(door):
    store, send, _ = door
    codes, threads = [], [threading.Thread(target=lambda n=n: codes.append(send(pr(number=n))[0])) for n in range(100)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert codes == [202] * 100 and store.waiting() == 100
    assert web.Server.request_queue_size >= 128          # a fast machine may pass the lines above with Python's own 5


def test_a_sender_that_trickles_is_hung_up_on(door, monkeypatch):
    monkeypatch.setattr(web.Handler, "timeout", 1)
    with socket.create_connection(("127.0.0.1", door[2])) as s:
        s.sendall(b"POST /webhook HTTP/1.1\r\nContent-Length: 100\r\n\r\n")
        t0 = time.monotonic()
        try:
            while time.monotonic() - t0 < 10:
                s.sendall(b"x")
                time.sleep(0.2)
        except OSError:
            pass
    assert time.monotonic() - t0 < 5


def test_one_pull_request_is_never_run_twice_at_once_and_a_crash_loses_nothing(tmp_path):
    s = Store(tmp_path)
    s.accept("1", b"1", [(1, "o/r", 7)])
    running = s.take()
    s.accept("2", b"2", [(1, "o/r", 7)])
    assert s.take() is None                       # the second waits for the first
    s = Store(tmp_path)
    s.recover()                                   # the process died: the first is folded into the waiting second
    again = s.take()
    assert again["pr"] == 7 and again["id"] != running["id"] and s.waiting() == 1
    s.retry(again, 0)
    assert s.take()["tries"] == 2


# -- the verdict -----------------------------------------------------------------------------------------------------

def ran(exit=0, **counts):
    counts = {"PASS": 0, "FAIL": 0, "UNVERIFIED": 0, **counts}
    n = sum(counts.values())
    return Ran("ran", exit, json.dumps({"counts": counts, "total": n, "results": [{}] * n}))


@pytest.mark.parametrize("run, refused, unapproved, opinion, wanted, conclusion", [
    (ran(PASS=2), [], [], "off", "off", "success"),
    (ran(1, PASS=1, FAIL=1), [], [], "no_concerns", "blocking", "failure"),
    (ran(2, PASS=1, UNVERIFIED=1), [], [], "no_concerns", "blocking", "failure"),
    (ran(2, PASS=2), [], [], "off", "off", "failure"),                    # exit code and report disagree
    (ran(0), [], [], "off", "off", "failure"),                             # nothing was graded
    (Ran("ran", 0, "PASS"), [], [], "off", "off", "failure"),              # not a report
    (Ran("ran", 1, "CLAIMS FILE INVALID"), [], [], "off", "off", "failure"),
    (Ran("limit", None, "", "too long"), [], [], "no_concerns", "advisory", "failure"),
    (ran(PASS=2), ["x"], [], "off", "off", "failure"), (ran(PASS=2), [], ["x"], "off", "off", "failure"),
    (ran(PASS=2), [], [], "concerns", "advisory", "success"), (ran(PASS=2), [], [], "concerns", "blocking", "failure"),
    (ran(PASS=2), [], [], "failed", "blocking", "failure"), (ran(PASS=2), [], [], "failed", "advisory", "success")])
def test_decide(run, refused, unapproved, opinion, wanted, conclusion):
    assert worker.decide(run, refused, unapproved, Review(opinion), wanted)[0] == conclusion


# -- the rules and the review -----------------------------------------------------------------------------------------

def test_an_honest_claim_is_not_called_an_echo():
    changed, files = {"check.py", "work.py", "data.csv"}, {"data.csv": b"a,b\n1,2\n"}
    for claim in ({"cmd": "python check.py", "expect": "all rows add up", "control": {"file": "work.py"}},
                  {"cmd": "python check.py data.csv", "expect": "sum 3", "control": {"file": "data.csv"}},
                  {"cmd": ["python", "-c", "import work; print(work.f('x'))"], "expect": "4", "control": {"file": "work.py"}},
                  {"cmd": "python -m pytest -q", "expect_tests": {"passed": 3}, "control": {"file": "work.py"}}):
        assert rules.echo_source(claim, changed, files.get) == ""


def test_a_pattern_that_never_finishes_costs_five_seconds_and_is_flagged():
    claim = {"cmd": "cat d.txt", "expect_regex": "(a+)+b", "control": {"file": "d.txt"}}
    assert rules.echo_source(claim, {"d.txt"}, {"d.txt": b"a" * 60}.get) == "d.txt"


def test_a_claim_seen_to_depend_only_on_new_data_is_flagged():
    claim = {"id": "a", "cmd": "python report.py", "expect": "rmse 0.0410", "control": {"file": "out/r.json", "find": "4", "replace": "5"}}
    files = {"out/r.json": ("100644", "1"), "report.py": ("100644", "2"), "model.py": ("100644", "3")}
    flags = lambda old, c: rules.needs_approval(old, files, {}, {"a": c}, lambda p: b'{"rmse": 0.041}')      # noqa: E731
    assert "out/r.json" in flags({}, claim)[0]
    assert flags({}, {**claim, "control": {"file": "model.py", "find": "4", "replace": "5"}}) == []
    assert flags({"out/r.json": files["out/r.json"]}, claim) == []           # data that was there before is not the author's
    assert flags({}, {**claim, "control": ["out/r.json"]}) == []


def test_rewritten_data_under_a_claim_left_as_it_was_is_flagged():
    claim = {"id": "a", "cmd": ["python", "-c", "import json; print('rmse', json.load(open('out/r.json'))['rmse'])"],
             "expect": "rmse 0.004", "control": {"file": "out/r.json", "find": "0.004", "replace": "9.9"}}
    old = {"claims.json": ("100644", "c"), "out/r.json": ("100644", "1"), "model.py": ("100644", "3")}
    flags = lambda new, c=claim: rules.needs_approval(old, new, {"a": claim}, {"a": c}, lambda p: b'{"rmse": 0.004}')  # noqa: E731
    assert flags(dict(old)) == []                                            # nothing touched, nothing asked
    assert flags({**old, "model.py": ("100644", "4")}) == []                 # changed code is what a reviewer reads
    rewritten = {**old, "out/r.json": ("100644", "2")}
    assert "out/r.json" in flags(rewritten)[0]                               # the claim is word for word the old one
    assert "out/r.json" in flags(rewritten, {**claim, "claim": "better"})[0]
    assert flags(rewritten, {**claim, "control": {"file": "model.py", "find": "4", "replace": "5"}}) == []
    # an old claim whose command prints its own answer was accepted once and is not asked about again
    assert rules.needs_approval(old, {**old, "model.py": ("100644", "4")}, *[{"a": {"cmd": "python -c \"print('ok')\"",
                                "expect": "ok"}}] * 2, lambda p: b"") == []


@pytest.mark.parametrize("path, flagged", [
    ("reference_output.out", True), ("ref/golden.log", True), ("expected_values", True), ("ref/baseline.result", True),
    ("data/GROUND_TRUTH.bin", True), ("tests/reference_output.json", True), ("tests/golden.txt", True),
    ("reference.py", False), ("docs/reference/api.md", False), ("src/baseline/model.rs", False), ("results.out", False)])
def test_a_file_named_for_expected_answers_is_flagged_whatever_its_ending(path, flagged):
    old = {"claims.json": ("100644", "c"), path: ("100644", "1")}
    for new in ({**old, path: ("100644", "2")}, {"claims.json": old["claims.json"]}):
        assert [path in p for p in rules.needs_approval(old, new, {}, {}, lambda p: b"x")] == [True] * flagged
    assert rules.needs_approval({"claims.json": old["claims.json"]}, old, {}, {}, lambda p: b"x") == []   # a new file


def test_strange_claims_files_do_not_upset_the_rules():
    for raw in (b"", b"[]", b'{"claims": 3}', b'{"claims": [1, {"id": 2}]}', b"[" * 100000, None):
        assert rules.claims_in(raw) == {}
    for claim in ({}, {"cmd": 5, "expect": "x"}, {"cmd": "'", "expect": "x"}, {"cmd": "a", "expect": "x", "control": 3}):
        assert rules.echo_source(claim, {"a"}, lambda p: b"x") in ("", "a")


def test_vendors_are_read_from_names():
    assert vendors_named("Claude Opus <noreply@anthropic.com> agent-codex") == ["anthropic", "openai"]
    assert vendors_named("Ada Lovelace") == []


def test_a_change_too_long_to_send_is_not_called_clean():
    class Yes(Client):
        def ask(self, system, user):
            return {"text": '{"verdict": "no_concerns"}', "model": "m", "id": "1", "tokens": {}}
    c = Yes("openai", "m", "", "")
    assert review(c, "advisory", "", "", "x" * 10, "claude").status == "no_concerns"
    assert review(c, "advisory", "", "", "x" * 100_000, "claude").status == "failed"


# -- what the operator sets, and what the documents say ---------------------------------------------------------------

def test_pricing_is_off_unless_switched_on(tmp_path):
    (tmp_path / "plans.json").write_text('{"Payer": "company"}')
    for value in ("", "off", "ON", "1", "true"):
        s = Settings.from_env({"DONE_CHECK_PRICING": value})
        assert pricing.allowed(s, "anyone/x", private=True)
    on = Settings.from_env({"DONE_CHECK_PRICING": "on", "DONE_CHECK_PLANS_FILE": str(tmp_path / "plans.json")})
    assert pricing.allowed(on, "anyone/x", private=False) and pricing.allowed(on, "payer/x", private=True)
    assert not pricing.allowed(on, "anyone/x", private=True)


def test_the_container_command_isolates(tmp_path, monkeypatch):
    monkeypatch.setenv("DONE_CHECK_WEBHOOK_SECRET", SECRET)
    r = ContainerRunner(setup_docker_network="pypi-only")
    line = r.command(Job(tmp_path), {"x": 1}, "n")
    text = " ".join(line)
    for part in ("--rm", "--runtime runsc", "--network none", "--read-only", "--cap-drop ALL", "--memory 2048m",
                 "--pids-limit 256", ":/job:ro"):
        assert part in text
    assert SECRET not in text and "DONE_CHECK" not in text and "docker.sock" not in text
    assert "--network pypi-only" in " ".join(r.command(Job(tmp_path, setup=["x"]), {}, "n"))


def test_manifest_asks_for_least_and_the_guide_says_the_same():
    m = json.loads((ROOT / "app/manifest.json").read_text())
    assert m["default_permissions"] == {"contents": "read", "pull_requests": "read", "checks": "write"}
    guide = (ROOT / "app/DEPLOY.md").read_text()
    link = re.search(r"https://github\.com/settings/apps/new\?\S+", guide)[0]
    asked = dict(re.findall(r"[?&](contents|pull_requests|checks|metadata|issues|actions|administration)=(\w+)", link))
    assert asked == m["default_permissions"]
    assert sorted(re.findall(r"events\[\]=(\w+)", link)) == sorted(m["default_events"])


def test_every_setting_is_explained_in_the_guide():
    guide = (ROOT / "app/DEPLOY.md").read_text()
    assert [n for n in Settings.__annotations__ if "DONE_CHECK_" + n.upper() not in guide] == []


def test_the_guides_cost_is_its_own_arithmetic():
    guide = (ROOT / "app/DEPLOY.md").read_text()
    from app import cost
    assert all(line in guide for line in cost.table().splitlines())
