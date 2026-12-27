# Writing a codebase recipe

A recipe is one small Python file, `trial/recipes/<owner>_<name>.py` (every character that is not a letter or a
digit becomes `_`: `lmfit/lmfit-py` is `lmfit_lmfit_py.py`). It tells the rig three things about one codebase:
what its environment needs, how to install a working copy, and how to call pytest so that nothing is silently
skipped or left uncollected. Everything not set falls back to `trial/recipes/_base.py`.

Two recipes are proven: `lmfit_uncertainties.py` (4 lines) and `hgrecco_pint.py` (9 lines).

## The interface in five lines

```python
REPO = "hgrecco/pint"; PACKAGE = "pint"; PYTHON = "3.12"      # required: codebase, import name, interpreter
EXTRAS = ["test", "numpy"]; EXTRA_REQUIREMENTS = ["pytest"]   # or def requirements(ctx) -> list[str]
def install(ctx): ...                                         # default: offline editable install into <tree>/.venv
PYTEST_ARGS = ["-o", "addopts="]                              # or def pytest_args(ctx) -> list[str]
def is_test(path): ...; def test_targets(ctx, changed): ...   # which paths are held back; which files pytest gets
```

## How the rig uses it

For each candidate bug (a fix commit and its parent):

1. **Dependencies.** `requirements(ctx)` returns requirement strings for everything except the codebase itself.
   The default reads the parent commit's `pyproject.toml`: `build-system.requires`, `project.dependencies` and
   the optional groups named in `EXTRAS`, plus `EXTRA_REQUIREMENTS`, minus `DROP_REQUIREMENTS`.
2. **Pinning.** `uv pip compile --exclude-newer <date>` turns that list into exact pins. The date is
   `exclude_newer(ctx)`: by default the fix commit's own time; with `ENV_STEP_DAYS = N` the start of the N-day
   window that holds it.
3. **Shared environment.** The pins are hashed. `/srv/dnp-trial/envs/<recipe>/<hash>/` is built once with
   `uv pip install` (hard links into uv's cache, bytecode shared between environments) and is read-only to
   the sandbox users. Commits with the same pins share it. The codebase under test is removed from it if a
   dependency dragged it in.
4. **Working copy.** A plain export of the commit goes to `<work>/<PACKAGE>/`. The rig makes a thin venv at
   `<tree>/.venv` (a `.pth` line pointing at the shared environment) and calls `install(ctx)`, which runs
   **inside the sandbox**: no network, as the unprivileged user that owns the tree.
5. **Tests.** `<tree>/.venv/bin/python -m pytest -p dnp_pytest_report <pytest_args> -p no:cacheprovider -q
   <test_targets>` runs in the sandbox with no network. The plugin writes one line per test phase and per
   collection problem, so the rig sees every id with its outcome.

## What you can set

| Name | Default | Meaning |
|---|---|---|
| `REPO`, `PACKAGE` | required | `"owner/name"` as in `trial/config.py`; the import name (also the working-copy folder name) |
| `PYTHON` or `python(ctx)` | `"3.12"` | Interpreter version. 3.11, 3.12 and 3.13 are on the machine; others are fetched by uv |
| `EXTRAS` | `["test"]` | Optional-dependency groups to install. A group a commit does not have is ignored |
| `EXTRA_REQUIREMENTS` | `["pytest"]` | Added to every commit's list (test plugins, build helpers) |
| `DROP_REQUIREMENTS` | `[]` | Distribution names to leave out |
| `requirements(ctx)` | from `pyproject.toml` | Replace the whole list, for codebases that keep it elsewhere (`setup.cfg`, `requirements/*.txt`, `tox.ini`) |
| `ENV_STEP_DAYS` | `0` | `0`: pin as of the fix commit's time. `N`: as of the start of its N-day window, so neighbours share one environment |
| `exclude_newer(ctx)` | see above | Replace the date rule entirely |
| `COMPILE_BYTECODE` | `True` | Precompile the shared environment |
| `install(ctx)` | offline editable install | Make `ctx.tree` importable from `ctx.tree/.venv`; raise on failure |
| `pretend_version(ctx)` | nearest tag + `.post1` | Version for setuptools_scm / hatch-vcs, because the export has no `.git` |
| `PYTEST_ARGS` or `pytest_args(ctx)` | `["-o", "addopts="]` | Placed before the test files |
| `ENV` | `{}` | Extra environment variables for test runs and for the agent's shell |
| `is_test(path)` | `tests/`, `test/`, `testing/`, `testsuite/`, `test_*.py`, `*_test.py`, `conftest.py` | Paths that belong to the test suite. Changed paths for which this is true are the held-back part of a fix |
| `test_targets(ctx, changed)` | changed `test_*.py` / `*_test.py` | The files handed to pytest |
| `TEST_TIMEOUT` | `1800` | Seconds allowed for one reference run |

`ctx` gives a recipe function:

| | |
|---|---|
| `ctx.task` | the candidate: `fix_sha`, `parent_sha`, `date`, ... |
| `ctx.rev` | the commit being built (parent or fix) |
| `ctx.show(path)` | text of a file at that commit, or `None` |
| `ctx.git(*args)` | output of a git command in the full clone (root side; the clone is never visible in the sandbox) |
| `ctx.tree`, `ctx.work` | the working copy and the run's folder (only in `install`) |
| `ctx.run(cmd, env=None, timeout=1800)` | run a command in the tree's sandbox from the tree's root; raises with the output tail on failure |
| `ctx.uv` | a `uv` binary that is visible inside the sandbox |
| `ctx.env` | the shared environment: `ctx.env["python_bin"]`, `ctx.env["site"]` |
| `ctx.cache_dir` | a root-only folder per codebase for anything you want to keep between builds |

The recipe file itself runs as root on the rig's side. Only what goes through `ctx.run` is sandboxed. Never
run the codebase's own code (`setup.py`, build scripts) outside `ctx.run`.

## Worked example: hgrecco/pint

Start with the two required lines and try one candidate:

```
python -m trial.validate pint --limit 2 --keep-work
```

`--keep-work` leaves the reference trees in `/srv/dnp-trial/work/v-<task>-parent` and `-fix` so you can look.
Rejections land in `trial/tasks/hgrecco_pint.rejected.jsonl` with a reason and the output tail. What happened
with pint, in order:

1. **`install_failed_parent`, "No module named 'editables'".** pint builds with hatchling, and hatchling needs
   the `editables` package for an editable install. The install is offline, so everything the build needs must
   already be in the shared environment. Fix: `EXTRA_REQUIREMENTS = ["pytest", "pytest-subtests", "editables"]`.
   (setuptools projects need nothing extra. meson-python projects need `meson-python`, `meson`, `ninja` and
   usually `cython` and `numpy` here.)
2. **Tests inside the package.** pint's tests are in `pint/testsuite/`, and its own `addopts` is
   `--import-mode=importlib`. Clearing addopts, the default, would break imports, so the recipe keeps exactly
   that option: `PYTEST_ARGS = ["-o", "addopts=--import-mode=importlib", "--benchmark-disable"]`.
   Look at the codebase's `[tool.pytest.ini_options]`, `pytest.ini`, `setup.cfg` and `tox.ini` at an early and a
   late commit. Keep what the tests need. Drop coverage, xdist (`-n`), `--doctest-*` and anything that
   deselects tests.
3. **Skips.** With only the `test` group installed, the numpy, uncertainties and xarray tests are skipped. A
   skipped test is never a passed test, and it cannot become fail-to-pass, so the recipe installs the optional
   groups the tests exercise: `EXTRAS = ["test", "test-mpl", "numpy", "uncertainties", "babel", "xarray", "dask",
   "scipy", "matplotlib"]`. `pint-pandas` is dropped because it depends on pint and would bring a released pint
   into the environment. Check `skipped_at_fix_count` in the task records and the reasons in
   `trial/tasks/<recipe>.testids.jsonl.gz`; install what is cheap to install and leave the rest recorded.
4. **Disk and time.** 72 candidates over 17 months with a heavy stack would mean about one 470 MB environment
   per commit. `ENV_STEP_DAYS = 30` makes commits in the same 30-day window share one.

Then run the whole codebase: `python -m trial.validate pint --jobs 2`. It is resumable. To re-run candidates
rejected for a reason your recipe change should have fixed:
`python -m trial.validate pint --retry install_failed_parent,install_failed_fix,env_build_failed`.

## Checklist before you call a recipe done

- `python -m trial.validate <codebase> --limit 5` gives validated tasks, or rejections whose reason is about
  the bug (`no_fail_to_pass`, `no_source_change`) and not about your recipe (`install_failed_*`,
  `env_build_failed`, `fix_run_collection_error`, `fix_run_collected_nothing`, `fix_run_incomplete`).
- `flaky_count` is small. A flaky id is one whose outcome or name differs between two runs of the same tree.
  If whole files are flaky, look for ids that embed addresses or random values, or tests that depend on order.
- `skipped_at_fix_count` is explained (optional dependency you chose not to install, platform, network).
- Tests that need the network fail the same way in every run (the sandbox has loopback only), so they drop out
  of both id sets on their own. If they hang instead of failing, set a pytest timeout in `PYTEST_ARGS` or
  lower `TEST_TIMEOUT`.
- `python -m trial.envs list` shows how many environments the codebase needs and their size.
- The fake-agent check passes for one of your tasks (no model is called):
  `python -m trial.selftest --task <task_id>`. It confirms that the unfixed tree grades as not resolved and
  the real fix grades as resolved through the same path agent runs use.

## Compiled codebases (astropy, scikit-image, MDAnalysis): not proven yet

The interface allows it, but no compiled recipe has been run. What is known:

- The default `install` does an editable build in the tree with `--no-build-isolation`, offline. gcc is on the
  machine. Put the build requirements (`cython`, `numpy`, `meson-python`, `extension-helpers`, ...) in
  `EXTRA_REQUIREMENTS` or return them from `requirements(ctx)`.
- Every tree is built separately: the parent reference, the fix reference, each agent's working copy and each
  grading tree. If one build takes minutes, that is the cost to cut. `ctx.cache_dir` is there for it: after the
  first build of a commit, save the built extension modules (`*.so`) keyed by `ctx.rev`, and in later
  `install(ctx)` calls for the same commit copy them into the tree before a plain editable install that skips
  compilation. This is a sketch, not tested code.
- An agent's fix is Python-only by construction (candidates change at most 5 `.py` source files), so a grading
  tree needs the same compiled modules as the parent.
- MDAnalysis keeps two packages in one repository (`package/` and `testsuite/`); `install` has to install both
  and `PYTEST_ARGS`/`test_targets` have to point at the test suite's layout.
