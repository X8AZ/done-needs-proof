"""Inputs the report does not mention. Prints the lengths of value / step / time; run by check_patch.py --more."""

import sys
import tempfile
import warnings
from pathlib import Path

import h5py
import numpy as np
from ase import Atoms

import znh5md

warnings.simplefilter("ignore")


def frames(n, atoms=2, **info):
    out = []
    for _ in range(n):
        a = Atoms("H" * atoms, positions=np.arange(3.0 * atoms).reshape(atoms, 3), cell=np.eye(3) * 5, pbc=True)
        a.info.update(info)
        out.append(a)
    return out


def show(label, f, *names):
    parts = []
    for name in names:
        g = f[name]
        n, step, time = len(g["value"]), g["step"][()], g["time"][()]
        if step.ndim == 0:
            parts.append(f"{name.split('/')[-1]} {n}/single number")
            continue
        right = np.array_equal(step, np.arange(1, n + 1)) and np.allclose(time, np.arange(1, n + 1) * 0.5)
        parts.append(f"{name.split('/')[-1]} {n}/{len(step)}/{len(time)} {'ok' if right else 'WRONG'}")
    print(f"{label}: " + ", ".join(parts))


POS, VAL = "particles/atoms/position", "observables/atoms/val"

with tempfile.TemporaryDirectory() as tmp:

    def run(label, batches, names=(POS,), **kwargs):
        path = Path(tmp, label.replace(" ", "_") + ".h5")
        for store, batch in batches:
            znh5md.IO(path, timestep=0.5, store=store, **kwargs).extend(batch)
        with h5py.File(path, "r") as f:
            show(label, f, *names)
        return path

    T, L = "time", "linear"
    run("one batch", [(T, frames(5))])
    five = run("append one by one", [(T, frames(1))] * 5)
    run("different numbers of atoms", [(T, frames(2, 2)), (T, frames(3, 6)), (T, frames(1, 4))])
    run("number that starts in batch 2", [(T, frames(2)), (T, frames(3, val=1.5)), (T, frames(4, val=2.5))], (POS, VAL))
    run("text", [(T, frames(2, val="a")), (T, frames(3, val="b"))], (POS, VAL))
    run("number missing in batch 2", [(T, frames(2, val=1.0)), (T, frames(3)), (T, frames(4, val=2.0))], (POS, VAL))
    run("number missing in the last batch", [(T, frames(2, val=1.0)), (T, frames(3))], (POS, VAL))
    run("fixed shape", [(T, frames(2)), (T, frames(3))], variable_shape=False)
    run("linear only", [(L, frames(2)), (L, frames(3))])
    run("time, then linear", [(T, frames(2)), (L, frames(3))])
    run("time, then linear, then time", [(T, frames(2)), (L, frames(3)), (T, frames(1))])

    path = Path(tmp, "handle.h5")
    with h5py.File(path, "w") as f:
        io = znh5md.IO(file_handle=f, particles_group="atoms", timestep=0.5, store="time")
        io.extend(frames(2))
        io.extend(frames(3))
        show("open file handle", f, POS)

    # A file as written without the patch: step and time cut back by the last batch, then one more batch.
    path = run("complete file", [(T, frames(4))])
    with h5py.File(path, "a") as f:
        for item in [v for g in ("particles/atoms", "observables/atoms") if g in f for v in f[g].values()]:
            for grp in [item, *(x for x in item.values() if isinstance(x, h5py.Group))]:
                if "step" in grp:
                    grp["step"].resize((2,))
                    grp["time"].resize((2,))
        show("the same file cut short", f, POS)
    znh5md.IO(path, timestep=0.5, store="time").extend(frames(3))
    with h5py.File(path, "r") as f:
        show("the cut file after one more batch", f, POS)

    # A reader that uses step and time.
    import MDAnalysis as mda

    try:
        u = mda.Universe.empty(2, trajectory=False)
        u.load_new(str(five), format="H5MD", convert_units=False)
        times = [float(ts.time) for ts in u.trajectory]
        print(f"MDAnalysis {mda.__version__}, 5 appended frames: times {times}")
    except Exception as error:
        print(f"MDAnalysis {mda.__version__}, 5 appended frames: {type(error).__name__}: {error}")

    run("linear, then time", [(L, frames(2))])
    try:
        run("linear, then time", [(T, frames(3))])
    except Exception as error:
        print(f"linear, then time: {type(error).__name__}: {error}")

print("znh5md from", znh5md.__file__)
sys.exit(0)
