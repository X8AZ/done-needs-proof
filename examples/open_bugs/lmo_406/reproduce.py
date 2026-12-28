"""jorenham/Lmo issue 406: GMMResult.j_test reports the wrong tail of the chi-squared distribution.

Data from a Weibull distribution, fitted with a normal (wrong) and a Weibull (right) model, as in the report.
Run with any Python that has lmo installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import lmo
import numpy as np
from scipy.stats import chi2, norm, weibull_min

x = weibull_min(2).rvs(500, random_state=np.random.default_rng(12345))

ok = True
aicc = {}
for dist in (norm, weibull_min):
    # The report uses random_state=0, but l_fit ignores a seed of 0, so its numbers change from run to run.
    r = dist.l_fit(x, n_extra=2, full_output=True, random_state=1)
    want = chi2.sf(r.statistic, r.n_extra)
    good = bool(np.isclose(r.j_test.pvalue, want, rtol=1e-6, atol=0))
    ok &= good
    aicc[dist.name] = r.AICc
    print(
        f"{'ok  ' if good else 'FAIL'} {dist.name}: J = {r.statistic:.1f}, p-value {r.j_test.pvalue:.3f}, "
        f"expected {want:.3f}, AICc {r.AICc:.1f}"
    )

best = min(aicc, key=aicc.get)
ok &= best == "weibull_min"
print(f"{'ok  ' if best == 'weibull_min' else 'FAIL'} model with the lowest AICc: {best}, expected weibull_min")

print("lmo from", lmo.__file__)
sys.exit(0 if ok else 1)
