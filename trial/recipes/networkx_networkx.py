"""Recipe for networkx/networkx (pure Python, setuptools, tests inside the package at networkx/**/tests/).

What shapes it:

1. Python 3.13 is the one interpreter in networkx's CI for the whole 24 months (3.11-3.13 in January 2025,
   3.13-3.15 in December 2026, when 3.12 was dropped from the workflows).
2. The environment is CI's "extra" job: `.[default,test,extra]` (numpy, scipy, matplotlib, pandas, lxml, sympy,
   pydot, pygraphviz). Without those, whole test files skip at import (`pytest.importorskip`), and a skipped
   test can never be fail-to-pass.
3. Graphviz. pydot needs the `dot` program and pygraphviz before 2.0 (2026-06-25) has no wheels: it compiles
   against Graphviz's headers. CI runs `apt-get install graphviz graphviz-dev` first, and so must the machine:
   `apt-get install graphviz libgraphviz-dev` (Ubuntu 24.04 gives Graphviz 2.42.2). From 2.0 on, pygraphviz
   wheels carry their own Graphviz. If the machine has no Graphviz headers, pygraphviz is left out for dates
   before the wheels exist, and the pygraphviz tests of that period skip (three candidates touch nx_agraph).
4. pytest-mpl with `--mpl`, as in CI's pre-release job: the image-comparison tests compare against the baseline
   images in networkx/drawing/tests/baseline/ instead of only checking that drawing does not raise.
   pytest-randomly (the other member of networkx's "test-extras" group) is left out: a random order per run is
   exactly what a reference run must not have.
5. `--runslow`: networkx's conftest skips tests marked slow without it, and CI runs them in a job of their own.
6. Eight environments. Dependencies are resolved as of the last date in ENV_DATES that is not after the fix, so
   they are at most 90 days older than it. The dates are about 88 days apart instead of on _base's fixed grid
   because (a) one environment is about 0.5 GB and the machine has little disk, and (b) 2026-06-26 has to be a
   boundary: commit 5a357de0 (2026-06-25) requires pygraphviz>=2.0, released that same day. Every other minimum
   raised in the 24 months already existed at the date its commits resolve to.
7. pytest-xdist (in networkx's "test" group from April 2025) is left out: nothing here runs in parallel, and
   with it commits either side of its addition would need separate environments for the same date.
"""
from __future__ import annotations

import datetime
import shutil
import subprocess

from . import _base

REPO = "networkx/networkx"
PACKAGE = "networkx"
PYTHON = "3.13"
EXTRAS = ["test", "default", "extra"]
EXTRA_REQUIREMENTS = ["pytest", "pytest-mpl"]
DROP_REQUIREMENTS = ["pytest-xdist"]

# No addopts in networkx's own configuration, so there is nothing to keep; its ini options stay in force
# (from 2026-09-02, commit 9979772b, that includes filterwarnings = error).
# --continue-on-collection-errors: if one of several changed test files imports a name only the fix adds, the
# parent run must still run the others, or their tests would all count as fail-to-pass.
PYTEST_ARGS = ["-o", "addopts=", "--continue-on-collection-errors", "--runslow", "--mpl",
               "--mpl-results-path=/tmp/mpl-results"]

# One BLAS/OpenMP thread: the machine is shared, and networkx's own conftest does the same under xdist.
# A fixed hash seed: many results depend on the iteration order of sets of strings, and a reference run, an
# agent's own run and a grading run should all see the same order.
ENV = {"PYTHONHASHSEED": "0", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
       "MKL_NUM_THREADS": "1", "MPLBACKEND": "Agg"}

# Dependencies are resolved as of the last of these dates (00:00 UTC) that is not after the fix commit.
ENV_DATES = ["2025-01-12", "2025-04-12", "2025-07-11", "2025-10-09", "2026-01-07", "2026-04-07",
             "2026-06-26",                     # first midnight after pygraphviz 2.0, the first release with wheels
             "2026-09-24"]
PYGRAPHVIZ_WHEELS_FROM = "2026-06-26T00:00:00Z"


def exclude_newer(ctx) -> str:
    """The last of ENV_DATES that is not after the fix commit; for an older fix, the fix commit's own time."""
    fix = datetime.datetime.fromisoformat(ctx.task["date"]).astimezone(datetime.timezone.utc)
    dates = [d for d in ENV_DATES if d <= fix.strftime("%Y-%m-%d")]
    return f"{dates[-1]}T00:00:00Z" if dates else _base.exclude_newer(ctx)


def system_graphviz() -> bool:
    """True if the machine can compile pygraphviz from source: Graphviz's headers and the `dot` program."""
    if not (shutil.which("dot") and shutil.which("pkg-config")):
        return False
    return subprocess.run(["pkg-config", "--exists", "libcgraph"], check=False).returncode == 0


def requirements(ctx) -> list[str]:
    reqs = _base.requirements(ctx)
    if exclude_newer(ctx) < PYGRAPHVIZ_WHEELS_FROM and not system_graphviz():
        reqs = [r for r in reqs if _base._norm(r) != "pygraphviz"]
    return reqs
