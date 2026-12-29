"""Inputs the reviewer tried that reproduce.py does not. Prints what transitive_closure_squaring does with each.

Exit 0 if every case is right, 1 if any is wrong. Run by check_patch.py --review.
"""

import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix, csc_matrix, csr_array, csr_matrix

import redblackgraph
from redblackgraph.sparse import rb_matrix
from redblackgraph.sparse.csgraph import transitive_closure_dag_sparse, transitive_closure_squaring

print(f"redblackgraph from {Path(redblackgraph.__file__).parents[1]}")
I = np.int32
bad = total = 0


def run(A):
    try:
        return np.asarray(transitive_closure_squaring(A).W.toarray())
    except Exception as e:
        return type(e).__name__


def case(name, A, want):
    """want is the name of an error, or a matrix."""
    global bad, total
    total += 1
    got = run(A)
    if isinstance(got, str) or isinstance(want, str):
        ok = isinstance(got, str) and isinstance(want, str) and got == want
    else:
        ok = np.array_equal(got, want)
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got if isinstance(got, str) else 'a matrix'}")


# With a cycle
case("two vertices that point at each other", csr_matrix(np.array([[-1, 2], [2, -1]], I)), "CycleError")
case("cycle in the second of two components",
     csr_matrix(np.array([[-1, 2, 0, 0], [0, -1, 0, 0], [0, 0, -1, 2], [0, 0, 2, -1]], I)), "CycleError")
case("cycle with an empty diagonal", csr_matrix(np.array([[0, 2, 0], [0, 0, 2], [2, 0, 0]], I)), "CycleError")
case("cycle reached only through a tail",
     csr_matrix(np.array([[-1, 2, 0, 0], [0, -1, 2, 0], [0, 0, -1, 2], [0, 2, 0, -1]], I)), "CycleError")
case("cycle given as a dense array", np.array([[-1, 2, 0], [0, -1, 2], [2, 0, -1]], I), "CycleError")

# Without a cycle, not triangular: 2 -> 0 -> 1 -> 3 and 2 -> 3
D = np.array([[-1, 2, 0, 0], [0, -1, 0, 3], [2, 0, 1, 3], [0, 0, 0, 1]], I)
want = np.array([[-1, 2, 0, 5], [0, -1, 0, 3], [2, 4, 1, 3], [0, 0, 0, 1]], I)
case("DAG as COO", coo_matrix(D), want)
case("DAG as CSC", csc_matrix(D), want)
case("DAG as csr_array", csr_array(D), want)
case("DAG as int64", csr_matrix(D.astype(np.int64)), want)
S = csr_matrix(D)
for i in range(4):  # reverse each row's entries
    s = slice(S.indptr[i], S.indptr[i + 1])
    S.indices[s], S.data[s] = S.indices[s][::-1].copy(), S.data[s][::-1].copy()
S.has_sorted_indices = False
case("DAG with unsorted indices", S, want)
case("3 x 2 matrix", csr_matrix(np.array([[1, 2], [2, 1], [1, 1]], I)), "ValueError")

# Triangular, so it takes the shortcut. In its own process because without the patch it can crash Python.
total += 1
code = """
import numpy as np
from scipy.sparse import csr_matrix
from redblackgraph.sparse.csgraph import transitive_closure_squaring
try:
    transitive_closure_squaring(csr_matrix(np.array([[1, 2, 1], [0, 1, 1]], dtype=np.int32)))
    print("a matrix")
except Exception as e:
    print(type(e).__name__)
"""
child = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
got = child.stdout.strip() if child.returncode == 0 else f"exit code {child.returncode}"
bad += got != "ValueError"
print(f"{'ok  ' if got == 'ValueError' else 'FAIL'} 2 x 3 upper triangular matrix: {got}")

# The caller's matrix must not change, stored zero included
for kind in (csr_matrix, rb_matrix):
    Z = kind(csr_matrix(D))
    Z.data[Z.indptr[1]] = 0
    old = Z.data.copy(), Z.indices.copy(), Z.indptr.copy()
    transitive_closure_squaring(Z)
    total += 1
    ok = all(np.array_equal(a, b) for a, b in zip(old, (Z.data, Z.indices, Z.indptr)))
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {kind.__name__} passed in, unchanged afterwards")

# A larger shuffled DAG: 1500 vertices, two parents each
rng = np.random.default_rng(1)
n = 1500
B = np.diag(np.where(np.arange(n) % 2, 1, -1)).astype(I)
for i in range(n - 60):
    a, b = i + 1 + rng.integers(0, 58), i + 1 + rng.integers(0, 58)
    B[i, a + a % 2] = 2       # even vertices are -1
    B[i, b + 1 - b % 2] = 3   # odd vertices are 1
B[np.arange(n), np.arange(n)] = np.where(np.arange(n) % 2, 1, -1)
B[:, :] = np.where(np.arange(n)[:, None] % 150 > 90, np.diag(np.diag(B)), B)  # keep paths short enough for int32
p = rng.permutation(n)
B = csr_matrix(B[np.ix_(p, p)])
case("1500-vertex shuffled DAG, same as transitive_closure_dag_sparse", B, transitive_closure_dag_sparse(B).W.toarray())

print(f"{total} inputs, {bad} wrong")
sys.exit(1 if bad else 0)
