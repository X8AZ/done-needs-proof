"""Recipe for sunpy/sunpy (setuptools + setuptools_scm, one small C extension, tests inside the package).

Held-back codebase: environments and reference runs only until the analysis plan is frozen.

The C extension (sunpy.io's ANA reader) compiles in seconds, so every tree builds it with the default offline
editable install; no build cache is needed.
"""
import datetime

from . import _base

REPO = "sunpy/sunpy"
PACKAGE = "sunpy"
PYTHON = "3.12"             # requires-python moves from >=3.10 to >=3.12 inside the window
EXTRAS = ["tests"]          # sunpy's own test group: everything optional plus the test plugins. No git URLs.
EXTRA_REQUIREMENTS = ["pytest"]
ENV_STEP_DAYS = 30          # used by exclude_newer below

# sunpy's own addopts at both ends of the window, minus two things:
#   -m "not mpl_image_compare"  deselects the figure tests. Here they run as ordinary tests (the figure is drawn,
#                               its image is not compared: the reference hashes hold only for the exact
#                               astropy/matplotlib versions of sunpy's separate figure job).
#   --dist no                   needs xdist, which later commits no longer install; "no" is xdist's default.
# --arraydiff compares against arrays kept in the repository, so it stays. pytest.ini's warnings-are-errors
# filters stay in force. Tests marked remote_data are skipped by pytest-remotedata without --remote-data.
PYTEST_ARGS = ["-o", "addopts=--doctest-rst -p no:unraisableexception -p no:threadexception --arraydiff "
                     "--doctest-ignore-import-errors"]

ENV = {
    "PARFIVE_HIDE_PROGRESS": "True",        # as in sunpy's tox.ini
    # The dependencies are as old as the fix but the clock is today's, so astropy finds its bundled leap-second
    # file expired and warns once per process; sunpy's warnings-are-errors rule then fails whichever test uses a
    # time first. The table itself is right (no leap second has been added since 2017). Only this one warning is
    # let through. Set here rather than in PYTEST_ARGS so that an agent's own pytest runs behave the same way.
    "PYTEST_ADDOPTS": "-W 'ignore:leap-second auto-update failed:astropy.utils.exceptions.AstropyWarning'",
}

_cache: dict = {}


def _wanted(ctx, rev) -> list[str]:
    c = type(ctx)(ctx.recipe, ctx.task, rev)
    return _base.requirements(c)


def _new_in_fix(ctx) -> list[str]:
    """Requirements on packages that only the fix's own list names (1d3e5ba5de starts to need ndcube). The rig
    builds one environment per bug from the parent's list; without these the fix itself could not be imported."""
    have = {_base._norm(r) for r in _wanted(ctx, ctx.task["parent_sha"])}
    return [r for r in _wanted(ctx, ctx.task["fix_sha"]) if _base._norm(r) not in have]


def requirements(ctx) -> list[str]:
    reqs = _base.requirements(ctx) + _new_in_fix(ctx)
    # For a few commits in May 2026 the colour tables import cmcrameri, which no requirement list names.
    if "import cmcrameri" in (ctx.show("sunpy/visualization/colormaps/color_tables.py") or ""):
        reqs.append("cmcrameri")
    return sorted(set(reqs))


def exclude_newer(ctx) -> str:
    """The later of (a) the commit time at which the parent's present requirement list was adopted and (b) the
    start of the fix's ENV_STEP_DAYS window; never later than the fix. sunpy raises its minimum versions every
    few weeks, sometimes to a release a few days old, so a plain window start can fall before a version the
    commit asks for. Bugs with one requirement list in one window share one environment."""
    parent = ctx.task["parent_sha"]
    if parent not in _cache:
        want, when = _wanted(ctx, parent), None
        for line in ctx.git("log", "--format=%H %cI", parent, "--", "pyproject.toml").splitlines():
            sha, date = line.split()
            if _wanted(ctx, sha) != want:
                break
            when = date
        fix = datetime.datetime.fromisoformat(ctx.task["date"])
        if _new_in_fix(ctx):
            when = None                  # the added package may be as new as the fix: resolve as of the fix
        adopted = datetime.datetime.fromisoformat(when) if when else fix
        step = ENV_STEP_DAYS * 86400
        window = datetime.datetime.fromtimestamp(int(fix.timestamp()) // step * step, datetime.timezone.utc)
        _cache[parent] = min(max(adopted, window), fix).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return _cache[parent]


def pretend_version(ctx) -> str:
    """The nearest tag. sunpy tags its main branch "vX.Y.dev", and there the version is X.Y.dev1."""
    tag = ctx.git("describe", "--tags", "--abbrev=0", ctx.rev, check=False).strip()
    if tag.endswith("dev"):
        return tag.removeprefix("v").removesuffix("dev").rstrip(".") + ".dev1"
    return _base.pretend_version(ctx)


def install(ctx) -> None:
    """The default install, plus one line in the tree's own venv. A sunpy checkout asks setuptools_scm for its
    version at import time (sunpy/_dev/scm_version.py); an export has no .git, so that fails, warns and gives
    0.0.0. The .pth line answers it with the version the install used. No file of the tree is touched."""
    _base.install(ctx)
    line = "import os; os.environ.setdefault('SETUPTOOLS_SCM_PRETEND_VERSION', %r)\n" % ctx.recipe.pretend_version(ctx)
    code = "import sysconfig, sys; open(sysconfig.get_path('purelib') + '/_dnp_scm_version.pth', 'w').write(sys.argv[1])"
    ctx.run([ctx.tree / ".venv/bin/python", "-c", code, line])
