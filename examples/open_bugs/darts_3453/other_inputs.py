"""Compare MASE, MSSE and MARRE with a plain NumPy calculation on 1000 made-up inputs (random, fixed seed).

The inputs mix 1 to 3 components, missing values, seasonal steps m from 1 to 3, forecasts with samples and quantiles,
and series that are constant or exactly seasonal. Each answer is the mean error divided by the scale; if the scale is
zero it is NaN, or the metric's perfect score when the mean error is zero too.
Exit 0 = every answer agrees, exit 1 = some do not.
"""

import logging
import sys
import warnings

import numpy as np

import darts
from darts import TimeSeries
from darts.metrics import marre, mase, msse

logging.disable(logging.WARNING)
warnings.simplefilter("ignore", RuntimeWarning)
rng = np.random.default_rng(3453)

# {(metric, was the scale zero): [answers, wrong answers]}
tally = {(name, zero): [0, 0] for zero in (True, False) for name in ("MASE", "MSSE", "MARRE")}
kinds = {}


def reference(errors, scale, perfect):
    """errors (time, component, quantile), scale (component)"""
    out = np.empty(errors.shape[1:])
    for c, q in np.ndindex(out.shape):
        e = errors[:, c, q]
        e = e[~np.isnan(e)]
        mean = e.mean() if len(e) else np.nan
        if scale[c] == 0:
            out[c, q] = perfect if mean == 0 else np.nan
        else:
            out[c, q] = mean / scale[c]
    return out.ravel()


for _ in range(1000):
    n_comp, m = int(rng.integers(1, 4)), int(rng.integers(1, 4))
    n_in, n_out = int(rng.integers(m + 2, 12)), int(rng.integers(1, 9))
    vals = rng.integers(0, 50, (n_in + n_out, n_comp)).astype(float)
    for c in range(n_comp):  # about half of the components repeat every m steps, or never change
        kind = rng.integers(4)
        if kind == 0:
            vals[:, c] = vals[0, c]
        elif kind == 1:
            vals[:, c] = np.resize(vals[:m, c], n_in + n_out)
    n_samples = int(rng.choice([1, 5]))
    noise = rng.integers(-9, 10, (n_out, n_comp, n_samples)) * (
        rng.random((n_out, n_comp, 1)) < rng.choice([0, 0.5, 1])
    )
    pred_vals = vals[n_in:, :, None] + noise
    if rng.random() < 0.3:
        pred_vals[rng.random((n_out, n_comp)) < 0.3] = np.nan
    q = [0.25, 0.5, 0.75] if n_samples > 1 and rng.random() < 0.5 else [0.5]

    series = TimeSeries.from_values(vals)
    insample, actual = series[:n_in], series[n_in:]
    pred = actual.with_values(pred_vals)
    at_q = np.stack([np.quantile(pred_vals, x, axis=2) for x in q], axis=2)
    diff = vals[n_in:, :, None] - at_q
    step = vals[m:n_in] - vals[: n_in - m]
    seen = np.where(np.isnan(at_q[:, :, 0]), np.nan, vals[n_in:])
    kwargs = {"component_reduction": None, **({"q": q} if len(q) > 1 else {})}
    for name, got, errors, scale, perfect in (
        ("MASE", mase(actual, pred, insample, m=m, **kwargs), np.abs(diff), np.abs(step).mean(axis=0), 1),
        ("MSSE", msse(actual, pred, insample, m=m, **kwargs), diff**2, (step**2).mean(axis=0), 1),
        ("MARRE", marre(actual, pred, **kwargs), 100 * np.abs(diff), np.nanmax(seen, 0) - np.nanmin(seen, 0), 0),
    ):
        want = reference(errors, scale, perfect)
        good = np.isclose(np.atleast_1d(got), want, rtol=1e-12, atol=0, equal_nan=True)
        zero = np.repeat(scale == 0, len(q))
        for z in (True, False):
            tally[name, z][0] += int((zero == z).sum())
            tally[name, z][1] += int((~good & (zero == z)).sum())
        for g, w in zip(np.atleast_1d(got)[~good], want[~good]):
            key = f"{g:g} where {w:g} is right" if np.isnan(w) else "a different number"
            kinds[key] = kinds.get(key, 0) + 1

for (name, zero), (n, wrong) in tally.items():
    print(f"{'FAIL' if wrong else 'ok  '} {name}, {'zero' if zero else 'other'} scale: {wrong} of {n} answers wrong")
print("the wrong answers:", kinds or "none")
print("darts from", darts.__file__)
sys.exit(1 if kinds else 0)
