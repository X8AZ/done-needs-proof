"""Chains of 1 to 5 random affine transforms with 1 to 5 dimensions at each joint, some inverted or nested.

For each chain the expected dims come from mapping: the size of the points it accepts and the size of what it returns.
Exit 0 = dims is right for every chain.
"""

import sys

import coorx
import numpy as np
from coorx import AffineTransform, CompositeTransform

rng = np.random.default_rng(64)
wrong = {"same size at every joint": [0, 0], "sizes differ": [0, 0]}
for case in range(400):
    sizes = [int(rng.integers(1, 6))] * 6 if case % 4 == 0 else [int(n) for n in rng.integers(1, 6, size=6)]
    sizes = sizes[: int(rng.integers(2, 7))]
    steps = []
    for n_in, n_out in zip(sizes, sizes[1:]):
        step = AffineTransform(matrix=rng.normal(size=(n_out, n_in)))
        steps.append(step.inverse if n_in == n_out and rng.random() < 0.5 else step)
    if len(steps) > 2 and rng.random() < 0.5:
        steps = [CompositeTransform(steps[:2]), *steps[2:]]
    chain = CompositeTransform(steps)
    returned = chain.map(rng.normal(size=(7, sizes[0]))).shape[1]
    tally = wrong["same size at every joint" if len(set(sizes)) == 1 else "sizes differ"]
    tally[0] += chain.dims != (sizes[0], returned) or chain.inverse.dims != (returned, sizes[0])
    tally[1] += 1

for name, (bad, total) in wrong.items():
    print(f"{name}: {bad} of {total} wrong")
print("coorx from", coorx.__file__)
sys.exit(1 if any(bad for bad, _ in wrong.values()) else 0)
