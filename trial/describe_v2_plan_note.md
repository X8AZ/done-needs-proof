# Text for the analysis plan: model-written bug reports, version 2

For the maintainer of `ANALYSIS_PLAN.md`. Sections 2, 3, 6 and 12 describe version 1 (`describe-v1`). Replace what
they say about model-written reports with the text between the lines. Nothing here comes from a trial run.

---

**Model-written reports (`description_source: model:claude-opus-5-6/describe-v2`).** A bug without an original report
gets one written by `claude-opus-5-6`, which sees the fix, its tests and the commit message and is told to write only
what a user of the public interface can see: what they ran, what happened, what they expected, with one runnable
example; no cause, no place, no design (`prompts/describe.md`). Each draft must pass three checks. (1) A word check: no
code of the fix, no name it introduces unless the tests use it, no private name, no path, no mention of tests; ordinary
words and the library's documented names are allowed. (2) The example is run in the sandbox on the unfixed and on the
fixed code; if it does not show the problem the draft goes back once (`example_shows_problem` records the result; empty
where the environment is missing). (3) A second call of `claude-opus-5-6`, in a session of its own, sees the fix, the
tests, the draft and the example's output (`prompts/judge_report.md`) and says whether the report gives away the cause,
place or design of the fix (none / hint / gives it away), which tested behaviours it leaves out, and whether a user
would plausibly have written it. A draft passes only with "none", nothing left out, and plausible. Otherwise it goes
back to a new writer session with the reasons, up to three drafts (one more only to repair an example). If the last
draft's only fault is a "hint", it is kept with `report_hint: true`; a report that gives the fix away is never used.
The verdict is stored with each report.

**Bugs left out for want of a fair report.** A bug is dropped, with the reason in its row, when its tests require
something no user could ask for without dictating the repair (`not_describable`), when the change has no visible effect
(`not_a_bug_report`), or when no draft passes (`judge_rejected`, `leak_rejected`). This is decided before the queue is
built, without any run of an agent, and is the same for all arms. Their number is reported per codebase and reason.
They are not a random part of the bugs: fixes that add helpers or change internal objects are over-represented, so the
results speak for bugs a user could have reported. Version 1 reports are never used.

**Split by `report_hint`.** Beside the split by who wrote the report, results on model-written reports are shown
separately for `report_hint` true and false. The split is descriptive. If the effect of the skill among reports without
a hint differs in sign from the pooled effect, the text says so next to the headline.

**Limits.** Writer and judge are the same model, so a leak neither recognises as one stays in. The judge's line between
"none" and "hint" is not sharp: the same kind of sentence was let through in one draft and rejected in another. The
judge sees what the tests check only as far as the diff shows it. Model-written reports are more complete and tidier than
real ones, and always have a working example; by the judge's standard none of five original reports would have passed
(three give the fix away, four leave out something the tests check). The two kinds of report are therefore never
compared as if they were equally hard.

---

## What was tested (28 December 2026, development codebases only)

Files: `results/describe_v2/`. Counts: `python -m trial.describe summary trial/results/describe_v2/reports_*.jsonl`.

- 12 bugs without an original report, chosen by hash from pint, xarray, MDAnalysis, scikit-image and seaborn, written
  three times while the prompts were being corrected on these same bugs. With the final prompts: 8 of 12 first answers
  accepted, 3 of 3 second drafts, 1 bug declared not describable; no report flagged as a hint; all 11 examples show the
  problem. $0.19 and 51 seconds per bug, judge included. These rates may be better than on bugs the prompts never saw.
- The judge alone, final prompt: the two known bad xarray reports rejected (`db05b4a9fd` gives it away, `b4210c3c05`
  hint); all six accepted reports into which a fault was planted by hand rejected (four reworded leaks, two missing
  behaviours); all five original reports rejected, for the reasons above.
- The prompts were changed twice: after a report on `meijering` had isolated the faulty default for the engineer, and
  after a report on eigenvector signs that dictated a new helper function was rejected twice and then let through.
  Now a rejection that comes with "no wording could be fair" ends the attempts.

## What the rest of the rig needs

- `run_queue.py` should copy `report_hint` (and `example_shows_problem`) from the picked report into the result row, and
  `analyze.py` needs the split. Neither is done here; both files belong to another job.
- `README.md`, "Otherwise: a model-written one", still describes version 1.
