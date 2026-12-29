"""Random blocks read, replaced and added to, compared with the same operation on the dense numpy matrix.

A block is a pair of row and column selections: slices, or np.ix_ of integers (negative, repeated, unsorted or none) or
of booleans. Exit 0 when nothing differs.
"""

import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pymoto as pym

rng = np.random.default_rng(1)


def vectors(k, n, cplx):
    out = rng.normal(size=(k, n))
    return list(out + 1j * rng.normal(size=(k, n)) if cplx else out)


def dyad(shape, cplx):
    k = rng.integers(0, 4)
    return pym.DyadicMatrix(vectors(k, shape[0], cplx), vectors(k, shape[1], cplx), shape=shape)


def block(shape):
    if rng.random() < 0.3:
        return tuple(slice(*sorted(rng.integers(0, n + 1, 2))) for n in shape)
    if rng.random() < 0.3:
        return np.ix_(*(rng.random(n) < 0.5 for n in shape))
    return np.ix_(*(rng.integers(-n, n, rng.integers(0, 6)) for n in shape))


def read(m, dense, sub, other):
    return m[sub], dense[sub]


def replace(m, dense, sub, other):
    m[sub] = other
    dense[sub] = other.todense()
    return m, dense


def add(m, dense, sub, other):
    m[sub] += other
    dense[sub] += other.todense()
    return m, dense


def subtract(m, dense, sub, other):
    m[sub] -= other
    dense[sub] -= other.todense()
    return m, dense


wrong = Counter()
for operation in (read, replace, add, subtract):
    for _ in range(500):
        shape = tuple(int(n) for n in rng.integers(1, 9, 2))
        cplx = rng.random() < 0.5
        m, sub = dyad(shape, cplx), block(shape)
        dense = m.todense()
        other = dyad(dense[sub].shape, cplx)
        if cplx:
            dense = dense.astype(complex)
        try:
            got, expected = operation(m, dense, sub, other)
            ok = isinstance(got, pym.DyadicMatrix) and got.shape == expected.shape
            ok = ok and np.allclose(got.todense(), expected, atol=1e-12)
        except (IndexError, ValueError, TypeError) as error:
            ok = False
            if "-v" in sys.argv:
                print(repr(error), sub)
        wrong[operation.__name__] += not ok
    n = wrong[operation.__name__]
    print(f"{'FAIL' if n else 'ok  '} {operation.__name__}: {n} of 500 wrong")

print(f"pymoto from {Path(pym.__file__).resolve().parents[1]}")
sys.exit(any(wrong.values()))
