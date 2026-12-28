"""The second agent's inputs for BsmDisp.theta. None is in the report; most are outside the grid of other_inputs.py.

The expected value is minus the slope in time of a displaced-diffusion price written here in 40-digit
arithmetic (mpmath), so it uses no PyFENG code. check_patch.py runs this before and after the patch.
"""

import sys
import warnings

import mpmath as mp
import numpy as np
import pyfeng as pf

warnings.simplefilter("ignore")
mp.mp.dps = 40


def want(k, s, t, c, v, b, a, r, q, fwd):
    k, s, t, v, b, a, r, q = map(mp.mpf, (k, s, t, v, b, a, r, q))

    def price(u):
        grow = mp.mpf(1) if fwd else mp.exp((r - q) * u)
        f, kd, sg = (b * s + (1 - b) * a) * grow, b * k + (1 - b) * a * grow, b * v * mp.sqrt(u)
        d1 = mp.log(f / kd) / sg + sg / 2
        return mp.exp(-r * u) / b * c * (f * mp.ncdf(c * d1) - kd * mp.ncdf(c * (d1 - sg)))

    return float(-mp.diff(price, t))


D = 1 / 365
# name: strike, spot, expiry, cp, sigma, beta, pivot, intr, divr, is_fwd
CASES = {
    "one day to expiry, at the money": (100, 100, D, 1, 0.2, 0.5, 100, 0.05, 0.10, False),
    "one hour to expiry": (100, 100, D / 24, -1, 0.2, 0.5, 100, 0.05, 0.10, False),
    "30 years": (100, 100, 30, 1, 0.2, 0.5, 100, 0.03, 0.01, False),
    "volatility 150%": (120, 100, 2, 1, 1.5, 0.5, 100, 0.05, 0.02, False),
    "volatility 1%": (101, 100, 0.5, -1, 0.01, 0.5, 100, 0.02, 0.0, False),
    "deep in the money put, positive theta": (300, 100, 1, -1, 0.2, 0.5, 100, 0.05, 0.0, False),
    "far out of the money call": (400, 100, 0.25, 1, 0.3, 0.7, 100, 0.05, 0.02, False),
    "beta 0.01, close to the normal model": (95, 100, 1, 1, 0.2, 0.01, 100, 0.05, 0.10, False),
    "beta 2.5": (90, 100, 1, 1, 0.1, 2.5, 20, 0.05, 0.01, False),
    "negative pivot": (100, 100, 1, -1, 0.3, 0.8, -50, 0.05, 0.10, False),
    "negative strike and spot": (-10, -5, 1, 1, 0.2, 0.5, 100, 0.03, 0.01, False),
    "strike 0": (0, 10, 1, -1, 0.4, 0.5, 100, 0.03, 0.01, False),
    "rates of 3% as quoted for a forward": (0.031, 0.03, 5, 1, 0.3, 0.4, 0.04, 0.025, 0.0, True),
    "forward with a dividend yield set": (110, 100, 1, 1, 0.2, 0.5, 100, 0.05, 0.10, True),
    "rate equal to dividend yield": (110, 100, 1, 1, 0.2, 0.5, 100, 0.04, 0.04, False),
    "negative rate, high dividend yield": (100, 100, 2, -1, 0.25, 0.3, 150, -0.01, 0.12, False),
}

wrong = 0


def show(name, got, expected):
    global wrong
    got, expected = np.asarray(got, float), np.asarray(expected, float)
    good = got.shape == expected.shape and bool(np.all(np.abs(got - expected) <= 1e-7 * np.maximum(1, np.abs(expected))))
    wrong += not good
    nums = f"theta {got:.6f}, expected {expected:.6f}" if got.ndim == 0 else f"array of shape {got.shape}"
    print(f"{'ok  ' if good else 'FAIL'} {name}: {nums}")


for name, (k, s, t, c, v, b, a, r, q, fwd) in CASES.items():
    m = pf.BsmDisp(v, beta=b, pivot=a, intr=r, divr=q, is_fwd=fwd)
    show(name, m.theta(k, s, t, c), want(k, s, t, c, v, b, a, r, q, fwd))

ks, bs, cs = np.array([80.0, 100, 120]), np.array([0.2, 0.6, 1]), np.array([1, -1, 1])
m = pf.BsmDisp(0.2, beta=bs[:, None], pivot=90, intr=0.05, divr=0.1)
show("beta down, strike and call/put across", m.theta(ks, 100, 1.5, cs),
     [[want(k, 100, 1.5, c, 0.2, b, 90, 0.05, 0.1, False) for k, c in zip(ks, cs)] for b in bs])

vs, ts = np.array([0.1, 0.4]), np.array([0.5, 1, 2])
m = pf.BsmDisp(vs[:, None], beta=0.5, pivot=90, intr=0.05, divr=0.1)
show("sigma down, expiry across", m.theta(105, 100, ts),
     [[want(105, 100, t, 1, v, 0.5, 90, 0.05, 0.1, False) for t in ts] for v in vs])

m = pf.BsmDisp(0.9, beta=0.5, pivot=90, intr=0.05, divr=0.1)
m.sigma = 0.2  # sigma reads back as beta*sigma, so a formula using it wrongly would show here
show("sigma changed after construction", m.theta(105, 100, 1), want(105, 100, 1, 1, 0.2, 0.5, 90, 0.05, 0.1, False))

print(f"{wrong} of {len(CASES) + 3} wrong")

print("each cause of the bug mended alone (the same with and without the patch):")
for name, k, b, q, c in (("call", 100, 0.5, 0.10, 1), ("put", 90, 0.25, 0.01, -1)):
    m = pf.BsmDisp(0.2, beta=b, pivot=100, intr=0.05, divr=q)
    kd, sd = m.disp_strike(k, 1), m.disp_spot(100)
    old = pf.Bsm.theta(m, kd, sd, 1, c) / b  # what BsmDisp.theta returned before the patch
    once = pf.Bsm(0.2 * b, intr=0.05, divr=q).theta(kd, sd, 1, c) / b  # inputs displaced once, strike held fixed
    moving = (1 - b) * 100 * (0.05 - q) * np.exp(-q) / b * c * m.cdf(k, 100, 1, c)  # the strike's movement
    print(f"  {name}: neither {old:.6f}, displaced once {once:.6f}, "
          f"moving strike {old + moving:.6f}, both {once + moving:.6f}")

print("outside the valid range, not counted:")
for name, m, k, t in (
    ("displaced strike below zero", pf.BsmDisp(0.2, beta=0.5, pivot=100), -150, 1),
    ("beta -0.5", pf.BsmDisp(0.2, beta=-0.5, pivot=300, intr=0.05, divr=0.1), 100, 1),
    ("expiry 0", pf.BsmDisp(0.2, beta=0.5, pivot=100, intr=0.05, divr=0.1), 100, 0),
    ("expiry 0, plain Bsm", pf.Bsm(0.2, intr=0.05, divr=0.1), 100, 0),
):
    try:
        theta = f"{m.theta(k, 100, t):.6f}"
    except ZeroDivisionError:
        theta = "ZeroDivisionError"
    print(f"  {name}: price {m.price(k, 100, t):.6f}, theta {theta}")

print("pyfeng from", pf.__file__)
sys.exit(1 if wrong else 0)
