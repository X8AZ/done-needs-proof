"""Inputs chosen by the reviewer, not by the author of the fix. Exit 0 when every line is ok.

Unless a line says otherwise, the expected value is numpy's for the same operation on the dense matrix.
"""

import sys
from pathlib import Path

import numpy as np
import pymoto as pym
import scipy.sparse as sps

rng = np.random.default_rng(2)
N, M = 7, 5
all_ok = True


def full(cplx=False, k=3):
    u, v = rng.normal(size=(k, N)), rng.normal(size=(k, M))
    return pym.DyadicMatrix(list(u * (1 + 2j) if cplx else u), list(v))


def dense(x):
    return x.todense() if isinstance(x, pym.DyadicMatrix) else x


def same(got, expected, exact_type=None):
    got_dense = dense(got)
    ok = np.shape(got_dense) == np.shape(expected) and np.allclose(got_dense, expected, atol=1e-12)
    return ok and (exact_type is None or isinstance(got, exact_type))


def line(name, run):
    global all_ok
    try:
        ok, detail = run(), ""
    except Exception as error:
        ok, detail = False, f": {type(error).__name__}"
    all_ok &= bool(ok)
    print(f"{'ok  ' if ok else 'FAIL'} {name}{detail}")


def raises(kind, run):
    try:
        run()
    except kind:
        return True
    return False


rows, cols = np.array([5, 0, 2]), np.array([4, 1])
ix = np.ix_(rows, cols)
row_mask, col_mask = np.arange(N) % 2 == 0, np.arange(M) > 1
empty = pym.DyadicMatrix(shape=(N, M))


def read(m, sub, kind=None):
    return lambda: same(m[sub], m.todense()[sub], kind)


line("np.ogrid block", read(full(), tuple(np.ogrid[1:4, 0:2]), pym.DyadicMatrix))
line("np.ix_ of a boolean and an integer array", read(full(), np.ix_(row_mask, cols), pym.DyadicMatrix))
line("one row by many columns, np.ix_([2], cols)", read(full(), np.ix_([2], cols), pym.DyadicMatrix))
line("many rows by one column, np.ix_(rows, [2])", read(full(), np.ix_(rows, [2]), pym.DyadicMatrix))
line("equal 2-D index arrays stay elementwise", read(full(), (np.array([[0, 1], [2, 3]]), np.array([[0, 1], [2, 3]])), np.ndarray))
line("empty matrix, equal 2-D index arrays", read(empty, (np.array([[0, 1], [2, 3]]), np.array([[0, 1], [2, 3]])), np.ndarray))
line("empty matrix, boolean mask on one row", read(empty, (1, col_mask), np.ndarray))
line("empty matrix, one column of a mask", read(empty, (row_mask, 1), np.ndarray))
line("a matrix whose dyads cancelled to none", read(0 * full(), (1, slice(None)), np.ndarray))
line("transposed matrix", read(full().T, np.ix_(cols, rows), pym.DyadicMatrix))
line("block of a block", lambda: (lambda m: same(m[ix][np.ix_([1, 2], [0])], m.todense()[ix][[1, 2]][:, [0]]))(full()))
line("out of range index raises IndexError", lambda: raises(IndexError, lambda: full()[np.ix_([N], [0])])
     and raises(IndexError, lambda: empty[np.ix_([N], [0])]))


def change(m, operation):
    a = m.todense()
    operation(m)
    operation(a)
    return same(m, a)


def add_block(value):
    def run(a):
        a[ix] += value if isinstance(a, pym.DyadicMatrix) else value.todense()

    return run


def add_rows(a):
    b = pym.DyadicMatrix(np.arange(3.0) + 1, np.arange(M) + 1.0)
    a[2:5, :] += b if isinstance(a, pym.DyadicMatrix) else b.todense()


def scale_block(a):
    a[ix] *= 3.0


def scale_rows(a):
    a[1:6:2, :] *= -2.0


def after_zeroed_rows(a):
    a[rows, :] = 0.0
    scale_block(a)


block = pym.DyadicMatrix(np.array([1.0, 2.0, 3.0]), np.array([4.0, 5.0]))
line("m[ix] += complex block, complex matrix", lambda: change(full(True), add_block(block * 1j)))
line("m[2:5, :] += block", lambda: change(full(), add_rows))
line("m[ix] *= 3", lambda: change(full(), scale_block))
line("m[1:6:2, :] *= -2", lambda: change(full(), scale_rows))
line("m[ix] *= 3 after rows were set to 0", lambda: change(full(), after_zeroed_rows))


def swap():
    m = full()
    a = m.todense()
    m[ix], m[np.ix_([1, 3, 4], cols)] = m[np.ix_([1, 3, 4], cols)], m[ix]
    a[ix], a[np.ix_([1, 3, 4], cols)] = a[np.ix_([1, 3, 4], cols)].copy(), a[ix].copy()
    return same(m, a)


def leaves_the_value_alone():
    m, value = full(), pym.DyadicMatrix(np.array([1.0, 2.0, 3.0]), np.array([4.0, 5.0]))
    m[ix] = value
    m[rows, :] = 0.0
    return same(value, block.todense()) and value.n_dyads == 1


def signal_slice():
    """pyMOTO's own Signal[ix] adds sensitivities with `sensitivity[ix] += ds`"""
    s = pym.Signal("A", sps.csc_matrix(np.ones((N, M))))
    s.sensitivity = full()
    a = s.sensitivity.todense()
    s[ix].add_sensitivity(block)
    a[ix] += block.todense()
    return same(s.sensitivity, a)


line("swap two blocks", swap)
line("the assigned block is copied, not shared", leaves_the_value_alone)
line("Signal[ix].add_sensitivity(block)", signal_slice)
print(f"pymoto from {Path(pym.__file__).resolve().parents[1]}")
sys.exit(not all_ok)
