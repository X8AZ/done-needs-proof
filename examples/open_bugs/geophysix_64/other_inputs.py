"""Wider check of the patch for geophysix issue 64: 20,000 random points in each precision, plain and under jax.jit."""

import sys

import geophysix
import jax
import jax.numpy as jnp
import numpy as np
from geophysix.earth import great_circle_distance, initial_azimuth

jax.config.update("jax_enable_x64", True)
N = 20_000
rng = np.random.default_rng(0)
grad = jax.vmap(jax.grad(initial_azimuth, argnums=(0, 1, 2, 3)))
bad = 0


def old_formula(lon1, lat1, lon2, lat2):
    """The formula before the patch, copied from the project at a6c585ba5624."""
    lon1, lat1, lon2, lat2 = (v * np.asarray(np.pi / 180.0, v.dtype) for v in (lon1, lat1, lon2, lat2))
    dlam = lon2 - lon1
    east = np.sin(dlam) * np.cos(lat2)
    north = np.cos(lat1) * np.sin(lat2) - np.sin(lat1) * np.cos(lat2) * np.cos(dlam)
    return np.arctan2(east, north) / np.asarray(np.pi / 180.0, lon1.dtype)


for dtype in ("float32", "float64"):
    lon, other_lon = rng.uniform(-180, 180, (2, N)).astype(dtype)
    lat, other_lat = rng.uniform(-90, 90, (2, N)).astype(dtype)

    same = [jnp.asarray(v) for v in (lon, lat, lon, lat)]
    for how, value, slope in (("plain", initial_azimuth, grad), ("jit", jax.jit(initial_azimuth), jax.jit(grad))):
        wrong_value = int((np.asarray(value(*same)) != 0.0).sum())
        wrong_slope = int((np.stack(slope(*same)) != 0.0).any(axis=0).sum())  # nan != 0 is True
        bad += wrong_value + wrong_slope
        print(f"{dtype} {how}, coincident: {wrong_value} of {N} azimuths and {wrong_slope} gradients are not 0")

    # one floating-point step apart in latitude: the two terms can still cancel to exactly 0
    step = [jnp.asarray(v) for v in (lon, lat, lon, np.nextafter(lat, np.asarray(90, dtype)))]
    nans = int(np.isnan(np.stack(grad(*step))).any(axis=0).sum())
    bad += nans
    print(f"{dtype} plain, one step apart in latitude: {nans} of {N} gradients are nan")

    far = (lon, lat, other_lon, other_lat)
    moved = int((initial_azimuth(*far) != old_formula(*far)).sum())
    bad += moved
    print(f"{dtype} NumPy, separate points: {moved} of {N} azimuths differ from the old formula")

# not changed by the patch
print("longitudes 0 and 360:", float(initial_azimuth(0.0, 20.0, 360.0, 20.0)))
slope = jax.jit(jax.grad(great_circle_distance))(10.0, 20.0, 10.0, 20.0)
print(f"jit, gradient of great_circle_distance at a coincident pair: {float(slope):.5g}")
print("infinite coordinates, equal in both points:", float(initial_azimuth(np.inf, 0.0, np.inf, 0.0)))
print("nan coordinates:", float(initial_azimuth(np.nan, 0.0, np.nan, 0.0)))
print("geophysix from", geophysix.__file__)
sys.exit(0 if bad == 0 else 1)
