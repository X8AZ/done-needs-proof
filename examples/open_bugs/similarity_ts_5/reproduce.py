"""alejandrofdez-us/similarity-ts issue 5: finite input with duplicate samples gives nan.

Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import math
import sys
import warnings

import numpy as np
import similarity_ts
from similarity_ts.metrics.js import Js
from similarity_ts.metrics.kl import Kl

# 999 equal readings and one that is 0.0005 away, against 50 spread-out readings.
idle = np.append(np.full(999, 0.5), 0.5005).reshape(-1, 1)
spread = np.linspace(0, 1, 50).reshape(-1, 1)
report = np.array([[0.0], [0.0], [9.53674316e-07]])
same = np.zeros((3, 1))

ok = True
for name, x, y in (("the report's input", report, report), ("a nearly flat series", idle, spread), ("all samples equal", same, same)):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        kl, js = float(Kl.kl_divergence(x, y)), float(Js().compute_distance(x, y))
    good = math.isfinite(kl) and math.isfinite(js) and not caught
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {name}: kl {kl:.6f}, js {js:.6f}, warnings {len(caught)}")

print("similarity_ts from", similarity_ts.__path__[0])
sys.exit(0 if ok else 1)
