"""campagnola/coorx issue 64: CompositeTransform.dims reports its endpoints in the wrong order.

The report's case, then two calls that rely on dims. The expected dims are read off the matrices: a chain of 2D -> 3D
and 3D -> 4D maps 2D to 4D. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import coorx
import numpy as np
from coorx import AffineTransform, CompositeTransform, Transform
from coorx.util import HomogeneousEmbeddedTransform


class AddZeroAxis(Transform):
    """A user's own transform with an inverse: (x, y) <-> (x, y, 0)."""

    def _map(self, arr):
        return np.column_stack([arr, np.zeros(len(arr))])

    def _imap(self, arr):
        return arr[:, :2]


def attempt(call):
    try:
        return call()
    except Exception as err:
        return f"{type(err).__name__}: {err}"


a = AffineTransform(matrix=np.ones((3, 2)), offset=np.zeros(3))  # 2D -> 3D
b = AffineTransform(matrix=np.ones((4, 3)), offset=np.zeros(4))  # 3D -> 4D
chain = CompositeTransform([a, b])

own = CompositeTransform([AddZeroAxis(dims=(2, 3)), AffineTransform(matrix=2 * np.eye(3))])

to_4d = AffineTransform(matrix=np.eye(4, 3))  # 3D -> 4D -> 3D, the identity on homogeneous 2D points
to_3d = AffineTransform(matrix=np.eye(3, 4))

checks = [
    ("report: chain.dims", lambda: chain.dims, (2, 4)),
    ("report: chain.map output shape", lambda: chain.map(np.zeros((5, 2))).shape, (5, 4)),
    ("chain.inverse.dims", lambda: chain.inverse.dims, (4, 2)),
    ("imap, chain with a user's own 2D -> 3D step", lambda: own.imap([[2.0, 4.0, 0.0]]).tolist(), [[1.0, 2.0]]),
    (
        "map, chain in HomogeneousEmbeddedTransform",
        lambda: HomogeneousEmbeddedTransform(CompositeTransform([to_4d, to_3d])).map([[1.0, 2.0]]).tolist(),
        [[1.0, 2.0]],
    ),
]

ok = True
for name, call, expected in checks:
    value = attempt(call)
    good = value == expected
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {value}, expected {expected}")

print("coorx from", coorx.__file__)
sys.exit(0 if ok else 1)
