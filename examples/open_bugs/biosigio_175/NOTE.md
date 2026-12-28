# biosigio #175: a channel labelled `BDF Annotations` gives a BDF file that cannot be opened

**Check it** (needs `uv`, `git` and a C compiler: pyedflib had no wheel for Python 3.13 on our machine):

    uv run --quiet --no-project --python 3.13 --with 'biosigio @ git+https://github.com/neuromechanist/biosigio@547f6f03cf3af91194a2e0a30316ab99a6acfc29' --with numpy==2.5.5 --with pyedflib==0.1.42 python check_patch.py

It runs `reproduce.py` with `main` (`547f6f03cf3a`), then with a copy that has `patch.diff` applied.

| Channel label, format | Before | After |
|---|---|---|
| The report: `BDF Annotations` in BDF, `EDF Annotations` in EDF | written, but **pyedflib cannot open it** | `ValueError` naming the channel |
| `EDF Annotations extra` in EDF (stored cut to 16 characters) | **cannot be opened** | `ValueError` |
| ` BDF Annotations`, with a leading space, in BDF (the writer drops the space) | **cannot be opened** | `ValueError` |
| `BDF Annotations` in EDF, `EDF Annotations` in BDF | reads back | the same |
| Near misses: `EDF Annotation`, `BDF annotations` | reads back | the same |
| 8 files with other labels, some of them cut and numbered | | the same bytes after the first 256 (which hold the date) |

**The project's own tests** (the whole suite): 1477 passed, 45 skipped, 3 expected failures before; 1481 passed,
45 skipped, 3 expected failures after; none failed. The 4 extra passes are the cases of the new test, and all 4 fail
without the fix. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

An EDF+ or BDF+ file has no other mark for its annotations signal than its label. A data channel stored under that
label is read as annotations, and its header does not fit.

The patch (`biosigio/exporters/edf.py`, 14 lines in and 1 out, which is moved, and one test) compares each
label as it will be written with the format's reserved one, and raises before the output file is opened. So a refused
export also leaves an earlier file at that path alone. The message says to rename the channel.

## For the maintainer to decide

- **Refuse or rename.** The report accepts either and suggests a `ValueError` when a label equals the reserved one of
  the format being written, which is what the patch does. The patch was written without having seen that suggestion. The
  exporter does rename labels that collide once cut, with a warning, so renaming would also fit.
- **The other format's label is still allowed**, because the report says it reads back, and with pyedflib it does.
  But MNE 1.13.2 could not open those files either: it treats both labels as annotations in both formats. biosigio's own
  fallback reader (`_edf_tolerant.py`) also skips both labels. Refusing both in both formats would be a small change to
  the check, its message and the new test.
- With `format="auto"` the check comes after the signal analysis, because the format is not known before it.
- **The message says to rename the channel, but `Recording` has no method for that**, and neither has the command line.
  An EDF file with a channel `BDF Annotations` can no longer be turned into BDF by `convert` or `lowres`: they now stop
  with exit code 4, where they reported success and wrote a file that could not be opened.
- Two open pull requests, #176 and #177, change the same function. The patch applies on top of each without conflict.

## What this does not show

- Not covered: a label with a NUL character at the end (`"EDF Annotations\x00"`) is still written and cannot be opened.
  One with a no-break space at the end or a tab at the start is now refused, though its file could be read.
- The 45 skips are not passes: 19 need a downloaded recording, 1 a local one, 15 a user other than root, and the rest
  depend on the MNE version, an installed command or the fixture, or are switched off by the project.
- One platform: Linux, Python 3.13, pyedflib 0.1.42. The signals in `reproduce.py` are made up, as in the report.
- The issue was read through a page-reading model, not word for word.
- No person has reviewed this. A second AI agent, which did not write the patch, ran everything again in a fresh clone
  and tried 17 more inputs: `python check_patch.py review_inputs.py`, in the environment above. 9 of the 14 that count
  were wrong before and none after; the other 3 are the labels in the first point.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

The repository has no rule on AI-written patches in the files we searched. `AGENTS.md` asks coding agents for no AI
attribution in commits, so say it in the pull request text instead. It also asks for:

- a patch version bump and a changelog entry with every behaviour change. **Neither is in this patch**, as the
  number is the maintainer's to pick;
- tests on real recordings, without fake data. The new test uses the file's own helper, which writes a small Trigno CSV
  with made-up samples, as the tests next to it do.

The issue was opened by the maintainer, who may already plan a fix.
