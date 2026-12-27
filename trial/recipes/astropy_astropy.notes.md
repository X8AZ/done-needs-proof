# astropy/astropy: notes on the recipe

256 candidates, 2025-01-09 to 2026-12-15. Held back: only environments and reference test runs have been made.

## What the recipe does

- **Compiled modules are built once and reused.** The key is a hash of the compiled sources (`.pyx`, C, headers,
  `cextern/`), `setup.py`, every `setup_package.py`, `astropy/wcs/docstrings.py` (compiled into the wcs extension) and
  the pinned build tools. A build takes 8 to 14 seconds with 4 compiler processes, so there is no cache of single
  object files. Copying a finished build into a tree and importing the package takes 2 to 3 seconds.
- **31 shared environments** for 256 candidates: dependencies are resolved as of 25 fixed days, about one a month.
  Nothing is newer than the fix, except the item below. Each is 0.7 to 1.0 GB, less on disk because files are shared.
- **pytest** runs on the changed test files from the top of the tree. astropy's own `addopts` are cleared except
  `-p no:legacypath`; its ini options stay in force, including `filterwarnings = error` and strict xfail.
- **The version** is the development version of the nearest tag, for example `7.1.dev1`. It holds no commit id.

## One package is newer than the fix, on purpose

`astropy-iers-data` holds Earth-rotation tables and a leap-second file that expires. It has no astropy code. All
environments use the release of 2026-12-21. Measured on the fix tree of `f0e07704e4` (2025-02-04), with the tests of
`astropy/time`, `astropy/utils/iers` and two more files:

| Data release | Passed | Failed or error |
|---|---|---|
| 2026-12-21 | 1,204 | 0 |
| 2025-01-31, as of the fix | 1,168 | 11 |

The clock is the real one, so this release will itself go stale. If runs happen long after January 2027, check a few
`astropy/time` tasks first.

## Rejections that look like recipe faults and are not

- `f6038a5e2d`, `install_failed_fix`: the commit uses `NUMPY_LT_2_4` without importing it, so astropy cannot be
  imported at that commit. It was repaired later in the same pull request.

## For the analysis

- `bfaf8fd526` has 241 fail-to-pass and 0 pass-to-pass tests because its test file imports a name the fix adds
  (`HAS_NUMPY_QUADDTYPE`), so nothing in it can be collected before the fix. An agent cannot know that name. Such
  tasks can be found by `parent_collect_errors > 0` in the task records.

## Skipped tests

Left skipped: tests that need the network (`--remote-data`), tests marked slow (`--slow`), and, before 2025-01-25,
tests that compare with `fitsio` (no wheels existed). The notebook widgets (`ipywidgets`, `ipydatagrid`) are not
installed.
