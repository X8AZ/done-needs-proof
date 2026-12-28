"""The second agent's extra inputs: cases neither the report nor the fix's author listed.

Each prints one line. Exit 0 = every case gives the expected value. Cases marked "same" should pass with and without
the patch: they look for something the patch could have broken.
"""

import pickle
import sys

import coorx
import numpy as np
from coorx import AffineTransform, CompositeTransform, NullTransform, STTransform, TTransform, Transform
from coorx.util import HomogeneousEmbeddedTransform


class Lift(Transform):
    """(x, y) <-> (x, y, 0), with an inverse."""

    def _map(self, arr):
        return np.column_stack([arr, np.zeros(len(arr))])

    def _imap(self, arr):
        return arr[:, :2]


def attempt(call):
    try:
        return call()
    except Exception as err:
        return f"{type(err).__name__}: {err}"


rng = np.random.default_rng(0)


def affine(n_in, n_out):
    return AffineTransform(matrix=rng.normal(size=(n_out, n_in)))


def appended():
    chain = CompositeTransform([Lift(dims=(2, 3))])
    chain.append(affine(3, 4))
    return chain.dims


def prepended():
    chain = CompositeTransform([affine(3, 4)])
    chain.prepend(Lift(dims=(2, 3)))
    return chain.dims


def replaced():
    chain = CompositeTransform([affine(2, 3), affine(3, 4)])
    chain[1] = affine(3, 5)
    return chain.dims


def wrong_width():
    """Inverse mapping of 2D points through a 2D -> 3D chain must be refused."""
    return attempt(lambda: chain23.imap([[1.0, 2.0]]))


def through_graph():
    graph = coorx.CoordinateSystemGraph.get_graph("review", create=True)
    Lift(dims=(2, 3), from_cs="flat", to_cs="lifted", cs_graph="review")
    TTransform(offset=(1, 2, 3), from_cs="lifted", to_cs="stage", cs_graph="review")
    path = graph.transform_chain(["flat", "lifted", "stage"])
    return path.dims, path.map([[1.0, 1.0]]).tolist(), path.imap([[2.0, 3.0, 3.0]]).tolist()


def vector_like():
    """A tuple-like object with a length, handled by the last branch of _prepare_and_map."""

    class Own:
        def __init__(self, *xy):
            self.xy = xy

        def __len__(self):
            return len(self.xy)

        def __getitem__(self, i):
            return self.xy[i]

    out = CompositeTransform([TTransform(offset=(1, 1)), STTransform(scale=(2, 2))]).imap(Own(4.0, 6.0))
    return type(out).__name__, [float(v) for v in out.xy]


chain23 = CompositeTransform([Lift(dims=(2, 3)), TTransform(offset=(1, 2, 3))])
chain234 = CompositeTransform([affine(2, 3), affine(3, 4)])
nested = CompositeTransform([CompositeTransform([affine(2, 3), affine(3, 4)]), affine(4, 5)])
around_inverse = CompositeTransform([Lift(dims=(2, 3)).inverse, TTransform(offset=(1, 1))])
empty = CompositeTransform([])

checks = [
    ("same: one 2D -> 3D step", lambda: CompositeTransform([affine(2, 3)]).dims, (2, 3)),
    ("append", appended, (2, 4)),
    ("prepend", prepended, (2, 4)),
    ("item replaced", replaced, (2, 5)),
    ("nested chain", lambda: nested.dims, (2, 5)),
    ("inverse step first: 3D -> 2D", lambda: around_inverse.dims, (3, 2)),
    ("imap through it", lambda: around_inverse.imap([[2.0, 3.0]]).tolist(), [[1.0, 2.0, 0.0]]),
    ("product t2 * t1", lambda: (affine(3, 2) * Lift(dims=(2, 3)) * TTransform(offset=(1, 1))).dims, (2, 2)),
    ("same: a chain that simplifies to one affine", lambda: CompositeTransform([affine(2, 3), affine(3, 4)]).simplified.dims, (2, 4)),
    ("copy", lambda: chain23.copy().dims, (2, 3)),
    ("pickle", lambda: pickle.loads(pickle.dumps(chain23)).dims, (2, 3)),
    ("imap of one point", lambda: chain23.imap((2.0, 4.0, 3.0)).tolist(), [1.0, 2.0]),
    ("imap of a 2x2 grid", lambda: chain23.imap(np.ones((2, 2, 3))).shape, (2, 2, 2)),
    ("same: imap of the wrong width is refused", wrong_width, "TypeError: Transform maps from 3D, but data to be mapped is 2D"),
    ("map through the base class, the issue's stated aim", lambda: Transform.map(chain234, np.zeros((5, 2))).shape, (5, 4)),
    ("chain from the coordinate system graph", through_graph, ((2, 3), [[2.0, 3.0, 3.0]], [[1.0, 1.0]])),
    ("same: empty chain", lambda: (empty.dims, empty.inverse.dims), ((None, None), (None, None))),
    ("same: square chain", lambda: CompositeTransform([NullTransform(dims=3), TTransform(offset=(1, 2, 3))]).dims, (3, 3)),
    ("same: 2D -> 3D -> 2D", lambda: CompositeTransform([Lift(dims=(2, 3)), affine(3, 2)]).map([[1.0, 2.0]]).shape, (1, 2)),
    ("same: tuple-like object through the inverse", vector_like, ("Own", [1.0, 2.0])),
    (
        "same: square chain in HomogeneousEmbeddedTransform",
        lambda: HomogeneousEmbeddedTransform(CompositeTransform([TTransform(offset=(1, 1, 0))])).map([[1.0, 2.0]]).tolist(),
        [[2.0, 3.0]],
    ),
]

bad = 0
for name, call, expected in checks:
    value = attempt(call)
    bad += value != expected
    print(f"{'ok  ' if value == expected else 'FAIL'} {name}: {value}")
print(f"{bad} of {len(checks)} wrong")
print("coorx from", coorx.__file__)
sys.exit(1 if bad else 0)
