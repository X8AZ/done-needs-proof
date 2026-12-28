"""The reviewer's inputs for the patch for geophysix issue 64, none of them in reproduce.py or other_inputs.py.

"ok" and "FAIL" lines are checked; "note" lines only report. Exit 0 = every check holds. The xarray, dask,
array-api-strict and torch cases run only where those packages are installed.
"""

import sys

import geophysix
import jax
import jax.numpy as jnp
import numpy as np
from geophysix.earth import initial_azimuth

jax.config.update("jax_enable_x64", True)
ALL = (0, 1, 2, 3)
grad = jax.grad(initial_azimuth, argnums=ALL)
ok = True


def check(name, good):
    global ok
    ok &= bool(good)
    print(f"{'ok  ' if good else 'FAIL'} {name}")


def zero(values):
    return bool((np.asarray(jnp.stack(values)) == 0.0).all())


# 1 the same point at a pole, 2 at the origin
for name, p in (("the north pole twice", (10.0, 90.0, 10.0, 90.0)), ("the origin twice", (0.0, 0.0, 0.0, 0.0))):
    check(f"{name}: gradient 0, plain and jit", zero(grad(*p)) and zero(jax.jit(grad)(*p)))

# 3 second derivatives, through both branches
point = jnp.array([10.0, 20.0, 10.0, 20.0])
hessian = jax.hessian(lambda x: initial_azimuth(*x))
check("second derivatives at a coincident pair are 0, plain and jit", zero(hessian(point)) and zero(jax.jit(hessian)(point)))

# 4 radians
radians = jax.grad(lambda *p: initial_azimuth(*p, degrees=False), argnums=ALL)
p = (0.3, 0.4, 0.3, 0.4)
check("radians: gradient 0, plain and jit", zero(radians(*p)) and zero(jax.jit(radians)(*p)))

# 5 a track with a stop in it: the steps before and after must keep their gradient
track = jnp.array([[0.0, 0.0], [1.0, 1.0], [1.0, 1.0], [2.0, 1.0]])


def loss(t):
    return (initial_azimuth(t[:-1, 0], t[:-1, 1], t[1:, 0], t[1:, 1]) ** 2).sum()


def loss_without_the_stop(t):
    return (initial_azimuth(t[jnp.array([0, 2]), 0], t[jnp.array([0, 2]), 1], t[jnp.array([1, 3]), 0], t[jnp.array([1, 3]), 1]) ** 2).sum()


want = jax.grad(loss_without_the_stop)(track)
check("a track with a stop: gradient as without the stop, plain and jit",
      np.allclose(jax.grad(loss)(track), want, rtol=1e-9) and np.allclose(jax.jit(jax.grad(loss))(track), want, rtol=1e-9))

# 6 half and single precision keep their dtype and give 0
for t in ("float16", "float32"):
    q = [jnp.asarray(v, t) for v in (10.0, 20.0, 10.0, 20.0)]
    v, g = jax.jit(jax.value_and_grad(initial_azimuth, argnums=ALL))(*q)
    check(f"{t} under jit: dtype kept, azimuth and gradient 0", v.dtype == t and v == 0.0 and zero(g))

# 7 integers, broadcasting, empty arrays
check("integers", float(initial_azimuth(10, 20, 10, 20)) == 0.0 and abs(float(initial_azimuth(0, 0, 10, 0)) - 90.0) < 1e-12)
grid = initial_azimuth(np.zeros((3, 1)), 0.0, np.arange(4.0), 0.0)
check("shapes (3, 1) and (4,), and an empty array", np.allclose(grid, [[0, 90, 90, 90]] * 3) and initial_azimuth(np.zeros(0), 0.0, 0.0, 0.0).shape == (0,))

# 8 two longitudes at the pole, and 9 antipodal points, are separate: nothing changes
check("two longitudes at the north pole: 70", abs(float(initial_azimuth(10.0, 90.0, 50.0, 90.0)) - 70.0) < 1e-9)
check("antipodal points on the equator: 90", abs(float(initial_azimuth(0.0, 0.0, 180.0, 0.0)) - 90.0) < 1e-9)

# 10 almost the same point: the gradient must not be switched off or turn to nan
rng = np.random.default_rng(5)
lon, lat = rng.uniform(-180, 180, 20_000), rng.uniform(-89, 89, 20_000)
for d in (1e-3, 1e-9):
    near = (lon, lat, lon + d * rng.uniform(-1, 1, lon.size), lat + d * rng.uniform(-1, 1, lon.size))
    g = np.stack(jax.jit(jax.vmap(grad))(*near))
    check(f"20,000 pairs up to {d:g} degrees apart, jit: gradients finite and not 0", np.isfinite(g).all() and (g != 0).any(axis=0).all())

# 11 a nan in one coordinate still shows
check("nan in the latitudes only gives nan", np.isnan(initial_azimuth(0.0, np.nan, 0.0, np.nan)))

# 12 zero written as 0.0 and as -0.0, and a step too small to survive the conversion to radians
print("note latitudes 0.0 and -0.0:", abs(float(initial_azimuth(0.0, 0.0, 0.0, -0.0))))
print("note latitudes 0.0 and -5e-324:", abs(float(initial_azimuth(0.0, 0.0, 0.0, -5e-324))))

# 13 the other array libraries
start, end, want = [10.0, 10.0], [10.0, 11.0], [0.0, 89.82898609]
try:
    import array_api_strict
    import dask.array
    import xarray

    for name, make in (("array-api-strict", array_api_strict.asarray), ("dask", dask.array.asarray), ("xarray", lambda v: xarray.DataArray(v, dims="x"))):
        check(f"{name}: coincident and separate pair", np.allclose(np.asarray(initial_azimuth(make(start), 20.0, make(end), 20.0)), want))
except ImportError as e:
    print("note not run:", e)
try:
    import torch

    q = [torch.tensor(v, dtype=torch.float64, requires_grad=True) for v in (start, [20.0, 20.0], end, [20.0, 20.0])]
    value = initial_azimuth(*q)
    value.sum().backward()
    slopes = np.array([v.grad.numpy() for v in q])
    check(f"torch {torch.__version__}: coincident and separate pair", np.allclose(value.detach().numpy(), want) and (slopes[:, 0] == 0).all() and np.allclose(slopes[:, 1], [0.17102157, 60.96724697, -0.17102157, -60.97544747]))
except ImportError as e:
    print("note not run:", e)

print("geophysix from", geophysix.__file__)
sys.exit(0 if ok else 1)
