"""Inputs the report does not mention, chosen by the second agent. Exit 1 if any is wrong, 0 if none is.

Run it with the command in NOTE.md: `python check_patch.py review_inputs.py`.
Lines starting with "info" are measurements, not checks: they hold for the patch's limits and never fail.
"""

import hashlib
import itertools
import sys
from pathlib import Path

import numpy as np
import stim
import stimbposd
from scipy.sparse import csc_matrix
from stimbposd import config
from stimbposd.bp_osd import create_decoder
from stimbposd.dem_to_matrices import detector_error_model_to_check_matrices as convert

wrong = total = 0
rng = np.random.default_rng(1)


def check(what, got, want):
    global wrong, total
    total += 1
    wrong += got != want
    print(f"{'ok  ' if got == want else 'FAIL'} {what}: {got}" + ("" if got == want else f", expected {want}"))


def columns(matrix):
    return [np.flatnonzero(c).tolist() for c in matrix.toarray().T]


# 1. Repeated targets, also across components: one certain error, compared with what Stim samples.
bad = 0
for _ in range(2000):
    parts = [
        " ".join(f"{'L' if rng.random() < 0.3 else 'D'}{rng.integers(3)}" for _ in range(rng.integers(1, 6)))
        for _ in range(rng.integers(1, 4))
    ]
    dem = stim.DetectorErrorModel("detector D2\nlogical_observable L2\nerror(1) " + " ^ ".join(parts))
    m = convert(dem)
    detectors, observables, _ = dem.compile_sampler().sample(1)
    bad += bool((m.check_matrix.toarray()[:, 0] != detectors[0]).any())
    bad += bool((m.observables_matrix.toarray()[:, 0] != observables[0]).any())
check("random repeated targets, mismatches with Stim in 2000 models", bad, 0)


# 2. Two to six parallel errors with random observables: the true likeliest set, by adding up every combination.
def not_likeliest(low, high):
    bad = 0
    for _ in range(1000):
        n = int(rng.integers(2, 7))
        probs = rng.uniform(low, high, n)
        masks = [int(x) for x in rng.integers(0, 4, n)]
        lines = [f"error({p}) D0" + "".join(f" L{b}" for b in (0, 1) if x >> b & 1) for p, x in zip(probs, masks)]
        m = convert(stim.DetectorErrorModel("logical_observable L1\n" + "\n".join(lines)))
        exact = np.zeros(4)
        for hits in itertools.product((0, 1), repeat=n):
            if sum(hits) % 2:
                mask, weight = 0, 1.0
                for hit, p, x in zip(hits, probs, masks):
                    weight *= p if hit else 1 - p
                    mask ^= x * hit
                exact[mask] += weight
        got = sum(1 << b for b in columns(m.observables_matrix)[0])
        bad += bool(exact[got] < exact.max() - 1e-12)
    return bad


check("parallel errors, p up to 0.05, not the likeliest in 1000 models", not_likeliest(0.001, 0.05), 0)
check("parallel errors, p up to 0.5, not the likeliest in 1000 models", not_likeliest(0.001, 0.5), 0)
above_half = not_likeliest(0.3, 0.95)

# 3. Small models by hand: detectors and observables of each column.
for what, text, want in (
    ("all detectors cancel", "error(0.1) D0 D0 L0\nerror(0.1) D0", ([[], [0]], [[0], []])),
    ("one component cancels", "error(0.1) D0 D1 ^ D2 D2 L0\nerror(0.1) D2 D3", ([[0, 1], [2, 3]], [[0], []])),
    ("likeliest only when added up", "error(0.1) D0 L0\nerror(0.1) D0 L0\nerror(0.15) D0", ([[0]], [[0]])),
    ("zero probability last", "error(0.1) D0\nerror(0) D0 L0", ([[0]], [[]])),
    (
        "repeat block",
        "repeat 2 {\nerror(0.2) D0 D1\nerror(0.01) D0 D1 L0\nshift_detectors 1\n}",
        ([[0, 1], [1, 2]], [[], []]),
    ),
    ("same detectors, other route", "error(0.2) D0 D1 ^ D1 D2\nerror(0.01) D0 D3 L0 ^ D3 D2", ([[0, 2]], [[]])),
):
    m = convert(stim.DetectorErrorModel(text))
    check(what, (columns(m.check_matrix), columns(m.observables_matrix)), want)

try:
    convert(stim.DetectorErrorModel("error(0.1) D0 D1 D2"), allow_undecomposed_hyperedges=False)
    check("a real hyperedge is still refused when asked", False, True)
except ValueError:
    check("a real hyperedge is still refused when asked", True, True)


# 4. Models without disagreeing errors must convert to the same matrices as on main.
def fingerprint(m):
    parts = (m.check_matrix, m.observables_matrix, m.edge_check_matrix, m.edge_observables_matrix)
    data = b"".join(x.toarray().tobytes() for x in (*parts, m.hyperedge_to_edge_matrix)) + m.priors.tobytes()
    return hashlib.sha1(data).hexdigest()[:12]


for task, distance, decompose, want in (
    ("surface_code:rotated_memory_x", 5, True, "70404e18d16b"),
    ("surface_code:unrotated_memory_z", 3, False, "dfabffdc4a34"),
    ("repetition_code:memory", 7, True, "be71c6ed1b1f"),
):
    circuit = stim.Circuit.generated(
        task, distance=distance, rounds=distance, after_clifford_depolarization=0.01, before_measure_flip_probability=0.01
    )
    m = convert(circuit.detector_error_model(decompose_errors=decompose))
    check(f"matrices unchanged, {task} distance {distance}", fingerprint(m), want)


# 5. Distance-3 colour codes: wrong predictions, and what one column per distinct error would give.
def separate_columns(dem):
    errors = [e for e in dem.flattened() if e.type == "error"]
    h = np.zeros((dem.num_detectors, len(errors)), np.uint8)
    obs = np.zeros((dem.num_observables, len(errors)), np.uint8)
    for j, e in enumerate(errors):
        for t in e.targets_copy():
            if t.is_relative_detector_id():
                h[t.val, j] ^= 1
            elif t.is_logical_observable_id():
                obs[t.val, j] ^= 1
    decoder = create_decoder(
        pcm=csc_matrix(h),
        priors=[e.args_copy()[0] for e in errors],
        max_iter=config.DEFAULT_MAX_BP_ITERS,
        bp_method=config.DEFAULT_BP_METHOD,
        osd_order=max(0, min(config.DEFAULT_OSD_ORDER, h.shape[1] - h.shape[0])),
        osd_method=config.DEFAULT_OSD_METHOD,
        input_vector_type="syndrome",
    )
    return lambda shots: np.array([obs @ decoder.decode(s.astype(np.uint8)) % 2 for s in shots], dtype=bool)


info = []
for rounds, p, limits in ((3, 0.001, (2100, 2150)), (3, 0.01, (15800, 18000)), (6, 0.005, (12000, 14000))):
    circuit = stim.Circuit.generated(
        "color_code:memory_xyz",
        distance=3,
        rounds=rounds,
        after_clifford_depolarization=p,
        before_measure_flip_probability=p,
        after_reset_flip_probability=p,
    )
    dem = circuit.detector_error_model()
    shots, truth = circuit.compile_detector_sampler(seed=11).sample(200_000, separate_observables=True)
    unique, inverse = np.unique(shots, axis=0, return_inverse=True)
    counts = [
        int((f(unique)[inverse.ravel()] != truth).any(axis=1).sum())
        for f in (stimbposd.BPOSD(dem).decode_batch, stimbposd.BPLSD(dem).decode_batch, separate_columns(dem))
    ]
    name = f"colour code, {rounds} rounds, noise {p}"
    for decoder, count, limit in zip(("BPOSD", "BPLSD"), counts, limits):
        check(f"{name}, {decoder} makes under {limit} errors ({count})", count < limit, True)
    info.append(f"info {name}: BPOSD {counts[0]} wrong of 200000, with one column per distinct error {counts[2]}")

print(f"{wrong} of {total} checks wrong")
print("\n".join(info))
print(f"info p from 0.3 to 0.95: not the likeliest in {above_half} of 1000 models")
print(f"stimbposd from {Path(stimbposd.__file__).parent.parent}")
sys.exit(wrong > 0)
