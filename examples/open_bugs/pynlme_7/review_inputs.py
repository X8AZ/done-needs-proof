"""Inputs the report does not mention, chosen by the reviewer. Run as: python check_patch.py review_inputs.py

Data and model from the report. Exit 0 if every check is ok, 1 if any fails.
"""

import sys
import warnings
from pathlib import Path

import numpy as np
import pynlme
from pynlme import nlmefit

warnings.simplefilter("ignore")
t0 = np.linspace(0.5, 4, 8)
group = np.repeat(np.arange(1, 9), len(t0))
t = np.tile(t0, 8)
y = (1 + np.repeat(np.linspace(-0.35, 0.35, 8), len(t0))) * np.exp(-0.4 * t) + 0.06 * np.sin(t * group)
checks = []


def fit(**options):
    """The log-likelihood, or the name of the exception."""
    kw = dict(ParamTransform=[1, 1], REParamsSelect=[1], ApproximationType="FOCE", RefineBeta0="off") | options
    try:
        return float(nlmefit(t[:, None], y, group, None, lambda p, x: p[0] * np.exp(-p[1] * x[:, 0]), np.log([1.0, 0.4]), **kw)[2].logl)
    except Exception as error:
        return type(error).__name__


def check(ok, name, got):
    checks.append(bool(ok))
    print("ok  " if ok else "FAIL", f"{name}: {got}")


default = fit()
for name, options in {
    "optim_fun='fminunc' (Python name)": {"optim_fun": "fminunc"},
    "OptimFun=None": {"OptimFun": None},
    "OptimFun=<a function>": {"OptimFun": min},
    "ApproximationType='foce' in lower case, fminunc": {"ApproximationType": "foce", "OptimFun": "fminunc"},
    "compat='r' FOCE, fminunc": {"compat": "r", "OptimFun": "fminunc"},
    "compat='r' LME, fminunc": {"compat": "r", "ApproximationType": "LME", "OptimFun": "fminunc"},
    "compat='r' RELME proportional, fminunc": {
        "compat": "r", "ApproximationType": "RELME", "ErrorModel": "proportional", "OptimFun": "fminunc"},
    "LME, fminunc (already refused)": {"ApproximationType": "LME", "OptimFun": "fminunc"},
}.items():
    got = fit(**options)
    check(got == "NotImplementedError", name, got)
for name, options in {
    "OptimFun='FMINSEARCH' is still the default fit": {"OptimFun": "FMINSEARCH"},
    "TolX and MaxIter without TolFun is still the default fit": {"Options": {"TolX": 1e-3, "MaxIter": 50}},
    "TolFun=0 is still the default fit": {"Options": {"TolFun": 0}},
}.items():
    got = fit(**options)
    check(got == default, name, got)
for name, options in {
    "tol_fun=1e-2 (Python name) stops earlier": {"tol_fun": 1e-2},
    "TolFun=1e-4 stops earlier": {"Options": {"TolFun": 1e-4}},
}.items():
    got = fit(**options)
    check(isinstance(got, float) and got < default, name, got)
both = {"REParamsSelect": [1, 2], "CovPattern": np.ones((2, 2))}
got = fit(**both, Options={"TolFun": 1e-2}), fit(**both)
check(got[0] != got[1], "full covariance, TolFun=1e-2 changes the fit", got)
got = fit(Options={"TolFun": None})
check(got == "TypeError", "TolFun=None is an error, as it already is for LME", got)

print(f"{sum(checks)} of {len(checks)} inputs as they should be")
print(f"pynlme from {Path(pynlme.__file__).parent.parent}")
sys.exit(0 if all(checks) else 1)
