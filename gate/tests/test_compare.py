"""The before/after count. The published log is real; every other log here is made up and only tests the arithmetic."""

import json
import subprocess
import sys

from kit import GATE

LOG = GATE.parent / "examples" / "board_review_log.json"


def run(*args):
    return subprocess.run([sys.executable, str(GATE / "compare.py"), *map(str, args)], capture_output=True, text=True, encoding="utf-8")


def made_up(tmp_path, name, rows, **more):
    path = tmp_path / name
    path.write_text(json.dumps({"rows": [dict(zip(("ticket", "verdict", "at", "handed_in_by"), r)) for r in rows], **more}), encoding="utf-8")
    return path


def test_the_published_log_gives_the_published_numbers():
    got = json.loads(run(LOG, LOG, "--json").stdout)["before"]
    assert (got["decisions"], got["sent_back"], got["tickets"], got["never_sent_back"], got["days"]) == (83, 50, 47, 20, 4)
    assert got["people"] == {"Builder (Cursor)": [8, 13], "Chief of Staff (Claude)": [36, 49], "Inspector General (Codex)": [0, 4],
                             "Operations (Hermes)": [6, 15], "board (CJ)": [0, 2]}


def test_a_small_log_counted_by_hand(tmp_path):
    before = made_up(tmp_path, "b.json", [("T-1", "changes_requested", "2026-12-01T09:00:00Z", "A"), ("T-1", "approved", "2026-12-02T09:00:00Z", "A"),
                                          ("T-2", "approved", "2026-12-02T10:00:00Z", "B"), ("T-3", "changes_requested", "2026-12-02T11:00:00Z", "A")])
    after = made_up(tmp_path, "a.json", [("T-3", "approved", "2026-12-11T09:00:00Z", "A"), ("T-4", "approved", "2026-12-12T09:00:00Z", "A")], missing_file_reports=0)
    got = json.loads(run(before, after, "--json").stdout)
    b, a = got["before"], got["after"]
    assert (b["decisions"], b["sent_back"], b["tickets"], b["first_time"], b["new"], b["approved"], b["days"], b["per_day"]) == (4, 2, 3, 1, 3, 2, 2, 1.0)
    assert (a["decisions"], a["sent_back"], a["approved"], a["per_day"]) == (2, 0, 2, 1.0)
    text = run(before, after).stdout
    assert "Target 1, under 20% sent back: MET" in text and "the interval reaches 20%" in text and "Target 2, no fewer tickets approved per day: MET" in text


def test_a_ticket_first_sent_back_before_the_window_is_not_a_first_time_approval(tmp_path):
    rows = [("T-1", "changes_requested", "2026-12-01T09:00:00Z", "A"), ("T-1", "approved", "2026-12-05T09:00:00Z", "A")]
    path = made_up(tmp_path, "x.json", rows)
    got = json.loads(run(path, path, "--before", "2026-12-04:2026-12-06", "--json").stdout)["before"]
    assert (got["first_time"], got["new"], got["approved"], got["never_sent_back"]) == (0, 0, 1, 1)


def test_it_says_when_the_comparison_is_unfair(tmp_path):
    text = run(LOG, LOG, "--after", "2026-11-26:2026-11-28").stdout
    assert "windows overlap" in text and "not equally long" in text and "NOT MET" in text


def test_unusable_files_are_refused(tmp_path):
    assert run(LOG, tmp_path / "none.json").returncode == 2
    assert run(LOG, made_up(tmp_path, "e.json", [])).returncode == 2
    assert run(LOG, LOG, "--after", "2026-12-24").returncode == 2


def test_nothing_here_reads_the_gates_own_log():
    text = (GATE / "compare.py").read_text(encoding="utf-8")
    assert "log.jsonl" not in text and "done_gate" not in text and "DONE_GATE" not in text
