"""Extra inputs tried by the reviewer of the Lmo #406 patch (run on the patched Lmo; takes a few minutes).

For each fit: is the p-value the upper tail, and which model has the lowest AICc with the new and with the old tail?
"""

import warnings

import numpy as np
from scipy.special import ndtri
from scipy.stats import chi2, gamma, gumbel_r, logistic, lognorm, norm, t

import lmo
from lmo.inference import GMMResult, fit

warnings.simplefilter("error")  # as the project's own pytest settings do


def make(stat, n_arg=2, n_con=4, n_samp=100):
    return GMMResult(n_samp, 1, 1, (0.0,) * n_arg, True, stat, np.zeros(n_con), np.eye(n_con))


def aicc(r, p):
    k = r.n_arg
    with np.errstate(divide="ignore"):
        return 2 * (k - np.log(p)) + 2 * k * (k + 1) / (r.n_samp - k - 1)


def show(label, r):
    up = chi2.sf(r.statistic, r.n_extra)
    same = np.isclose(r.j_test.pvalue, up, rtol=1e-9, atol=0)
    print(f"   {label}: J = {r.statistic:.3g}, n_extra {r.n_extra}, p {r.j_test.pvalue:.3g}, upper tail: {same}")


rng = np.random.default_rng(406)

print("1. lmo.inference.fit called directly, n_extra 1, no scipy distribution object")
x = rng.normal(5, 3, 400)
show("normal data", fit(lambda q, m, s: m + s * ndtri(q), [5, 3], 400, lmo.l_moment(x, [1, 2, 3]), k=1, random_state=1))

print("2. trimmed L-moments of heavy-tailed data (Student t, 2 degrees of freedom), trim 1, n_extra 3")
x = t(2).rvs(400, random_state=rng)
for d in (norm, logistic):
    show(d.name, d.l_fit(x, trim=1, n_extra=3, full_output=True, random_state=1))

print("3. a model with a shape parameter, several GMM steps: gamma data")
x = gamma(3).rvs(400, random_state=rng)
show("gamma", gamma.l_fit(x, floc=0, n_extra=2, full_output=True, random_state=1))

print("4. n_extra 0 must still raise ValueError")
r = norm.l_fit(x, full_output=True)
for a in ("j_test", "AIC", "AICc"):
    try:
        print("  ", a, getattr(r, a))
    except ValueError as e:
        print("  ", a, "ValueError:", e)

print("5. hand-made J values, 2 parameters, n_extra 2")
for j in (0.0, 1e-12, 5.991464547107979, 700.0, 1400.0, 1500.0, np.inf, np.nan):
    r = make(j)
    try:
        a = f"{r.AIC:.4g}"
    except RuntimeWarning as e:
        a = f"RuntimeWarning ({e})"
    with np.errstate(divide="ignore"):
        old = 2 * (2 - np.log(chi2.cdf(j, 2)))
    print(f"   J {j:.4g}: p {r.j_test.pvalue:.4g}, significant {bool(r.j_test.is_significant())}, AIC {a}, old AIC {old:.4g}")

print("6. smaller J must give a larger p and a smaller AIC, n_extra 1 to 6")
print("  ", all(
    (np.diff([make(j, 2, 2 + e).j_test.pvalue for j in np.linspace(0, 60, 200)]) < 0).all()
    and (np.diff([make(j, 2, 2 + e).AIC for j in np.linspace(0, 60, 200)]) > 0).all() for e in range(1, 7)))

print("7. model choice by AICc: 20 samples of 300 from each true model, three two-parameter candidates")
cands = (norm, gumbel_r, logistic)
for true in cands:
    new = old = 0
    for i in range(20):
        x = true.rvs(1, 2, size=300, random_state=rng)
        rs = {d.name: d.l_fit(x, n_extra=2, full_output=True, random_state=i + 1) for d in cands}
        new += min(rs, key=lambda k: aicc(rs[k], rs[k].j_test.pvalue)) == true.name
        old += min(rs, key=lambda k: aicc(rs[k], chi2.cdf(rs[k].statistic, 2))) == true.name
    print(f"   true {true.name}: right model chosen {new} of 20 with the patch, {old} of 20 before")

print("8. 5% test on true models the note did not cover, 200 fits each")
for d, n, e in ((gumbel_r, 300, 1), (logistic, 1000, 2), (norm, 100, 2)):
    j = np.array([
        d.l_fit(d.rvs(size=n, random_state=rng), n_extra=e, full_output=True, random_state=i + 1).statistic
        for i in range(200)
    ])
    print(f"   {d.name}, {n} values, n_extra {e}: rejected {(chi2.sf(j, e) < 0.05).sum()} of 200 (10 expected)")

print("9. a parameter held fixed (floc=0): n_extra counts it as fitted")
j = []
for i in range(200):
    r = norm.l_fit(rng.normal(0, 2, 300), floc=0, n_extra=2, full_output=True, random_state=i + 1)
    j.append(r.statistic)
j = np.array(j)
print(f"   loc stayed at {r.args[0]}; n_arg {r.n_arg}, n_extra {r.n_extra}; rejected {(chi2.sf(j, 2) < 0.05).sum()} of 200"
      f" with 2 degrees of freedom, {(chi2.sf(j, 3) < 0.05).sum()} of 200 with 3")

print("10. random_state=0 and 1, each used twice on the same data")
x = rng.normal(size=200)
for s in (0, 1):
    a, b = (norm.l_fit(x, n_extra=2, full_output=True, random_state=s).statistic for _ in range(2))
    print(f"   random_state={s}: same J both times: {a == b}")
