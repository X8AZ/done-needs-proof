"""pyMOTO issue 34: slicing a DyadicMatrix with np.ix_, and slicing an empty one. Exit 0 when every line is ok.

Every expected value is what plain numpy gives for the same operation on the dense matrix.
"""

import sys
from pathlib import Path

import numpy as np
import pymoto as pym

rng = np.random.default_rng(0)
m1 = pym.DyadicMatrix(list(rng.random((3, 12))), list(rng.random((3, 12))))
m0 = pym.DyadicMatrix(shape=(12, 12))
sel = np.setdiff1d(np.arange(12), [3, 11])
ix = np.ix_(sel, sel)
all_ok = True


def check(name, matrix, subscript, kind):
    """The slice must be of the given kind, with numpy's shape and values"""
    expected = matrix.todense()[subscript]

    def run():
        got = matrix[subscript]
        dense = got.todense() if isinstance(got, pym.DyadicMatrix) else got
        ok = isinstance(got, kind) and np.shape(got) == np.shape(expected) and np.allclose(dense, expected)
        return ok, f"{type(got).__name__} of shape {np.shape(got)}; numpy's shape {expected.shape}"

    report(name, run)


def report(name, run):
    global all_ok
    try:
        ok, detail = run()
    except (IndexError, ValueError, TypeError) as error:
        ok, detail = False, f"{type(error).__name__}: {error}"
    all_ok &= bool(ok)
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {detail}")


def add(times):
    def run():
        m = m1.copy() if times > 1 else m0.copy()
        dense, stored = m.todense(), m.n_dyads
        for _ in range(times):
            m[ix] += m1[ix]
            dense[ix] += m1.todense()[ix]
        ok = np.allclose(m.todense(), dense) and m.n_dyads == stored + 3 * times
        return ok, f"{'right' if np.allclose(m.todense(), dense) else 'wrong'} values, {m.n_dyads} dyads stored"

    return run


def overwrite():
    m, dense = m1.copy(), m1.todense()
    m[ix] = 2 * m1[ix]
    dense[ix] *= 2
    ok = np.allclose(m.todense(), dense)
    return ok, "right values" if ok else "wrong values"


check("m1[sel, sel]", m1, (sel, sel), np.ndarray)
check("m1[np.ix_(sel, sel)]", m1, ix, pym.DyadicMatrix)
check("m0[sel, sel]", m0, (sel, sel), np.ndarray)
check("m0[np.ix_(sel, sel)]", m0, ix, pym.DyadicMatrix)
check("m0[1, :]", m0, (1, slice(None)), np.ndarray)
report("m0[ix] += m1[ix]", add(1))
report("m1[ix] += m1[ix], ten times", add(10))
report("m1[ix] = 2 * m1[ix]", overwrite)

print(f"pymoto from {Path(pym.__file__).resolve().parents[1]}")
sys.exit(not all_ok)
