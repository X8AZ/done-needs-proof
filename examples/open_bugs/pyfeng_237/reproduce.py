"""quants-net/PyFENG issue 237: BsmDisp.theta does not match the decay of BsmDisp.price.

The two cases of the report. The expected theta is minus the slope in time of an independently written
displaced-diffusion price, so it uses no PyFENG code. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import math
import sys

import pyfeng as pf
from scipy.special import ndtr


def own_price(s, k, t, v, b, a, r, q, c):
    grow = math.exp((r - q) * t)
    f = (b * s + (1 - b) * a) * grow
    kd = b * k + (1 - b) * a * grow
    sg = b * v * math.sqrt(t)
    d1 = math.log(f / kd) / sg + sg / 2
    return math.exp(-r * t) / b * c * (f * ndtr(c * d1) - kd * ndtr(c * (d1 - sg)))


ok = True
h = 1e-5
for name, (s, k, t, v, b, a, r, q, c) in {
    "call": (100, 100, 1, 0.2, 0.5, 100, 0.05, 0.10, 1),
    "put": (100, 90, 1, 0.2, 0.25, 100, 0.05, 0.01, -1),
}.items():
    m = pf.BsmDisp(sigma=v, beta=b, pivot=a, intr=r, divr=q)

    def own(u):
        return own_price(s, k, u, v, b, a, r, q, c)

    price, theta = float(m.price(k, s, t, cp=c)), float(m.theta(k, s, t, cp=c))
    want = (own(t - h) - own(t + h)) / (2 * h)
    slope = float(m.price(k, s, t - h, cp=c) - m.price(k, s, t + h, cp=c)) / (2 * h)
    good = abs(theta - want) < 1e-6 and abs(price - own(t)) < 1e-10
    ok &= good
    print(
        f"{'ok  ' if good else 'FAIL'} {name}: theta {theta:.6f}, expected {want:.6f}, "
        f"slope of PyFENG's own price {slope:.6f}"
    )

print("pyfeng from", pf.__file__)
sys.exit(0 if ok else 1)
