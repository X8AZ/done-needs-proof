# Text for the analysis plan: which bug report an agent gets

For the maintainer of `ANALYSIS_PLAN.md`. Sections 2, 3, 6 and 12 describe version 1 (`describe-v1`). Replace what
they say about bug reports with the text between the lines. Nothing here comes from a trial run.

---

**One bar for every report, applied before any run.** The judge described below also reads every original report
(`description_source: issue`), with the fix and the tests. An original is used, word for word, if it neither gives the
fix away nor hints at it and leaves out no tested behaviour that does not follow from it. Whether a user would have
written it is not asked, and its example need not run. The verdict and the reasons are in `tasks/CODEBASE.screen.jsonl`
(`passes`, `failed_because`: `leak`, `missing` or both). If the original fails, the bug gets a model-written report like
a bug without an original; the writer does not see the original, and the row records why it failed
(`original_failed_because`). If that fails too, the bug is left out. The report is the same for every arm. Where a
changed test file cannot be imported before the fix, writer and judge are told so: a name the report does not ask for
then counts as a missing behaviour, and if no report could fairly mention it the bug is left out.

**Model-written reports (`description_source: model:claude-opus-5-6/describe-v2`).** A bug without an original report
that passed gets one written by `claude-opus-5-6`, which sees the fix, its tests and the commit message and is told to write only
what a user of the public interface can see: what they ran, what happened, what they expected, with one runnable
example; no cause, no place, no design (`prompts/describe.md`). Each draft must pass three checks. (1) A word check: no
code of the fix, no name it introduces unless the tests use it, no private name, no path, no mention of tests; ordinary
words and the library's documented names are allowed. (2) The example is run in the sandbox on the unfixed and on the
fixed code; if it does not show the problem the draft goes back once (`example_shows_problem` records the result; empty
where the environment is missing). (3) A second call of `claude-opus-5-6`, in a session of its own, sees the fix, the
tests, the draft and the example's output (`prompts/judge_report.md`) and says whether the report gives away the cause,
place or design of the fix (none / hint / gives it away), which tested behaviours it leaves out, and whether a user
would plausibly have written it. A draft passes only with "none", nothing left out, and plausible. Otherwise it goes
back to a new writer session with the reasons, up to three drafts (one more only to repair an example). A report that
gives the fix away or only hints at it is never used. The verdict is stored with each report.

**Bugs left out for want of a fair report.** A bug is left out, for all arms, when no fair report exists:
`not_describable` (the writer or the judge says that the tests require something no user could ask for without dictating
the repair, or the last draft still hints at the fix or gives it away; `left_out_because` says which),
`not_a_bug_report` (no visible effect), `judge_rejected` (the last draft leaves out a tested behaviour or is not
plausible) or `leak_rejected` (the last draft fails the word check). This is decided before the queue is built, without
any run of an agent. How many are left out is reported per codebase and reason. Version 1 reports are never used.

**Limits.**

- The same model writes and judges, so a leak it does not recognise stays in. Its line between "none" and "hint" is not
  sharp: the same kind of sentence was let through in one draft and rejected in another.
- Written reports are tidier and more complete than originals, and come with an example that was run.
- The bugs left out are not a random part: fixes that add helpers or change internal objects are over-represented. The
  results speak for bugs a user could have reported.
- Some written reports ask for an exact message wording, because the tests need it.
- Few originals pass (2 of the 15 tried), so most bugs get a written report. Results are reported separately for the two
  (the split by who wrote the report); the group with originals will be small.
- The judge calls a report a leak when the reporter names the faulty function or guesses the mechanism correctly. A human
  reader let some of these pass. Real reporters do write such things, so the reports used are harder than the average
  real one, equally for all arms.

---

## What was tested on written reports (28 December 2026, development codebases only)

Files: `results/describe_v2/`. Counts: `python -m trial.describe summary trial/results/describe_v2/reports_*.jsonl`.

- 12 bugs without an original report, chosen by hash from pint, xarray, MDAnalysis, scikit-image and seaborn, written
  three times while the prompts were being corrected on these same bugs. With the final prompts: 8 of 12 first answers
  accepted, 3 of 3 second drafts, 1 bug declared not describable; all 11 examples show the
  problem. $0.19 and 51 seconds per bug, judge included. These rates may be better than on bugs the prompts never saw.
- The judge alone, prompt of that day's first version (`886df801fc867df4`): the two known bad xarray reports rejected (`db05b4a9fd` gives it away, `b4210c3c05`
  hint, which now also leaves a bug out); all six accepted reports into which a fault was planted by hand rejected (four reworded leaks, two missing
  behaviours); all five original reports rejected, for the reasons above.
- The prompts were changed twice: after a report on `meijering` had isolated the faulty default for the engineer, and
  after a report on eigenvector signs that dictated a new helper function was rejected twice and then let through.
  Now a rejection that comes with "no wording could be fair" ends the attempts.
- After these runs the rule for a last draft was tightened: "hint" no longer passes. No report in the final run was
  accepted with a hint, so the counts stand. The rows in `results/describe_v2/` still carry the dropped field
  `report_hint`, false in every one.

## What was tested on original reports (28 December 2026)

Files: `results/describe_v2/screen_*_run_{1,2}.jsonl`; the reader's verdicts: `results/break_in/report_review.jsonl`.
Run 2 is the final judge prompt (`63a2229226e34785`).

| 15 originals, final prompt | judge passes | judge rejects |
|---|---|---|
| reader: fair (5) | 2 | 3 |
| reader: gives the fix away (3) | 0 | 3, all as leaks |
| reader: too vague (7) | 0 | 7, all for a missing behaviour, 2 also as leaks |

Agreement on pass or fail: 12 of 15 (run 1: 11 of 15). $0.084 and 19 seconds per report. The three differences, read
again against the fix by the author of the judge prompt:

- `MDAnalysis-3189d484fa`: names the private function and the faulty assignment in it. The judge is right.
- `uncertainties-9b1844dc69`: links the lines, names both functions and asks to move them to module level, which is the
  fix. The judge is right.
- `uncertainties-19865cc0e8`: the reporter guesses, correctly, that a common power of ten is factored out. The judge
  calls it a hint, which is what its rule says; but the traceback leads there in one step, so the reader's "fair" is
  also defensible.

Between the runs one rule was added, after `xarray-7e4b43b55d` ("descending just returns the reversed output of
ascending") had been rejected: a relation between public results that anyone can see is not a leak. So the agreement was
reached on the reports the prompt was adjusted on, and is not an independent test. No behaviour the judge listed as
missing in run 2 follows obviously from its report, except perhaps in `uncertainties-9b1844dc69`, which prefers nan only
weakly and fails for its leaks anyway. The two known bad reports and the six planted faults were rejected in both runs.

The whole command was run on uncertainties (`tasks/lmfit_uncertainties.screen.jsonl`, `.descriptions.jsonl`): 3 originals
screened, 0 pass; 2 written reports accepted, 1 bug not describable (its tests import two new functions). The verdicts
are the same as in run 2.

Written reports accepted before this change (MDAnalysis 10, seaborn 2) were judged with the earlier prompt; the hash is in
each row. They were not judged again.
