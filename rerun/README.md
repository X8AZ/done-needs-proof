# rerun: re-run the published examples of research packages

Takes a list of packages, finds every example the project publishes with a stated output, runs each one
against the latest release in a fresh environment, and records what happened as one row per stated output.
Every number in a report re-counts from that file of rows.

The full run over 2,000 packages is finished: **[RESULTS.md](RESULTS.md)** has the figures, the findings and the limits.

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
| `RESULTS.md` | The full run in plain words |
| `full/` | The full run: one row per output (`rows.jsonl.gz`), one per package, the readers' verdicts, the plain summaries |
| `fixes/` | One draft fix per confirmed package; none has been sent |
| `pack_full.py`, `make_fixes.py`, `full_counts.py` | Make `full/`; make `fixes/`; count every figure in `RESULTS.md` |
| `unflagged.py`, `full/unflagged/` | What the tool misses: 200 outputs of unmarked packages, read without its verdict |
| `handcheck.py` | Picks the rows for a hand-check |
| `trial_27.txt` | The 27 packages of the first trial, kept out of the sample |
| `sample/` | Results of the proof run, the hand-check and the second reader's 40 rows |
| `tests/` | Tests for the extractor, the rules and the grader |

## The full run

```
python3 rerun/rig.py run --packages rerun/packages.jsonl --out /path/to/scratch/full --jobs 2 --cache-max-gb 5
python3 rerun/report.py --run /path/to/scratch/full
```

Needs Linux, root, `uv`, `git`, `unshare`, `setpriv`, and the cgroup-v1 memory controller. It is unattended and
resumable: each finished package is one file under `OUT/done/`; kill the run, start the same command again
and it continues. `OUT/run.log` has one line per package. Everything large (environments, the run's own uv
cache) lives under `--out` and is deleted or capped as the run goes (`--cache-max-gb`, `--min-free-gb`).

Expected cost, scaled up from the 200 packages of the sample: 4 to 9 hours with `--jobs 2`. The sample took 22 minutes of
wall time with an earlier version on a quieter machine and about 56 minutes with this one while three other jobs kept
the load near 30 on 4 CPUs. Rate limiting by PyPI adds to that. Disk: allow 15 GB while it runs (the cache overshoots
its cap by a package or two, plus two environments) and well under 1 GB afterwards. Time limits are wall-clock, so a
busier machine turns a few more rows into `not_run`. One CPU-bound process runs per job.

## What counts as a published example with a stated output

- the README as published on PyPI for that exact release (the long description), and
- the documentation text files (`docs/`, `doc/`, `documentation/`; `.rst`, `.md`, `.txt`) shipped in the sdist,
  or, when the sdist ships none, read from a shallow git clone of the repository at the release tag;
- in those: `>>>` transcripts, IPython `In [n]:` / `Out[n]:` transcripts, and Sphinx `testcode` / `testoutput` pairs;
- pages that type the code bare and put `>>>` before the output (`accuracy_score(y, p)`, then `>>> 0.8679`).

Of the 2,000 listed packages, 1,499 publish no such example; the 501 that do state 27,372 outputs
(`count_published.py`; `rig.py run --extract-only` makes the counts without installing anything).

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
cut off), or within rtol 1e-5 and with any spacing where the author wrote `FLOAT_CMP` (what pytest-doctestplus accepts);
integers must match exactly. `not_run` always
carries the reason as its rule: a module, file, program, system library, credential or the network it needs,
the author's skip mark, a limit of the rig, or a release that did not install.

PyPI answering 429 is never a result: all workers wait and probe until it answers again, and a package that
still could not be fetched goes to `OUT/failed/`, not `OUT/done/`, so the next start of the same command tries it.

## The sample and its hand-check

`sample/packages.jsonl` holds 200 packages drawn from the list, none of them among the 27 of the first trial; 47 publish
a stated output. They went through the same command as the full run. `sample/results.jsonl` and
`sample/packages_run.jsonl` are what `report.py` counts.

`sample/handcheck.jsonl` has 60 rows the rig marked `differs` or `errors`, picked by `handcheck.py` and judged by reading
the page they come from. There were two rounds of 30, because the first found much to fix:

| | round 1 (seed 1) | round 2 (seed 2, after the fixes of round 1) |
|---|---:|---:|
| real change | 8 | 8 |
| cosmetic | 11 | 18 |
| the page leaves something out | 3 | 3 |
| the rig's mistake | 8 | 1 |

Five rows are in both rounds. The nine mistakes had seven causes, all fixed: code above the first prompt of a block was
dropped; a `~~~` heading underline was read as a code fence; MyST `{code-block}` was not read as python; a time limit
was reported as an undefined name; a missing optional module in unusual words was called an error; a number that
depends on a step the author marked skip was called a change; `'x'` against `b'x'` was called a change. The round 2
mistake was fixed after round 2, and no third round was drawn, so the rate left over is not known: 1 in 30 is what the
second round found. The verdicts in the file (`rig_*`) are those at the time of checking; `*_now` are the present ones.

The packages whose pages the later extractor fixes read differently (astropy, gspread-formatting, lasio, traits,
numpydantic, param) were run again. Every row was graded again with the final rules.

### A second reader

`sample/second_reader.jsonl`: 40 rows drawn from the first sample results, 20 marked `differs` or `errors` and 20 `exact` or
`tolerance`, at most 3 per package in each half, none from the hand-check above. Someone who did not build the rig
judged each from the page and their own re-run, before seeing the verdict. They agreed on 31 of 40: 19 of the 20
reproducing rows and 12 of the 20 others.

Seven of the nine disagreements were the rig's mistake, all in rows marked as not reproducing. No row marked
reproducing had a wrong output, and both rows marked as a changed result were right.

| cause | rows | now |
|---|---:|---|
| The page omits an import, the rig did not find it in the package, and said "incomplete" | 2 | it looks for the class or function in the package's modules (still a guess, so never "reproduces") |
| The same, and the example also needs the author's database server | 3 | `not_run`; a failed `with x:` block now marks `x` as unusable |
| Names lost because `from x import *` failed | 1 | they take the reason the import failed for |
| Spacing the author's `FLOAT_CMP` mark accepts, called a difference | 1 (55 in the sample) | `tolerance` |

The other two are definitions, not mistakes: a difference in spacing only is `differs`/`cosmetic`, and an import written
further down the same page counts as published. Reading further rows gave two more fixes: a path like
`/path/to/my/data` counts as the author's machine, and a class of the same name from another package is not the same
class. The packages these changes can affect were run again and every row graded again. The rate that is left was not
measured on fresh rows.

## The full run's rows

`full/rows.jsonl.gz` names every package the tool ran, with the tool's own grade. A grade is not a finding: of the packages
whose marked outputs were read by hand, about four in ten were false alarms. Use `RESULTS.md` for what was confirmed.

## Limits

- Wheels only: 78 of the 2,000 packages have none, and one dependency without a wheel stops a package too. In the sample
  that is 2 of 47 packages and 80 of the not-run rows.
- Not read: notebooks, outputs given in comments or prose, docstrings, figures, websites. Most packages that "publish no
  stated output" do publish code; it just states no output in a form read here.
- Repository documentation is read only when a tag matches the release, and only for GitHub, GitLab and Codeberg.
- Examples that need the network, credentials, another program or a file that is not shipped are not run. That includes
  almost every example that downloads a model or a data set.
- A difference is measured against the latest release of the package *and* of all its dependencies. The row does not say
  which of them caused it.
- A page can omit a step in a way no rule sees, and then its rows look like a change. Read the page before reporting a
  row to anyone.
- `result` rows come in groups: one failed statement near the top of a page fails everything after it
  (`cascade_from_earlier_failure`, with `root`). Count roots, or packages, before quoting a rate.
- "Research package" is what a registry or a classifier says. The list holds about 44 nvidia-* libraries and other
  infrastructure because their authors chose a scientific classifier.
