"""redblackgraph #74: transitive_closure_squaring returns a result for a graph with a cycle.

Exit 0 if every case is right, 1 if any is wrong. Needs redblackgraph, numpy and scipy.
"""

import hashlib
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix

import redblackgraph
from redblackgraph.sparse import rb_matrix
from redblackgraph.sparse.csgraph import (
    CycleError,
    transitive_closure_adaptive,
    transitive_closure_floyd_warshall,
    transitive_closure_squaring,
)

RING = """
import numpy as np
from scipy.sparse import csr_matrix
from redblackgraph.sparse.csgraph import CycleError, transitive_closure_squaring
n = 32
A = -np.eye(n, dtype=np.int32)
A[np.arange(n), (np.arange(n) + 1) % n] = 2
try:
    transitive_closure_squaring(csr_matrix(A))
    print("no error")
except CycleError:
    print("CycleError")
"""


def run(closure, A):
    """The closure as a dense array, or the name of the error."""
    try:
        W = closure(A).W
    except Exception as e:
        return type(e).__name__
    return np.asarray(W.toarray() if hasattr(W, "toarray") else W)


def show(result):
    return result if isinstance(result, str) else f"no error, {result.tolist()}"


bad = 0


def check(name, ok, detail):
    global bad
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {detail}")


print(f"redblackgraph from {Path(redblackgraph.__file__).parents[1]}")

# The issue's example: 0 -> 1 -> 2 -> 0
C = rb_matrix(csr_matrix(np.array([[-1, 2, 0], [0, -1, 2], [2, 0, -1]], dtype=np.int32)))
print("     Floyd-Warshall on the issue's graph:", show(run(transitive_closure_floyd_warshall, C)))
got = run(transitive_closure_squaring, C)
check("issue's graph, squaring", isinstance(got, str) and got == "CycleError", show(got))
got = run(lambda A: transitive_closure_adaptive(A, method="squaring"), C)
check('issue\'s graph, adaptive(method="squaring")', isinstance(got, str) and got == "CycleError", show(got))

# A longer cycle, in its own process because it may never return
try:
    got = subprocess.run([sys.executable, "-c", RING], capture_output=True, text=True, timeout=20).stdout.strip()
except subprocess.TimeoutExpired:
    got = "still running after 20 s"
check("ring of 32 vertices", got == "CycleError", got)

# Random graphs: each vertex has at most one edge 2 (to a -1 vertex) and one edge 3 (to a 1 vertex), as the library
# expects. Squaring should raise exactly when Floyd-Warshall does, and give the same matrix otherwise.
rng = np.random.default_rng(74)
cyclic = acyclic = missed = false_alarm = differ = 0
digest = hashlib.sha256()
for _ in range(2000):
    n = int(rng.integers(3, 10))
    colour = rng.choice([-1, 1], size=n)
    A = np.diag(colour).astype(np.int32)
    for i in range(n):
        for value, target_colour in ((2, -1), (3, 1)):
            targets = [j for j in range(n) if j != i and colour[j] == target_colour]
            if targets and rng.random() < 0.4:
                A[i, rng.choice(targets)] = value
    fw = run(transitive_closure_floyd_warshall, rb_matrix(csr_matrix(A)))
    sq = run(transitive_closure_squaring, rb_matrix(csr_matrix(A)))
    if isinstance(fw, str):
        cyclic += 1
        missed += not (isinstance(sq, str) and sq == fw == "CycleError")
    else:
        acyclic += 1
        false_alarm += isinstance(sq, str)
        differ += not isinstance(sq, str) and not np.array_equal(sq, fw)
        digest.update(sq.encode() if isinstance(sq, str) else sq.astype(np.int64).tobytes())
check(f"{cyclic} random graphs with a cycle", missed == 0, f"{missed} not rejected")
check(f"{acyclic} random graphs without a cycle", false_alarm + differ == 0,
      f"{false_alarm} rejected, {differ} differ from Floyd-Warshall")
print("     closures of the graphs without a cycle: sha256", digest.hexdigest()[:16])

# Inputs that worked, or gave a clear error, before and must still do so
Z = csr_matrix((np.array([-1, 2, 0, -1], dtype=np.int32), np.array([0, 1, 0, 1]), np.array([0, 2, 4])), shape=(2, 2))
got = run(transitive_closure_squaring, Z)
check("stored zero that would close a cycle", not isinstance(got, str) and got.tolist() == [[-1, 2], [0, -1]], show(got))
got = run(transitive_closure_squaring, csr_matrix(np.array([[1, 2, 1], [1, 1, 1]], dtype=np.int32)))
check("2 x 3 matrix", isinstance(got, str) and got == "ValueError", show(got))

sys.exit(1 if bad else 0)
