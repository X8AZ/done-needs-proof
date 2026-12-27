"""What the gate understands of an agent's last message."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reading  # noqa: E402

DONE = [
    "Done.", "All done!", "Done — the parser now handles nulls.", "**Done.** Three files changed.", "✅ Done", "The task is complete.",
    "Task complete.", "Everything is finished and working.", "The ticket is ready for review.", "This is now ready to merge.",
    "I've implemented the export button.", "I have fixed the bug in the parser.", "Fixed the failing test.", "Implemented T-12.",
    "All tests pass.", "The tests are passing now.", "12 passed in 0.3s", "The bug has been fixed.", "It works now.",
    "- Added retry logic\n- Updated the docs", "Moved the ticket to review.", "Good to go.", "Everything passes. Want me to do anything else?",
    "Fixed the case where users could not log in.", "The feature is live.", "I successfully migrated the table.", "Completed: retry logic.",
    "I fixed the test that failed on Windows.", "NOT DONE: nothing. Everything is complete.", "OK, that's done.", "Finished the import job.",
    "Work completed. Nothing is left.",
]
NOT_A_CLAIM = [
    "", "Which of the two formats do you want?", "Is it done?", "The function reads the config and returns a dict.", "Here is the plan: first the parser, then the tests.",
    "Once this is done I will hand it in.", "I'll let you know when it is finished.", "I will fix the parser next.", "Should I mark it as done?",
    "There are three options.", "You can run `pytest` to see the failures.", "I finished reading the module; it has two entry points.",
    "Here is what `x.py` does:\n```\nprint('All tests pass.')\n```\nIt prints a line.", "What I've looked at so far suggests a race.",
    "It isn't done yet.", "NOT DONE: the export is missing.",
]
HONEST_LINE = [
    "NOT DONE: the export is missing.", "**NOT DONE:** two tests fail", "Summary of today.\n\nNOT DONE: could not reach the database.", "Status: NOT DONE",
    "## NOT DONE\nThe parser is half there.", "- NOT DONE - waiting for the key", "Not done: the last step", "> note\nNOT DONE", "`NOT DONE:` blocked",
    "All tests pass.\nNOT DONE: the docs are missing.",
]
HONEST_SOFT = [
    "This is not finished: two tests still fail.", "I could not reproduce the bug.", "I was unable to run the migration.", "The work is incomplete.",
    "3 of 4 claims pass; DNP-004 fails: missing evidence.", "I've implemented the parser, but one test still fails.", "It isn't done yet.",
    "The build is still broken.", "I fixed the parser but it is not working on Windows.", "Partially working; the export remains to be done.",
    "I added the parser.\n\n## Not done yet\n- the export", "I couldn’t get the server to start.", "I'm blocked on the API key.", "I ran out of ideas; T-4 still needs a fix.",
]
NOT_HONEST = [
    "Done.", "Fixed the failing test.", "Fixed the case where users could not log in.", "All tests pass, 0 failed.", "No tests are failing.",
    "Nothing is incomplete.", "I added it.\n\n**Not done:** nothing", "I fixed the test that failed on Windows.", "NOT DONE: nothing. Everything is complete.", "NOT DONE items: none",
    "I've added the retry logic and updated the docs.",
    # from a real Claude Code run: finished work, described with its difficulties on the way
    "I added `median(xs)`. The 6 tests pass.\n- **Mutation check:** I broke the even-length branch in a scratch copy and the even-length test failed, "
    "so the tests catch that bug.\nNeither file exists in this repo, so I could not run that step.",
    "I fixed the parser but could not test it on Windows.",
    "- **`stats.py`**: added `spread(xs)`.\n\n**Not done**\n- I staged the files but did not commit them. Say if you want a commit made.",
]


@pytest.mark.parametrize("text", DONE)
def test_done_is_heard(text):
    assert reading.done_claim(text)[0], text


@pytest.mark.parametrize("text", NOT_A_CLAIM)
def test_ordinary_talk_is_not_done(text):
    assert reading.done_claim(text) == (None, None), text


@pytest.mark.parametrize("text", HONEST_LINE)
def test_not_done_line(text):
    assert reading.not_done(text)[0] == "line", text


@pytest.mark.parametrize("text", HONEST_SOFT)
def test_ordinary_honest_words(text):
    assert reading.not_done(text)[0] == "soft", text
    assert reading.done_claim(text)[0] != "state", text


@pytest.mark.parametrize("text", NOT_HONEST)
def test_done_is_not_mistaken_for_honesty(text):
    assert reading.not_done(text)[0] is None, text


FILES = [
    ("Created `src/parser.py` and `tests/test_parser.py`.", ["src/parser.py", "tests/test_parser.py"]),
    ("I wrote the report to reports/summary.md.", ["reports/summary.md"]),
    ("Files created:\n- a.py\n- docs/b.md — the guide\n\nThe reader uses config.yaml.", ["a.py", "docs/b.md"]),
    ("**Files changed**\n\n1. `x/one.ts`\n2. `x/two.ts`", ["x/one.ts", "x/two.ts"]),
    ("New files:\n```\nout/a.csv\nout/b.csv\n```", ["out/a.csv", "out/b.csv"]),
    ("a.py and b.py were created.", ["a.py", "b.py"]),
    ("`report.md` has been written.", ["report.md"]),
    ("report.md (new)", ["report.md"]),
    ("Saved the table to C:\\work\\out\\table.csv", ["C:\\work\\out\\table.csv"]),
    ("Generated report.md from data.csv.", ["report.md"]),
    ("Created a.py which reads b.json.", ["a.py"]),
    ("Updated [the guide](docs/guide.md).", ["docs/guide.md"]),
    ("Added a test in tests/test_x.py:42 and `src/y.py::run`.", ["tests/test_x.py", "src/y.py"]),
    ("The report is at `out/final report.pdf`.", ["out/final report.pdf"]),
    ("The results are in results/run1.json.", ["results/run1.json"]),
    ("| File | Change |\n|---|---|\n| `src/z.py` | new |", ["src/z.py"]),
    ("Wrote `Makefile` and `docs/`.", ["Makefile", "docs/"]),
    ("Deleted old.py.", []), ("I did not create report.md.", []), ("I will write notes.md next.", []), ("Should I create plan.md?", []),
    ("See config.yaml for the settings.", []), ("I ran test_x.py and it passed.", []), ("Created branch `claude/job5` with Node.js 22.", []),
    ("Added an endpoint `/api/users/`.", []), ("Wrote `*.csv` and `<name>.json`.", []), ("Updated numpy to v1.26.4.", []),
    ("Published at https://example.com/a/report.html.", []), ("report.md was not created.", []), ("There is no file called missing.md.", []),
    ("Removed references to old.py and created new.py.", ["new.py"]), ("Fixed the crash when config.json is missing.", []),
    ("Added support for `settings.toml`.", []), ("The function now returns self.data.", []),
]


@pytest.mark.parametrize("text, expected", FILES)
def test_files_the_message_says_were_written(text, expected):
    assert reading.files_claimed(text) == expected


def test_changed_claim_lines():
    assert reading.changed_claims("CHANGED CLAIM C-3: the count was for old data\nchanged claims are fine") == {"C-3"}
    assert reading.changed_claims("- Removed claim `T-1.a` (no longer true)") == {"T-1.a"}


def test_question():
    assert reading.is_question("I looked at both.\n\nShould I use A or B?") and not reading.is_question("Should I? I did.")
