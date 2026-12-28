"""The report's two examples. Exit 1 if either is wrong, 0 if both are right."""

import sys
from pathlib import Path

import numpy as np
import stim
import stimbposd

bad = False


def check(what, got, want):
    global bad
    bad |= got != want
    print(f"{'ok  ' if got == want else 'FAIL'} {what}: {got}, expected {want}")


circuit = stim.Circuit("""
R 0 1
X_ERROR(1e-5) 0
X_ERROR(0.25) 1
CNOT 0 1
M 0 1
DETECTOR rec[-1]
OBSERVABLE_INCLUDE(0) rec[-2]
""")
dem = circuit.detector_error_model()  # error(0.25) D0, then error(1e-05) D0 L0
syndrome = np.array([[1]], dtype=bool)
for decoder in (stimbposd.BPOSD, stimbposd.BPLSD):
    check(f"1. {decoder.__name__}, L0 flipped", decoder(dem).decode_batch(syndrome).tolist(), [[False]])

plain = stim.DetectorErrorModel("logical_observable L1\nerror(0.02) D2 D3")
repeated = stim.DetectorErrorModel("logical_observable L1\nerror(0.02) D2 D3 D2 D2 L0 L0")
syndrome = np.array([[0, 0, 1, 1]], dtype=bool)
want = stimbposd.BPOSD(plain).decode_batch(syndrome)[0].tolist()
check("2. BPOSD, repeated targets", stimbposd.BPOSD(repeated).decode_batch(syndrome)[0].tolist(), want)

# Stim itself is the reference for what a repeated target means.
certain = stim.DetectorErrorModel("error(1) D2 D3 D2 D2 L0 L0")
detectors, observables, _ = certain.compile_sampler().sample(1)
print(f"     Stim samples that error as detectors {np.flatnonzero(detectors[0]).tolist()}, L0 {bool(observables[0][0])}")

print(f"stimbposd from {Path(stimbposd.__file__).parent.parent}")
sys.exit(bad)
