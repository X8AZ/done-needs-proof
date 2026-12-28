# mdtraj #2217: `Topology.join` on an empty topology with `keep_resSeq=False`

**Check it in two minutes** (needs `uv` and `git`; downloads the mdtraj 1.11.2 wheel, compiles nothing):

    uv run --no-project --python 3.13 --with mdtraj==1.11.2 python check_patch.py

It runs `reproduce.py` on 1.11.2 as released, then on a copy with `patch.diff` applied:

| Left topology | Before | After |
|---|---|---|
| has residue 7 | 7, 8 | 7, 8 |
| empty (the report) | `IndexError: list index out of range` | 1 |
| has residue 7 with no atoms | `IndexError: list index out of range` | 7, 8 |

**The project's own tests** (all of `tests/`, commit `6e1a2ee1f36e`, Python 3.13, Linux):

| | Passed | Failed | Skipped | Expected failures |
|---|---|---|---|---|
| Before | 1030 | 0 | 92 | 61 |
| After | 1031 | 0 | 92 | 61 |

No test changed outcome. The one extra pass is the new regression test, which fails without the fix.
`python compare.py` recounts this from the outcome of every test, in `outcomes.json`.

## Cause and fix

`join` found the last residue number through the last atom, `out.atom(-1)`, and an empty topology has no atoms. The
patch asks for the last residue instead, and starts from 1 if there is none. It changes one line of code and its
comment, and adds one test.

## What to decide or know before merging

- **Starting at 1 is a choice.** It is what our summary of the report asks for. The docstring does not cover this case,
  and `add_residue` without a number counts from 0.
- **One other result changes.** If the left topology ends in a residue without atoms, which `delete_atom_by_index` can
  leave behind, numbering now continues from that residue. Example: residues 1 and 2, with the only atom of 2 deleted,
  joined to itself gave 1, 2, 2, 3 and now gives 1, 2, 3, 4. This matches the docstring ("continue from the last
  resSeq of this topology").

## What this does not show

- Skipped tests are not passes. Several need programs we did not have, such as VMD, pymol and cpptraj.
- One Python version on one platform. The compiled parts came from the 1.11.2 wheel; their sources are the same as at
  this commit. The example notebooks were not run.
- We worked from a summary of the issue, not the issue page. Read the page before sending anything.
- Nobody but the author has reviewed the patch.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

`.github/CONTRIBUTING.rst` says nothing about AI-written patches. It asks for tests (without them the project "will
probably refuse your pull-request"), PEP 8, and no reformatting of unrelated code. The patch includes a test, and
`ruff` with the project's settings reports nothing on the two files. The guide puts tests in `mdtraj/tests/`; they now
live in `tests/`, so the new one is there.
