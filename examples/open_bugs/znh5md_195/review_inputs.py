"""Second reviewer's inputs, none of them in other_inputs.py. Run by check_patch.py --review, before and after the patch.

Each line gives value/step/time lengths for every group in the file, and whether step and time hold the right numbers.
"""

import sys
import tempfile
import warnings
from pathlib import Path

import h5py
import MDAnalysis as mda
import numpy as np
from ase import Atoms
from ase.calculators.singlepoint import SinglePointCalculator

import znh5md

warnings.simplefilter("ignore")


def frames(n, atoms=2, **info):
    out = []
    for i in range(n):
        a = Atoms("H" * atoms, positions=np.arange(3.0 * atoms).reshape(atoms, 3) + i, cell=np.eye(3) * 5, pbc=True)
        a.info.update(info)
        out.append(a)
    return out


def with_calc(batch):
    for a in batch:
        a.set_velocities(np.ones((len(a), 3)))
        a.calc = SinglePointCalculator(a, energy=1.5, forces=np.ones((len(a), 3)))
    return batch


def report(label, f, dt=0.5):
    good, bad = [], []

    def visit(name, item):
        if isinstance(item, h5py.Group) and "value" in item:
            n, step, time = len(item["value"]), item["step"][()], item["time"][()]
            right = np.array_equal(step, np.arange(1, n + 1)) and np.allclose(time, np.arange(1, n + 1) * dt)
            (good if right else bad).append(f"{name.split('/', 1)[1]} {n}/{np.size(step)}/{np.size(time)}")

    f.visititems(visit)
    print(f"{label}: {len(good)} groups ok, {len(bad)} WRONG" + "".join(f"; {b}" for b in bad))


def read(label, path, atoms=2):
    try:
        u = mda.Universe.empty(atoms, trajectory=False)
        u.load_new(str(path), format="H5MD", convert_units=False)
        times = [float(ts.time) for ts in u.trajectory]
        print(f"{label}, MDAnalysis: {len(times)} frames, last time {times[-1]}")
    except Exception as error:
        print(f"{label}, MDAnalysis: {type(error).__name__}")


with tempfile.TemporaryDirectory() as tmp:

    def attempt(label, batches, dt=0.5, mdanalysis=False, **kwargs):
        path = Path(tmp, label.replace(" ", "_") + ".h5")
        try:
            for batch in batches:
                znh5md.IO(path, timestep=dt, store="time", **kwargs).extend(batch)
        except Exception as error:
            print(f"{label}: {type(error).__name__}: {error}")
            return path
        with h5py.File(path, "r") as f:
            report(label, f, dt)
        if mdanalysis:
            read(label, path)
        return path

    attempt("energy forces velocities", [with_calc(frames(n)) for n in (2, 3, 1)], mdanalysis=True)
    attempt("chunk size 2 and gzip", [frames(5), frames(7)], chunk_size=2, compression="gzip", compression_opts=4)
    attempt("pbc_group off", [frames(2), frames(3)], pbc_group=False)
    attempt("include position only", [frames(2, val=1.0), frames(3, val=1.0)], include=["position"])
    attempt("vector per frame", [frames(2, dip=np.ones(3)), frames(3, dip=np.ones(3))])
    attempt("whole number timestep", [frames(2), frames(3)], dt=2)
    attempt("1 then 1000 frames", [frames(1), frames(1000)], mdanalysis=True)

    path = Path(tmp, "groups.h5")
    for group, n in (("a", 2), ("b", 4), ("a", 3), ("b", 1)):
        znh5md.IO(path, particles_group=group, timestep=0.5, store="time").extend(frames(n))
    with h5py.File(path, "r") as f:
        report("two particle groups in turn", f)

    path = Path(tmp, "factory.h5")
    io = znh5md.IO(file_factory=lambda: h5py.File(path, "a"), particles_group="atoms", timestep=0.5, store="time")
    try:
        io.create_file()
        io.extend(frames(2))
        io.extend(frames(3))
        with h5py.File(path, "r") as f:
            report("file_factory", f)
    except Exception as error:
        print(f"file_factory: {type(error).__name__}: {error}")

    path = Path(tmp, "empty.h5")
    io = znh5md.IO(path, timestep=0.5, store="time")
    for batch in (frames(2), [], frames(3), []):
        io.extend(batch)
    with h5py.File(path, "r") as f:
        report("empty batches in between", f)
    print("empty batches in between, ZnH5MD reads", len(io[:]), "frames, last x", io[-1].positions[0, 0])

    # Now that the last batch is visible to a reader, an observable that stops early is visible too.
    attempt("value missing in the last of 2 batches", [frames(2, val=1.0), frames(3)], mdanalysis=True)
    attempt("value missing in the last 2 of 3 batches", [frames(2, val=1.0), frames(3), frames(3)], mdanalysis=True)

    # A time series whose own step numbers are not 1, 2, 3, ... (as another program would write it).
    path = attempt("own numbering, first batch", [frames(3)])
    with h5py.File(path, "a") as f:
        for item in f["particles/atoms"].values():
            for grp in [item, *(x for x in item.values() if isinstance(x, h5py.Group))]:
                if "step" in grp:
                    grp["step"][:] = [0, 10, 20]
                    grp["time"][:] = [0.0, 5.0, 10.0]
    znh5md.IO(path, timestep=0.5, store="time").extend(frames(2))
    with h5py.File(path, "r") as f:
        print("own numbering 0, 10, 20 then a batch of 2: step", f["particles/atoms/position/step"][:].tolist())

print("znh5md from", znh5md.__file__)
sys.exit(0)
