"""How far from 1 is the dot product of a unit vector with itself, and how close are the closest real pulsars?

    python self_dot.py FOLDER     FOLDER is data/ in a clone of nanograv/discovery
"""

import sys
from pathlib import Path

import jax.numpy as jnp
import numpy as np

import discovery as ds

eps = np.finfo(float).eps
files = sorted(Path(sys.argv[1]).glob("v1p1_de440_pint_bipm2019-*.feather"))
pos = np.array([ds.Pulsar.read_feather(f).pos for f in files])

rng = np.random.default_rng(1)
normal = rng.normal(size=(200_000, 3))
theta, phi = rng.uniform(0, np.pi, 200_000), rng.uniform(0, 2 * np.pi, 200_000)
for name, p in (
    (f"{len(pos)} pulsar files", pos),
    ("200000 normalised vectors", normal / np.linalg.norm(normal, axis=1, keepdims=True)),
    ("200000 from two angles", np.array([np.sin(theta) * np.cos(phi), np.sin(theta) * np.sin(phi), np.cos(theta)]).T),
):
    off = np.asarray(jnp.einsum("ij,ij->i", p, p)) - 1.0
    print(f"{name}: at most {np.abs(off).max() / eps:.1f} eps from 1")

omz = (1.0 - pos @ pos.T)[np.triu_indices(len(pos), 1)].min()
print(f"closest two pulsars: 1 - z = {omz:.2g}, {np.degrees(np.arccos(1.0 - omz)):.2f} degrees apart")
