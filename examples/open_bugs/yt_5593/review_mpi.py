"""A real MPI run for yt-project/yt issue 5593, added by the second agent. Exit 0 = all as expected, exit 1 = not.

A made-up snapshot in four files is profiled by 2 and by 3 processes, for "ngp" and "cic", and compared with sums over
the particles written here in numpy. Needs mpi4py, an mpiexec and h5py:
    uv run --no-project --python 3.13 --with yt==4.4.4 --with unyt==3.1.0 --with h5py --with mpi4py --with mpich \\
        python check_patch.py review_mpi.py
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import h5py
import numpy as np
import yt

BINS = 6
X, Y, VX, VY, M = (("all", f"particle_{s}") for s in ("position_x", "position_y", "velocity_x", "velocity_y", "mass"))


def worker(folder):
    yt.enable_parallelism(suppress_logging=True)
    yt.set_log_level("critical")
    from mpi4py import MPI

    ds = yt.load(os.path.join(folder, "snap_000.0.hdf5"))
    box = {f: (ds.quan(0, "code_length"), ds.quan(1, "code_length")) for f in (X, Y)}
    for deposition in ("ngp", "cic"):
        p = yt.create_profile(
            ds.all_data(), [X, Y], [VX, VY], n_bins=BINS, extrema=box, logs={X: False, Y: False}, weight_field=M, deposition=deposition
        )
        out = [p.weight.to("code_mass"), *(a[f].to("code_velocity") for f in (VX, VY) for a in (p, p.standard_deviation))]
        np.save(os.path.join(folder, f"{deposition}_{MPI.COMM_WORLD.size}_{MPI.COMM_WORLD.rank}.npy"), np.array([a.d for a in out]))


def snapshot(folder, files=4, n=1000):
    rng = np.random.default_rng(5593)
    header = dict.fromkeys(("Time", "Redshift", "Omega0", "OmegaLambda"), 0.0)
    header |= dict.fromkeys((f"Flag_{s}" for s in ("Cooling", "Sfr", "Feedback", "StellarAge", "Metals")), 0)
    count = np.array([0, n, 0, 0, 0, 0])
    header |= {"NumPart_ThisFile": count, "NumPart_Total": files * count, "NumPart_Total_HighWord": 0 * count}
    header |= {"MassTable": np.zeros(6), "NumFilesPerSnapshot": files, "BoxSize": 1.0, "HubbleParam": 1.0}
    pos, vel, mass = rng.random((files * n, 3)), rng.normal(size=(files * n, 3)) + [0, 5, 0], rng.random(files * n)
    for i in range(files):
        part = slice(i * n, (i + 1) * n)
        with h5py.File(os.path.join(folder, f"snap_000.{i}.hdf5"), "w") as f:
            f.create_group("Header").attrs.update(header)
            f["PartType1/Coordinates"], f["PartType1/Velocities"], f["PartType1/Masses"] = pos[part], vel[part], mass[part]
            f["PartType1/ParticleIDs"] = np.arange(n) + i * n
    return pos * BINS, vel, mass


def expected(pos, vel, mass, deposition):
    """Weight, then mean and standard deviation of each field, in every bin."""
    corner = pos[:, :2] - 0.5 if deposition == "cic" else pos[:, :2]
    low = np.floor(corner).astype(int)
    frac = corner - low
    if deposition == "ngp":
        parts = [(low[:, 0], low[:, 1], mass)]
    else:
        parts = [
            (low[:, 0] + i, low[:, 1] + j, mass * np.abs(1 - i - frac[:, 0]) * np.abs(1 - j - frac[:, 1])) for i in (0, 1) for j in (0, 1)
        ]
    i, j, w = (np.concatenate(a) for a in zip(*parts, strict=True))
    keep = (i >= 0) & (i < BINS) & (j >= 0) & (j < BINS)
    i, j, w = i[keep], j[keep], w[keep]

    def total(values):
        out = np.zeros((BINS, BINS))
        np.add.at(out, (i, j), values)
        return out

    weight = total(w)
    out = [weight]
    for k in (0, 1):
        v = np.tile(vel[:, k], len(parts))[keep]
        mean = total(w * v) / weight
        out += [mean, np.sqrt(total(w * (v - mean[i, j]) ** 2) / weight)]
    return np.array(out)


if len(sys.argv) > 1:
    worker(sys.argv[1])
    sys.exit()

mpiexec = Path(shutil.which("mpiexec")).resolve()
env = {**os.environ, "LD_LIBRARY_PATH": str(mpiexec.parents[1] / "lib")}  # where the mpich wheel keeps its library
bad = 0
with tempfile.TemporaryDirectory() as tmp:
    particles = snapshot(tmp)
    for size in (2, 3):
        cmd = [str(mpiexec), "-n", str(size), sys.executable, __file__, tmp]
        subprocess.run(cmd, env=env, check=True, capture_output=True, timeout=300)
        for deposition in ("ngp", "cic"):
            right = expected(*particles, deposition)
            runs = [np.load(os.path.join(tmp, f"{deposition}_{size}_{rank}.npy")) for rank in range(size)]
            errors = np.max([np.abs(run - right).max(axis=(1, 2)) for run in runs], axis=0)
            names = ("weight", "mean 1", "spread 1", "mean 2", "spread 2")
            wrong = [name for name, e in zip(names, errors, strict=True) if not e < 1e-5]
            bad += bool(wrong)
            print(f"FAIL {size} processes, {deposition}: wrong in {', '.join(wrong)}" if wrong else f"ok   {size} processes, {deposition}")

print("yt from", yt.__file__)
sys.exit(1 if bad else 0)
