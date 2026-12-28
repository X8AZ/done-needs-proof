"""The report's example: 3 batches of 10 frames with store="time". Exit 1 if any step or time is not as long as value."""

import sys
import tempfile
from pathlib import Path

import h5py
import numpy as np
from ase import Atoms

import znh5md

wrong = 0
with tempfile.TemporaryDirectory() as tmp:
    io = znh5md.IO(Path(tmp, "mwe.h5"), timestep=0.5, store="time")
    for batch in range(3):
        io.extend(
            [Atoms("H2", positions=[[0, 0, 0], [0, 0, 0.74]], cell=np.eye(3) * 5, pbc=True) for _ in range(10)]
        )
    with h5py.File(io.filename, "r") as f:
        groups = []
        f.visititems(lambda name, item: groups.append(name) if isinstance(item, h5py.Group) and "value" in item else None)
        for name in groups:
            n, step, time = len(f[name]["value"]), f[name]["step"][()], f[name]["time"][()]
            ok = np.array_equal(step, np.arange(1, n + 1)) and np.array_equal(time, np.arange(1, n + 1) * 0.5)
            wrong += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {name}: value {n} step {len(step)} time {len(time)}")

print("znh5md from", znh5md.__file__)
sys.exit(1 if wrong else 0)
