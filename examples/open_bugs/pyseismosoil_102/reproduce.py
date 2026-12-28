"""PySeismoSoil #102: does SVM() treat Vs_cap=np.True_ as True, and refuse a Vs_cap below the surface Vs?

Exit 0 if every case is right, 1 if not. Needs PySeismoSoil; check_patch.py runs it with and without patch.diff.
"""

import os
import sys
import zlib

import numpy as np

import PySeismoSoil
from PySeismoSoil.class_svm import SVM

wrong = 0


def report(ok, name, text):
    global wrong
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {text}")


# "True" means a bedrock of 1000 m/s. z1=100 is the report's case; z1=2 takes the short branch for shallow profiles.
for z1 in (100, 2):
    for cap in (True, np.True_):
        svm = SVM(256, z1=z1, Vs_cap=cap)
        vs = svm.base_profile.vs_profile[:, 1]
        last = svm.get_discretized_profile(fixed_thk=1).vs_profile[-1, 1]
        rising = bool(np.all(np.diff(vs) >= 0))
        report(svm.bedrock_Vs == vs[-1] == last == 1000 and rising, f"z1={z1}, Vs_cap={cap!r}",
               f"bedrock_Vs {svm.bedrock_Vs!r}, profile ends at {vs[-1]:.1f}, discretized ends at {last:.1f}, "
               f"{'never falls' if rising else 'FALLS with depth'}")

# "False" means no cap.
for cap in (False, np.False_):
    try:
        svm = SVM(256, z1=100, Vs_cap=cap)
        report(svm.has_bedrock_Vs is False and svm.bedrock_Vs is None, f"Vs_cap={cap!r}", "no bedrock")
    except ValueError as e:
        report(False, f"Vs_cap={cap!r}", f"ValueError: {e}")

# Below the surface Vs (187.9 m/s here): an error that names Vs_cap.
for cap in (150.0, 0, -500):
    try:
        vs = SVM(256, z1=100, Vs_cap=cap).base_profile.vs_profile[:, 1]
        report(False, f"Vs_cap={cap}", f"accepted, profile goes {vs[0]:.1f} -> {vs[1]:.1f} -> {vs[-1]:.1f}")
    except ValueError as e:
        report("Vs_cap" in str(e), f"Vs_cap={cap}", f"ValueError: {e}")

# Not part of this patch: a cap just above the surface Vs still starts its ramp at eta * Vs_cap, below the surface Vs.
vs = SVM(256, z1=100, Vs_cap=200).base_profile.vs_profile[:, 1]
print(f"left as it is, Vs_cap=200: profile goes {vs[0]:.1f} -> {vs[1]:.1f} -> {vs[-1]:.1f}")

# Calls that were right already: compared bit for bit between the two runs by check_patch.py.
CAPS = {"True": True, "False": False, "400 to 2000": (400, 550.5, 760, 1000, 1500.0, 2000)}
for name, caps in CAPS.items():
    crc = n = 0
    for vs30 in range(175, 1000, 25):
        for z1 in (None, 5, 30, 100, 600):
            for cap in caps if isinstance(caps, tuple) else (caps,):
                for eta in (0.65, 0.9, 1.0):
                    profile = SVM(vs30, z1=z1, Vs_cap=cap, eta=eta, iterate=vs30 % 50 == 0).base_profile.vs_profile
                    crc = zlib.crc32(profile.tobytes(), crc)
                    n += 1
    print(f"checksum {crc:08x} Vs_cap {name} ({n} profiles)")

print("PySeismoSoil from", os.path.dirname(PySeismoSoil.__file__))
sys.exit(1 if wrong else 0)
