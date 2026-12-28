"""Extra inputs tried by the second agent; prints values, judges nothing. Output before and after: review_probe.txt.

    PYTHONPATH=CLONE/src python review_probe.py CLONE/data

The optimal-statistic part uses the older "matrix" kernels: under the default ones OS.sample, OS.Q and OS.opQ stop
with an AttributeError, with or without the patch.
"""

import sys

import jax
import jax.numpy as jnp
import numpy as np

import discovery as ds


def show(label, call):
    try:
        value = np.array2string(np.asarray(call()), precision=6)
    except Exception as err:
        value = f"{type(err).__name__}: {str(err)[:60]}"
    print(f"{label}: {value}")


eps = np.finfo(float).eps
hd = ds.hd_orfa
show("hd_orfa, z above 1 by 2 eps, 9 eps, 6e-8", lambda: hd(jnp.array([1 + 2 * eps, 1 + 9 * eps, 1 + 6e-8])))
show("hd_orfa, z = -1 and just below", lambda: hd(jnp.array([-1.0, -1 - 4 * eps])))
show("hd_orfa, float32 array 1, 1 - 1e-6, 0.3", lambda: hd(jnp.array([1, 1 - 1e-6, 0.3], dtype=jnp.float32)))
show("hd_orfa, integers 1, 0, -1", lambda: hd(jnp.array([1, 0, -1])))
show("hd_orfa, nan next to 1", lambda: hd(jnp.array([np.nan, 1.0])))
show("hd_orfa, empty", lambda: hd(jnp.zeros(0)))
show("hd_orfa, jit of vmap, 2 x 2", lambda: jax.jit(jax.vmap(hd))(jnp.array([[1.0, 0.3], [0.2, 1 - eps]])))
show("hd_orfa, gradient at 1, 0.3, -1", lambda: jax.vmap(jax.grad(hd))(jnp.array([1.0, 0.3, -1.0])))
for start in (1e-6, 1e-3):
    grid = np.cos(np.linspace(start, 180) * np.pi / 180)
    show(f"hd_orfa, first two points of os_example.ipynb's curve from {start} degrees", lambda: hd(grid)[:2])
v = np.random.default_rng(0).normal(size=(300, 3))
v = (v / np.linalg.norm(v, axis=1, keepdims=True)).astype("f4").astype("f8")
out = np.array([hd(np.array([p @ p, 0.3]))[0] for p in v])
print(f"hd_orfa, 300 positions stored as float32, each with itself: {np.isnan(out).sum()} nan, "
      f"{(out == 1).sum()} give 1, {np.isclose(out, 0.5, atol=1e-3).sum()} give 0.5")

ds.config(kernels="matrix")
names = ["J0557+1551", "J0605+3757", "J1012-4235"]
params = {"gw_log10_A": -14.5, "gw_gamma": 13 / 3}
for n in names:
    params |= {f"{n}_rednoise_log10_A": -14.0, f"{n}_rednoise_gamma": 3.0}


def build(chosen):
    psrs = [ds.Pulsar.read_feather(f"{sys.argv[1]}/v1p1_de440_pint_bipm2019-{n}.feather") for n in chosen]
    T = ds.getspan(psrs)
    return ds.OS(ds.GlobalLikelihood([
        ds.PulsarLikelihood([
            p.residuals,
            ds.makenoise_measurement(p, p.noisedict),
            ds.makegp_timing(p, svd=True),
            ds.makegp_fourier(p, ds.powerlaw, 10, T=T, name="rednoise"),
            ds.makegp_fourier(p, ds.powerlaw, 10, T=T, common=["gw_log10_A", "gw_gamma"], name="gw"),
        ])
        for p in psrs
    ]))


for label, os in (("three pulsars", build(names)), ("first pulsar listed twice", build([names[0], names[0], names[2]]))):
    def hd_orf(z):  # the reference: the two-position function on the same pairs
        return jnp.array([ds.hd_orf(np.asarray(os.pos[i]), np.asarray(os.pos[j])) for i, j in os.pairs])

    for orf in (ds.hd_orfa, hd_orf, ds.monopole_orfa, ds.dipole_orfa):
        name = f"{label}, {orf.__name__}"
        show(f"{name}, os snr", lambda: os.os(params, orf)["snr"])
        show(f"{name}, shift snr", lambda: os.shift(params, np.zeros((3, 10)), orf)["snr"])
        show(f"{name}, sample", lambda: os.sample(jax.random.PRNGKey(0), params, orf))
        show(f"{name}, norm of Q", lambda: jnp.linalg.norm(os.Q(params, orf)))
        show(f"{name}, norm of opQ", lambda: jnp.linalg.norm(os.opQ(params, orf)(jnp.ones(60))))
    show(f"{label}, gx2cdf at 0 and 1", lambda: os.gx2cdf(params, [0.0, 1.0]))
    if label == "three pulsars":
        three = os

pos = np.asarray(three.pos)
low = pos.astype("f4").astype("f8")
batch = jnp.array([pos, pos[[0, 0, 2]], low[[2, 2, 0]], pos[[0, 0, 0]]])
show("scramble snr, jit of vmap: real, two coincide, two coincide stored as float32, all coincide",
     lambda: jax.jit(jax.vmap(lambda p: three.scramble(params, p)["snr"]))(batch))
show("scramble snr, gradient by position, two coincide: all finite",
     lambda: jnp.isfinite(jax.grad(lambda p: three.scramble(params, p)["snr"])(batch[1])).all())
