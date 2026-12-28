"""Compare the installed lifelines' qth_survival_time with the code before the patch, on inputs outside the report.

On an unpatched lifelines nothing differs. On a patched one this shows what the patch changes, and what it leaves alone.
Exit 1 = some percentile is not the first time at or under the level, exit 0 = none.
"""

import sys
import timeit
import warnings

import numpy as np
import pandas as pd

import lifelines
from lifelines import AalenAdditiveFitter, CoxPHFitter, KaplanMeierFitter, WeibullAFTFitter
from lifelines.datasets import load_rossi, load_waltons
from lifelines.utils import qth_survival_time as now

warnings.simplefilter("ignore")


def before(q, curve):
    if curve.iloc[-1] > q:
        return np.inf
    return curve.index[(-curve).searchsorted([-q])[0]]


def first(q, curve):
    return next((t for t, value in curve.items() if value <= q), np.inf)


rng = np.random.default_rng(1766)
differ = 0
for _ in range(20000):
    k = int(rng.integers(1, 30))
    values = np.sort(rng.random(k) if rng.random() < 0.5 else rng.integers(0, 11, k) / 10)[::-1]
    curve = pd.Series(values, index=np.sort(rng.random(k)))
    q = [rng.random(), rng.integers(0, 11) / 10, values[rng.integers(k)]][rng.integers(3)]
    differ += now(q, curve) != before(q, curve)
print(f"20000 random curves that never rise: {differ} answers differ from before")

rossi, waltons = load_rossi(), load_waltons()
km = KaplanMeierFitter()
fits = {
    "Kaplan-Meier, waltons, curve and interval": pd.concat(
        [km.fit(waltons["T"], waltons["E"]).survival_function_, km.confidence_interval_], axis=1
    ),
    "Cox, rossi": CoxPHFitter().fit(rossi, "week", "arrest").predict_survival_function(rossi),
    "Weibull AFT, rossi": WeibullAFTFitter().fit(rossi, "week", "arrest").predict_survival_function(rossi),
}
for penalizer in (0.1, 1.0, 10.0):
    aaf = AalenAdditiveFitter(coef_penalizer=penalizer).fit(rossi, "week", "arrest")
    fits[f"Aalen additive, rossi, coef_penalizer={penalizer}"] = aaf.predict_survival_function(rossi)
total = 0
for name, curves in fits.items():
    pairs = [(q, curves[c]) for q in np.linspace(0.05, 0.95, 19).round(2) for c in curves]
    changed = sum(now(q, s) != before(q, s) for q, s in pairs)
    wrong = sum(now(q, s) != first(q, s) for q, s in pairs)
    total += wrong
    rising = int((curves.diff() > 0).any().sum())
    print(f"{name}: {rising} of {curves.shape[1]} curves rise; {len(pairs)} percentiles, {changed} changed, {wrong} wrong now")


def show(f, curve):
    try:
        return f(0.5, curve)
    except Exception as error:
        return type(error).__name__


nan = np.nan
for name, values in (
    ("never reached, NaN at the end", [1, 0.9, nan]),
    ("reached, NaN at the end", [1, 0.4, nan]),
    ("NaN before it is reached", [1, nan, 0.4]),
    ("all NaN", [nan, nan]),
    ("empty", []),
):
    curve = pd.Series(values, dtype=float)
    print(f"{name}, {values}: {show(before, curve)} -> {show(now, curve)}")

for k in (50, 100000):
    curve = pd.Series(np.linspace(1, 0, k))
    t = [min(timeit.repeat(lambda f=f: f(0.5, curve), number=200, repeat=5)) / 200 * 1e6 for f in (before, now)]
    print(f"{k} time points: {t[0]:.0f} us -> {t[1]:.0f} us (varies by machine)")

print("lifelines from", lifelines.__file__, file=sys.stderr)
sys.exit(1 if total else 0)
