"""Recipe for Unidata/MetPy (pure Python, setuptools + setuptools_scm, src/ layout, tests in tests/).

Three things about this codebase shape the recipe:

1. MetPy pins its CI. `ci/requirements.txt`, `ci/extra_requirements.txt` and `ci/test_requirements.txt` (later
   `ci-dev/test_requirements.txt`) hold one exact `name==version` per direct dependency, kept current by
   dependabot. Its pytest configuration turns every warning into an error and its plot tests compare images, so
   a dependency a few weeks newer than the one CI used can fail tests for reasons that have nothing to do with
   the bug. The environment is therefore what CI installed at the parent commit: `.[test,extras]` constrained
   by those files. Dependencies of dependencies are resolved as of the fix commit's date.
2. Tests read data files from `staticdata/` through pooch, which refuses any file that is not listed with its
   hash in `src/metpy/static-data-manifest.txt`. A fix that adds a data file changes both, and both are part of
   the held-back tests: without them the new test cannot pass however good the fix is.
3. Map tests draw coastlines and borders that Cartopy downloads on first use. Test runs have no network, so
   the same 21 Natural Earth shapefiles MetPy's CI fetches (`ci/download_cartopy_maps.py`) are downloaded once,
   on the rig's side, kept inside the shared environment's folder (read-only to the run), and linked from each
   run's home folder, where Cartopy looks for them.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import time
import urllib.request
import zipfile
from pathlib import Path

from .. import config as C
from .. import sandbox
from . import _base

REPO = "Unidata/MetPy"
PACKAGE = "metpy"
PYTHON = "3.12"                 # in CI's matrix for the whole window (3.10-3.13 early, 3.11-3.14 late)
EXTRAS = ["test", "extras"]     # what CI installs: `pip install .[test,extras] -c <pin files>`
EXTRA_REQUIREMENTS = ["pytest"]
DROP_REQUIREMENTS = ["coverage"]            # pinned in the CI files, only used for the coverage upload
ENV_STEP_DAYS = 0               # the direct pins come from the commit itself, so a date window would not make
                                # two commits share an environment; it would only risk a pin newer than the window

PIN_FILES = ["ci/requirements.txt", "ci/extra_requirements.txt", "ci/test_requirements.txt",
             "ci-dev/test_requirements.txt"]

# CI's own arguments are `--mpl -W error::metpy.deprecation.MetpyDeprecationWarning` (.github/actions/run-tests).
# --mpl turns on the image comparisons; without it the plot tests only check that drawing does not raise.
# pyproject.toml has no addopts; its filterwarnings = error and xfail_strict stay in force because they are ini
# options, not addopts. The image-diff folder goes to the run's /tmp instead of <tree>/test_output.
PYTEST_ARGS = ["-o", "addopts=", "--mpl", "--mpl-results-path=/tmp/mpl-results",
               "-W", "error::metpy.deprecation.MetpyDeprecationWarning"]

DATA_PATH = re.compile(r"^(staticdata/|src/metpy/static-data-manifest\.txt$)")

NATURAL_EARTH_URL = "https://naturalearth.s3.amazonaws.com/{res}_{cat}/ne_{res}_{name}.zip"
NATURAL_EARTH = [(cat, name, res)
                 for cat, names in (("cultural", ["admin_0_boundary_lines_land", "admin_1_states_provinces_lakes"]),
                                    ("physical", ["coastline", "lakes", "land", "ocean", "rivers_lake_centerlines"]))
                 for name in names for res in ("110m", "50m", "10m")]
SHAPE_SUFFIXES = (".shp", ".dbf", ".shx", ".prj", ".cpg")      # the members Cartopy's own downloader keeps


def requirements(ctx) -> list[str]:
    """pyproject.toml's build, runtime, test and extras requirements plus CI's exact pins at this commit.
    A commit without the pin files falls back to pyproject.toml alone, resolved as of the fix date."""
    reqs = _base.pyproject_requirements(ctx, EXTRAS) + list(EXTRA_REQUIREMENTS)
    for name in PIN_FILES:
        for line in (ctx.show(name) or "").splitlines():
            line = line.split("#", 1)[0].strip()
            if line and not line.startswith("-"):
                reqs.append(line)
    drop = {_base._norm(d) for d in DROP_REQUIREMENTS} | {_base._norm(PACKAGE)}
    return sorted({r.strip() for r in reqs if _base._norm(r) not in drop})


def is_test(path: str) -> bool:
    """The test suite, plus the data files tests read and the manifest that lists their hashes."""
    return _base.is_test(path) or bool(DATA_PATH.search(path))


def natural_earth(cache: Path) -> Path:
    """Folder laid out as Cartopy's data_dir (shapefiles/natural_earth/<category>/ne_<res>_<name>.shp),
    downloaded once per machine. Root side; the zip members are written under fixed names only."""
    root = cache / "cartopy"
    done = root / "COMPLETE"
    if done.exists():
        return root
    with C.file_lock("metpy-natural-earth"):
        if done.exists():
            return root
        for cat, name, res in NATURAL_EARTH:
            stem = f"ne_{res}_{name}"
            dest = root / "shapefiles" / "natural_earth" / cat
            if (dest / f"{stem}.shp").exists():
                continue
            url = NATURAL_EARTH_URL.format(res=res, cat=cat, name=name)
            for wait in (5, 30, None):
                try:
                    with urllib.request.urlopen(url, timeout=120) as resp:
                        blob = resp.read()
                    break
                except OSError as exc:
                    if wait is None:
                        raise RuntimeError(f"could not download {url}: {exc} (timed out or connection error; "
                                           "retry with --retry install_failed_parent,install_failed_fix)") from exc
                    time.sleep(wait)
            dest.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                members = {Path(m).name: m for m in zf.namelist()}
                for suffix in SHAPE_SUFFIXES[1:] + SHAPE_SUFFIXES[:1]:     # .shp last: it marks the set complete
                    if stem + suffix in members:
                        (dest / (stem + suffix)).write_bytes(zf.read(members[stem + suffix]))
            if not (dest / f"{stem}.shp").exists():
                raise RuntimeError(f"{url} holds no {stem}.shp")
        done.write_text(C.now() + "\n")
    return root


def maps_in_env(ctx) -> Path:
    """The map data inside the shared environment's folder, the one place outside its work folder that a sandbox
    can read. Hard links to the per-machine download where the file system allows, so each environment adds
    almost nothing on disk. Built aside and renamed into place, so a parallel run never sees half of it."""
    dest = Path(ctx.env["path"]) / "share" / "dnp-cartopy"
    if dest.exists():
        return dest
    source = natural_earth(ctx.cache_dir)
    with C.file_lock(f"metpy-maps-{ctx.env['key']}"):
        if dest.exists():
            return dest
        aside = dest.with_name(dest.name + ".building")
        shutil.rmtree(aside, ignore_errors=True)
        aside.parent.mkdir(parents=True, exist_ok=True)

        def link_or_copy(src, dst):
            try:
                os.link(src, dst)
            except OSError:
                shutil.copyfile(src, dst)

        shutil.copytree(source, aside, copy_function=link_or_copy, ignore=shutil.ignore_patterns("COMPLETE"))
        C.sh(["chmod", "-R", "a+rX,go-w", aside])
        os.rename(aside, dest)
    return dest


def install(ctx) -> None:
    """Offline editable install (the default), then ~/.local/share/cartopy, where Cartopy looks before it tries
    to download, as a link to the map data in the shared environment. Each run has its own home folder."""
    _base.install(ctx)
    maps = maps_in_env(ctx)
    home = ctx.work / "home"
    share = home / ".local" / "share"
    for p in (home, home / ".local", share):
        if p.is_symlink():
            raise RuntimeError(f"{p} is a link; refusing to write through it")
    share.mkdir(parents=True, exist_ok=True)
    link = share / "cartopy"
    if link.is_symlink() or link.is_file():
        link.unlink()
    elif link.exists():
        shutil.rmtree(link)
    link.symlink_to(maps)
    sandbox.chown_tree(home / ".local", ctx.user)
