# rerun: re-run the published examples of research packages

Takes a list of packages, finds every example the project publishes with a stated output, runs each one
against the latest release in a fresh environment, and records what happened as one row per stated output.
Every number in a report re-counts from that file of rows.

## Files

| File | What it is |
|---|---|
| `build_list.py` | Builds `packages.jsonl` from registries (how each package was chosen is in the row) |
| `packages.jsonl`, `packages.meta.json` | The list, and how it was built |
| `extract.py` | Finds examples with a stated output in README and documentation text; executes nothing |
| `rig.py` | The entry point: per package fetch, extract, install, sandboxed run, grade |
| `runner.py` | The only code that runs next to the package, inside the sandbox |
| `classify.py` | The grading rules; each row records the rule that fired |
| `report.py` | Re-counts every headline number from `results.jsonl` |
| `trial_27.txt` | The 27 packages of the first trial, kept out of the sample |
| `sample/` | Results of the proof run, the hand-check, and `claims.json` for `done_check.py` |
| `tests/` | Tests for the extractor, the rules and the grader |

## The full run

```
python3 rerun/rig.py run --packages rerun/packages.jsonl --out /path/to/scratch/full --jobs 2
python3 rerun/report.py --run /path/to/scratch/full
```

Needs Linux, root, `uv`, `git`, `unshare`, `setpriv`, and the cgroup-v1 memory controller. It is unattended and
resumable: each finished package is one file under `OUT/done/`; kill the run, start the same command again
and it continues. `OUT/run.log` has one line per package. Everything large (environments, the run's own uv
cache) lives under `--out` and is deleted or capped as the run goes (`--cache-max-gb`, `--min-free-gb`).

## What counts as a published example with a stated output

- the README as published on PyPI for that exact release (the long description), and
- the documentation text files (`docs/`, `doc/`, `documentation/`; `.rst`, `.md`, `.txt`) shipped in the sdist,
  or, when the sdist ships none, read from a shallow git clone of the repository at the release tag;
- in those: `>>>` transcripts, IPython `In [n]:` / `Out[n]:` transcripts, and Sphinx `testcode` / `testoutput` pairs.

Not read, and counted per package so the gap is visible: notebooks, code blocks whose output is given in a
comment or in prose, figures, numbers in running text, module docstrings, documentation websites.
Changelogs and release notes are skipped on purpose: they show the output of old versions.

## How one package is run

1. Fresh `uv` environment; `name==version` from the list; wheels only (no build script ever runs as root);
   dependencies as resolved at run time, and the full resolved set is recorded. Python 3.13, then 3.12, then
   3.11 if the release does not install on the newer one.
2. If the examples import one of a short allowlist of common scientific modules that the package does not
   depend on (numpy, pandas, matplotlib, ... see `EXTRAS` in `rig.py`), it is added and recorded as added.
3. The examples run with `unshare --net --pid --mount`: no network, a throwaway uid (61000 + worker slot),
   a private mount table in which `/tmp`, `/home`, `/dev/shm` are empty and only the package's own work folder
   is visible (read-only environment, a 512 MB writable home), a cgroup memory limit (4 GB) and process
   limit, 30 s per example, 150 s per source file, 600 s per package, one BLAS/OpenMP thread.
4. One namespace per source file, statements in reading order. If a statement fails with NameError for a
   name the transcript never defines and an import can be guessed, the source is run a second time with
   that import added; the row keeps the as-published verdict and records the second run under `repair`.
5. The environment is deleted.

## The row

`status` is one of `exact`, `tolerance`, `differs`, `errors`, `not_run`. `rule` names the rule in
`classify.py` that decided it. For `differs` and `errors`, `kind` says whether the rule could tell what
sort of change it is: `cosmetic` (same value, different text: repr change, whitespace, quote style, an import
the transcript omits), `result` (a number, a value or the behaviour changed), `nondeterministic` (unseeded
random numbers or the clock upstream), or `unclassified` (the text changed and no rule can say which).
`tolerance` means every number agrees within rtol 1e-6, or to the digits the shorter side prints; integers
must match exactly. `not_run` always carries the reason as its rule.

## Limits (measured on the sample; see `sample/HANDCHECK.md`)

Stated in the hand-check file rather than here, so they are tied to rows that can be looked at.
