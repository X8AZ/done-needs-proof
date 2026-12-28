"""Second check, by an agent that did not write the patch: inputs neither the report nor other_inputs.py has.

Each line compares lifelines' own answers with the plain definition: the first time the curve is at or under the level,
inf if there is none. Exit 1 = some answer differs from it, exit 0 = none.
"""

import sys
import warnings

import matplotlib

matplotlib.use("Agg")
import numpy as np
import pandas as pd

import lifelines
from lifelines import (
    AalenAdditiveFitter,
    BreslowFlemingHarringtonFitter,
    CoxPHFitter,
    CRCSplineFitter,
    KaplanMeierFitter,
    LogNormalFitter,
)
from lifelines.datasets import load_gbsg2, load_kidney_transplant, load_larynx, load_lung, load_rossi, load_waltons
from lifelines.plotting import qq_plot
from lifelines.utils import median_survival_times, qth_survival_time, qth_survival_times

warnings.simplefilter("ignore")
LEVELS = (0.1, 0.25, 0.5, 0.75, 0.9)
bad = 0


def first(q, curve):
    return next((t for t, value in curve.items() if value <= q), np.inf)


def report(name, pairs, extra=""):
    global bad
    pairs = list(pairs)
    wrong = sum(got != want for got, want in pairs)
    bad += wrong
    print(f"{name}: {wrong} of {len(pairs)} wrong{extra}")


def model(name, curves, percentile):
    pairs = [(g, first(p, curves[c])) for p in LEVELS for g, c in zip(np.ravel(percentile(p)), curves)]
    report(
        name,
        pairs,
        f" ({int((curves.diff() > 0).any().sum())} of {curves.shape[1]} curves rise, "
        f"{int(curves.isna().any().sum())} have NaN)",
    )


def shown(f):
    try:
        return repr(f())
    except Exception as error:
        return type(error).__name__


rossi, waltons = load_rossi(), load_waltons()

# 1-4: the additive model on four other data sets
gbsg2 = pd.get_dummies(load_gbsg2(), drop_first=True).astype(float)
for name, df, t, e in (
    ("1 lung", load_lung().dropna(), "time", "status"),
    ("2 larynx", load_larynx(), "time", "death"),
    ("3 gbsg2", gbsg2, "time", "cens"),
    ("4 kidney transplant", load_kidney_transplant(), "time", "death"),
):
    aaf = AalenAdditiveFitter(coef_penalizer=1.0).fit(df, t, e)
    model(f"{name}, Aalen additive", aaf.predict_survival_function(df), lambda p: aaf.predict_percentile(df, p=p))

# 5: one person at a time
aaf = AalenAdditiveFitter(coef_penalizer=1.0).fit(rossi, "week", "arrest")
curves = aaf.predict_survival_function(rossi)
report(
    "5 predict_median, one row at a time, persons 40-44 and 186-190",
    ((float(aaf.predict_median(rossi.iloc[[i]])), first(0.5, curves[i])) for i in [*range(40, 45), *range(186, 191)]),
)

# 6-8: Cox with strata (each stratum has its own times), Cox and AFT given survival to a time
cox = CoxPHFitter().fit(rossi, "week", "arrest", strata=["race"])
# with strata the curves come back grouped by stratum, the percentiles in the order asked for
model(
    "6 Cox with strata", cox.predict_survival_function(rossi)[rossi.index], lambda p: cox.predict_percentile(rossi, p=p)
)
cox = CoxPHFitter().fit(rossi, "week", "arrest")
after = np.full(len(rossi), 20)
model(
    "7 Cox, conditional_after=20",
    cox.predict_survival_function(rossi, conditional_after=after),
    lambda p: cox.predict_percentile(rossi, p=p, conditional_after=after),
)
spline = CoxPHFitter(baseline_estimation_method="spline", n_baseline_knots=3).fit(rossi, "week", "arrest")
model(
    "8 Cox with a spline baseline",
    spline.predict_survival_function(rossi),
    lambda p: spline.predict_percentile(rossi, p=p),
)

# 11: a spline regression whose hazard is not forced to stay positive
every = {"beta_": "age + fin + race + prio - 1", "gamma0_": "1", "gamma1_": "1", "gamma2_": "1"}
crc = CRCSplineFitter(3).fit(rossi, "week", "arrest", regressors=every)
model("11 CRC spline regression", crc.predict_survival_function(rossi), lambda p: crc.predict_percentile(rossi, p=p))

# 9-10: one-curve estimators
T, E = waltons["T"], waltons["E"]
for name, fit in (
    ("9 Breslow-Fleming-Harrington", BreslowFlemingHarringtonFitter().fit(T, E)),
    ("10 Kaplan-Meier, left censored", KaplanMeierFitter().fit_left_censoring(T, E)),
):
    model(name, fit.survival_function_, fit.percentile)

# 12: the documented use for an interval around the median, where everyone dies and where half do not
for name, km in (
    ("12a interval, everyone dies", KaplanMeierFitter().fit(np.arange(1, 9))),
    ("12b interval, curve stays high", KaplanMeierFitter().fit(np.arange(1, 9), [1, 0, 1, 0, 0, 1, 0, 0])),
):
    ci = km.confidence_interval_
    report(
        name,
        zip(np.ravel(median_survival_times(ci)), [first(0.5, ci[c]) for c in ci]),
        f", {int(ci.isna().sum().sum())} NaN",
    )

# 13: each level is half of the curve's own value
km = KaplanMeierFitter().fit(T, E)
S = km.survival_function_.iloc[:, 0]
report(
    "13 conditional_time_to_event_",
    zip(np.ravel(km.conditional_time_to_event_), [first(v / 2, S) - t for t, v in S.items()]),
)

# 14: the caller in plotting.py
ax = qq_plot(LogNormalFitter().fit(T, E))
print(f"14 qq_plot draws {len(ax.collections[0].get_offsets())} points")

# 15-20: shapes and types
up = [1.0, 0.4, 0.6, 0.3]
report(
    "15 several levels, one repeated",
    zip(np.ravel(qth_survival_times([0.5, 0.5, 0.35, 0.0, 1.0], pd.Series(up))), [1, 1, 3, np.inf, 0]),
)
days = pd.date_range("2020-01-01", periods=4)
report("16 dates as index", [(qth_survival_time(0.5, pd.Series(up, index=days)), days[1])])
print(
    "17 float32 curve [1, 0.5, 0.4], level 0.4:",
    shown(lambda: float(qth_survival_time(0.4, pd.Series(np.float32([1, 0.5, 0.4]))))),
)
report("18 list and numpy array", [(qth_survival_times(0.5, up), 1), (qth_survival_times(0.5, np.array(up)), 1)])
report(
    "19 one time point",
    [
        (qth_survival_time(0.5, pd.Series([0.4], index=[7])), 7),
        (qth_survival_time(0.5, pd.Series([0.6], index=[7])), np.inf),
    ],
)
nullable = pd.Series([1.0, None, 0.4, 0.6], dtype="Float64")
print("20 pandas Float64 with a missing value, [1, <NA>, 0.4, 0.6]:", shown(lambda: qth_survival_time(0.5, nullable)))
print(
    "21 pandas Float64, nothing missing, [1, 0.6, 0.4]:",
    shown(lambda: qth_survival_time(0.5, pd.Series([1.0, 0.6, 0.4], dtype="Float64"))),
)

# 22: the same answers as on curves held level where they rise
many = np.linspace(0.05, 0.95, 19)
report(
    "22 same answers as with a running minimum",
    zip(np.ravel(qth_survival_times(many, curves)), np.ravel(qth_survival_times(many, curves.cummin()))),
)

print("lifelines from", lifelines.__file__, file=sys.stderr)
sys.exit(1 if bad else 0)
