"""Count wrong BPOSD predictions on 200,000 seeded shots of the report's circuit and of a colour code made by Stim.

Exit 1 if the errors are at the level seen without the patch (more than 9,000 for either circuit).
"""

import sys
from pathlib import Path

import numpy as np
import stim
import stimbposd

SHOTS = 200_000
circuits = {
    "report's circuit": stim.Circuit("""
R 0 1
X_ERROR(1e-5) 0
X_ERROR(0.25) 1
CNOT 0 1
M 0 1
DETECTOR rec[-1]
OBSERVABLE_INCLUDE(0) rec[-2]
"""),
    "colour code, distance 3": stim.Circuit.generated(
        "color_code:memory_xyz",
        distance=3,
        rounds=3,
        after_clifford_depolarization=0.005,
        before_measure_flip_probability=0.005,
        after_reset_flip_probability=0.005,
    ),
}
bad = False
for name, circuit in circuits.items():
    shots, truth = circuit.compile_detector_sampler(seed=5).sample(SHOTS, separate_observables=True)
    unique, inverse = np.unique(shots, axis=0, return_inverse=True)
    predictions = stimbposd.BPOSD(circuit.detector_error_model()).decode_batch(unique)[inverse.ravel()]
    wrong = int((predictions != truth).any(axis=1).sum())
    bad |= wrong > 9000
    print(f"{name}: {wrong} wrong of {SHOTS}")
print(f"stimbposd from {Path(stimbposd.__file__).parent.parent}")
sys.exit(bad)
