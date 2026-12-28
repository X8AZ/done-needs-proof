"""Which circuits made by Stim can hit part 1 of the bug? Needs only stim; does not use stimbposd or the patch.

Counts sets of detectors flipped by errors that disagree about the observables, and how many of those sets end with an
error that is not the likeliest (the case where the unpatched code keeps the wrong observables). Stim merges errors with
the same detectors and observables, so no adding up is needed.
"""

from collections import defaultdict
from pathlib import Path

import stim

tasks = Path(__file__).with_name("affected_tasks.txt").read_text().split()
hit = total = 0
for task in tasks:
    for distance in (3, 5, 7):
        dem = stim.Circuit.generated(
            task,
            distance=distance,
            rounds=distance,
            after_clifford_depolarization=0.005,
            before_measure_flip_probability=0.005,
            after_reset_flip_probability=0.005,
        ).detector_error_model()
        groups = defaultdict(list)
        for e in dem.flattened():
            if e.type == "error":
                targets = e.targets_copy()
                dets = frozenset(t.val for t in targets if t.is_relative_detector_id())
                obs = frozenset(t.val for t in targets if t.is_logical_observable_id())
                groups[dets].append((e.args_copy()[0], obs))
        clash = [g for g in groups.values() if len({obs for _, obs in g}) > 1]
        wrong = sum(g[-1][0] < max(p for p, _ in g) for g in clash)
        total += 1
        hit += wrong > 0
        if clash:
            counts = f"{len(groups)} detector sets, {len(clash)} disagree, {wrong} end with a less likely error"
            print(f"{task} distance {distance}: {counts}")
print(f"circuits affected: {hit} of {total}")
