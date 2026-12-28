"""jejjohnson/geophysix issue 64: initial_azimuth has a NaN gradient where its two points coincide.

The report's own calls, then a coincident pair in forward mode and under jax.jit. Exit 0 = the bug is gone, exit 1 = the bug is there.
The expected gradients at a coincident pair are 0, as the report asks and as great_circle_distance and wind_direction
give. The others are central differences of the NumPy result, which does not go through the patched gradient.
"""

import sys

import geophysix
import jax
import jax.numpy as jnp
import numpy as np
from geophysix.earth import initial_azimuth

jax.config.update("jax_enable_x64", True)

start = np.array([10.0, 10.0])
end = np.array([10.0, 11.0])  # the first pair coincides
step = 1e-6


def slope(f):
    return float((f(step) - f(-step)) / (2 * step))


# the second pair alone: the first one must add nothing
by_lon = slope(lambda s: initial_azimuth(10.0, 20.0, 11.0 + s, 20.0))
by_lat = slope(lambda s: initial_azimuth(10.0, 20.0, 11.0, 20.0 + s))

grad_lon = jax.grad(lambda lon: initial_azimuth(jnp.asarray(start), 20.0, lon, 20.0).sum())
grad_shift = jax.grad(lambda s: initial_azimuth(jnp.asarray(start), 20.0, jnp.asarray(end), 20.0 + s).sum())
point = (10.0, 20.0, 10.0, 20.0)
grad_all = jax.grad(initial_azimuth, argnums=(0, 1, 2, 3))


def forward(*point):
    return jnp.stack(jax.jacfwd(initial_azimuth, argnums=(0, 1, 2, 3))(*point))


checks = [
    ("report: azimuth of a coincident pair", initial_azimuth(*point), 0.0),
    ("report: gradient by longitude, two pairs", grad_lon(jnp.asarray(end)), [0.0, by_lon]),
    ("report: gradient by a shared latitude shift", grad_shift(0.0), by_lat),
    ("forward mode: slopes at a coincident pair", forward(*point), [0.0, 0.0, 0.0, 0.0]),
    ("jit: azimuth of a coincident pair", jax.jit(initial_azimuth)(*point), 0.0),
    ("jit: gradient at a coincident pair", jnp.stack(jax.jit(grad_all)(*point)), [0.0, 0.0, 0.0, 0.0]),
]

ok = True
for name, value, expected in checks:
    value, expected = np.asarray(value) + 0.0, np.asarray(expected)  # + 0.0 turns -0 into 0
    good = bool(np.allclose(value, expected, rtol=1e-6, atol=1e-6))
    ok &= good
    show = lambda v: np.array2string(v, precision=5, suppress_small=False)
    print(f"{'ok  ' if good else 'FAIL'} {name}: {show(value)}, expected {show(expected)}")

print("geophysix from", geophysix.__file__)
sys.exit(0 if ok else 1)
