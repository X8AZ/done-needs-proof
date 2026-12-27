# rerun: re-run the published examples of research packages

Takes a list of packages, finds every example the project publishes with a stated output, runs each one
against the latest release in a fresh environment, and records what happened as one row per stated output.
Every number in a report re-counts from that file of rows.

## Files

| File | What it is |
|---|---|
| `build_list.py` | Builds `packages.jsonl` from registries (how each package was chosen is in the row) |
| `packages.jsonl`, `packages.meta.json` | The list, and how it was built |
| `published_examples.jsonl`, `count_published.py` | One row per listed package: how many stated outputs it publishes; and the count |
| `extract.py` | Finds examples with a stated output in README and documentation text; executes nothing |
| `rig.py` | The entry point: per package fetch, extract, install, sandboxed run, grade |
| `runner.py` | The only code that runs next to the package, inside the sandbox |
| `classify.py` | The grading rules; each row records the rule that fired |
| `report.py` | Re-counts every headline number from `results.jsonl` |
| `make_claims.py`, `claims.json` | The headline numbers as claims for `done_check.py` |
| `handcheck.py` | Picks the rows for a hand-check |
| `trial_27.txt` | The 27 packages of the first trial, kept out of the sample |
| `sample/` | Results of the proof run, and the hand-check |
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
Changelogs, release notes, archived pages and design proposals are skipped on purpose: they describe other
versions. Authors' own marks are honoured: doctest options, and pytest-doctestplus's `FLOAT_CMP`,
`IGNORE_OUTPUT`, `SHOW_WARNINGS`, `REMOTE_DATA` and `doctest-skip` directives.

## How one package is run

1. Fresh `uv` environment; `name==version` from the list; wheels only (no build script ever runs as root);
   dependencies as resolved at run time, and the full resolved set is recorded. Python 3.13, then 3.12, then
   3.11 if the release does not install on the newer one.
2. If the examples import one of a short allowlist of common scientific modules that the package does not
   depend on (numpy, pandas, matplotlib, ... see `EXTRAS` in `rig.py`), it is added and recorded as added.
   So is a module that turns out to be missing and that the release itself declares as an optional dependency.
   The examples then run again with it, unless the runs so far took more than half the package's time limit.
3. The examples run with `unshare --net --pid --mount`: no network, a throwaway uid (61000 + worker slot),
   a private mount table in which `/tmp`, `/home`, `/dev/shm` are empty and only the package's own work folder
   is visible (read-only environment, a 512 MB writable home), a cgroup memory limit (4 GB) and process
   limit, 30 s per example, 150 s per source file, 600 s per package, one BLAS/OpenMP thread.
4. One namespace per source file, statements in reading order, output captured at file-descriptor level.
   Up to three kinds of pass over a page:
   - the transcript as published;
   - if anything failed or did not match and the page also has python code blocks without prompts: the page
     again with those blocks run in their place, as a reader would follow it. The rig accepts this as the
     published example (`page_code_blocks_used` in the row);
   - if names are still undefined: the page again with an import that defines them. An import written in the
     page's own prose counts as published (`stated_definitions_used`). A guessed one never makes a row
     "reproduce": the row stays an error, `omitted_import`, with the second result under `repair`.
   A statement that depends on an earlier failed one inherits its reason (`cascade_from_earlier_failure`), and
   an attempt to use the network is noted even when the library swallows the error (`needs_network`).
   A page with an output that differs is then run once more in a new process with another hash seed. What
   changes between the two runs is `nondeterministic`; the other rows carry `same_in_a_second_run`.
5. The environment is deleted.

## The row

`status` is one of `exact`, `tolerance`, `differs`, `errors`, `not_run`. `rule` names the rule in
`classify.py` that decided it. For `differs` and `errors`, `kind` keeps the harmless apart from the rest:

| kind | meaning |
|---|---|
| `cosmetic` | same value, different text: repr change, whitespace, quote style, an import the page omits, a Python 2 `print` |
| `small_drift` | decimals moved by at most 1 part in 100,000, or noise around zero: real, rarely of consequence |
| `result` | a number, a value or the behaviour changed |
| `nondeterministic` | a second run printed something else again; or unseeded random numbers or the clock upstream, or the author marked the output as not compared |
| `environment` | the stated output shows a path of the author's machine, or lists its files |
| `incomplete` | the page never defines a name the example uses, and no import supplies it |
| `unclassified` | the text changed and no rule here can say which of the above it is |

`tolerance` means every number agrees within rtol 1e-6, or to the digits the shorter side prints (rounded or
cut off), or within rtol 1e-5 where the author wrote `FLOAT_CMP`; integers must match exactly. `not_run` always
carries the reason as its rule: a module, file, program, system library, credential or the network it needs,
the author's skip mark, a limit of the rig, or a release that did not install.

PyPI answering 429 is never a result: all workers wait and probe until it answers again, and a package that
still could not be fetched goes to `OUT/failed/`, not `OUT/done/`, so the next start of the same command tries it.

## Limits (measured on the sample; see `sample/HANDCHECK.md`)

Stated in the hand-check file rather than here, so they are tied to rows that can be looked at.
