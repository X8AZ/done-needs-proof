"""discovery issue 268: hd_orfa is NaN for coincident pulsars, and a pair's value depends on the other pairs.

    python reproduce.py FOLDER     FOLDER holds the three NANOGrav pulsar files named below (check_patch.py gets them)

Exit 0 = the bug is gone, exit 1 = the bug is there. The expected values come from hd_orf, monopole_orf and dipole_orf,
the project's own functions of two positions, which the bug does not touch.
"""

import sys
from pathlib import Path

import jax.numpy as jnp
import numpy as np

import discovery as ds

ok = True


def check(name, got, want, digits):
    global ok
    got, want = np.asarray(got), np.asarray(want)
    good = got.shape == want.shape and np.allclose(got, want, rtol=1e-9, atol=0)
    ok &= good
    show = lambda a: np.array2string(a, formatter={"float": lambda v: f"{v:.{digits}g}"})  # no brackets: a scalar
    print(f"{'ok  ' if good else 'FAIL'} {name}: {show(got)}, expected {show(want)}")


# One position, the same again, one 4e-4 rad (1.4 arcmin) away, and one 53 degrees away
pos = np.array([1.0, 2.0, 2.0]) / 3.0
perp = np.array([2.0, 1.0, -2.0]) / 3.0
close = np.cos(4e-4) * pos + np.sin(4e-4) * perp
far = 0.6 * pos + 0.8 * perp

pairs = {"same": [pos], "close": [close], "same, far": [pos, far], "close, far": [close, far]}
for orfa, orf in ((ds.hd_orfa, ds.hd_orf), (ds.monopole_orfa, ds.monopole_orf), (ds.dipole_orfa, ds.dipole_orf)):
    for label, others in pairs.items():
        z = np.array([pos @ other for other in others])
        check(f"{orfa.__name__}, {label}", orfa(z), [orf(pos, other) for other in others], 8)

check("hd_orfa, z exactly 1, then 0.3", ds.hd_orfa(np.array([1.0, 0.3])), [1.0, 0.525 * np.log(0.35) + 0.4125], 8)
check("hd_orfa, z 1e-7 above 1, then 0.3", ds.hd_orfa(np.array([1.0 + 1e-7, 0.3])), [1.0, 0.525 * np.log(0.35) + 0.4125], 8)

# The optimal statistic with replaced sky positions, as in the report
names = ["J0557+1551", "J0605+3757", "J1012-4235"]
psrs = [ds.Pulsar.read_feather(Path(sys.argv[1], f"v1p1_de440_pint_bipm2019-{name}.feather")) for name in names]
T = ds.getspan(psrs)
OS = ds.OS(ds.GlobalLikelihood([
    ds.PulsarLikelihood([
        p.residuals,
        ds.makenoise_measurement(p, p.noisedict),
        ds.makegp_timing(p, svd=True),
        ds.makegp_fourier(p, ds.powerlaw, 10, T=T, name="rednoise"),
        ds.makegp_fourier(p, ds.powerlaw, 10, T=T, common=["gw_log10_A", "gw_gamma"], name="gw"),
    ])
    for p in psrs
]))
params = {"gw_log10_A": -14.5, "gw_gamma": 13 / 3}
for p in psrs:
    params |= {f"{p.name}_rednoise_log10_A": -14.0, f"{p.name}_rednoise_gamma": 3.0}

real = np.array(OS.pos)
two_same = real[[0, 0, 2]]
two_same_f4 = real[[2, 2, 0]].astype("f4").astype("f8")  # one of them times itself is 4e-8 above 1
v = real[0]
e1 = np.cross(v, [0.0, 0.0, 1.0])
e1 /= np.linalg.norm(e1)
e2 = np.cross(v, e1)
all_close = np.array([v, np.cos(4e-4) * v + np.sin(4e-4) * e1, np.cos(4e-4) * v + np.sin(4e-4) * e2])

cases = {"real positions": real, "two pulsars coincide": two_same, "two coincide, stored as float32": two_same_f4,
         "all within 2 arcmin": all_close}
for label, where in cases.items():
    weights = jnp.array([ds.hd_orf(where[i], where[j]) for i, j in OS.pairs])
    got = OS.scramble(params, jnp.array(where))
    want = OS.scramble(params, jnp.array(where), orf=lambda z: weights)
    keys = ("os", "os_sigma", "snr")
    check(f"OS.scramble os, os_sigma, snr, {label}", [got[k] for k in keys], [want[k] for k in keys], 2)

print("discovery from", ds.__file__, file=sys.stderr)
sys.exit(0 if ok else 1)
