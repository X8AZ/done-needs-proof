"""Reviewer's extra inputs for mdtraj #2217. Prints the residue numbers for each; it does not judge them.

Run it with mdtraj 1.11.2 as released, with patch.diff applied, and with mdtraj/core/topology.py from
upstream pull request #2218 (commit a04c3ba1). The three outputs are recorded in result.json under "review".
"""

import sys, numpy as np, mdtraj as md, warnings

warnings.simplefilter("ignore")
C = md.element.carbon


def mk(*chains):
    "each chain a list of (resSeq, n_atoms)"
    t = md.Topology()
    for ch in chains:
        c = t.add_chain()
        for rs, n in ch:
            r = t.add_residue("GLY", c, rs)
            for _ in range(n):
                t.add_atom("C", C, r)
    return t


nums = lambda t: [r.resSeq for r in t.residues]
R = mk([(42, 1), (43, 2)])


def bonded():
    b = mk([(42, 2)])
    b.add_bond(b.atom(0), b.atom(1))
    j = mk().join(b, keep_resSeq=False)
    return nums(j), j.n_bonds, j.n_atoms


def nomut():
    l = mk([(5, 1)])
    r = mk([(9, 1)])
    l.join(r, keep_resSeq=False)
    return nums(l), nums(r)


def deleted():
    l = mk([(1, 1), (2, 1)])
    l.delete_atom_by_index(1)
    return nums(l.join(l, keep_resSeq=False))


def alldeleted():
    l = mk([(7, 1)])
    l.delete_atom_by_index(0)
    return nums(l.join(R, keep_resSeq=False))


def stack(l, r, **k):
    f = lambda t: md.Trajectory(np.zeros((2, t.n_atoms, 3), dtype=np.float32), t)
    s = f(l).stack(f(r), **k)
    return nums(s.topology), s.xyz.shape


def none_resseq():
    l = mk([(3, 1)])
    l.residue(0).resSeq = None
    return nums(l.join(R, keep_resSeq=False))


def split():  # atoms whose order differs from residue order
    l = md.Topology()
    c = l.add_chain()
    a = l.add_residue("A", c, 1)
    b = l.add_residue("B", c, 9)
    l.add_atom("C", C, b)
    l.add_atom("C", C, a)
    return nums(l.join(R, keep_resSeq=False))


def df():
    l = md.Topology.from_dataframe(mk([(4, 1), (8, 1)]).to_dataframe()[0])
    return nums(l.join(R, keep_resSeq=False))


cases = [
    ("empty left, keep_resSeq=True", lambda: nums(mk().join(R))),
    ("empty+empty", lambda: nums(mk().join(mk(), keep_resSeq=False))),
    ("left 5, empty right", lambda: nums(mk([(5, 1)]).join(mk(), keep_resSeq=False))),
    ("left one chain, no residues", lambda: nums(mk([]).join(R, keep_resSeq=False))),
    ("left ends in an empty chain", lambda: nums(mk([(5, 1)], []).join(R, keep_resSeq=False))),
    ("left last resSeq -3", lambda: nums(mk([(-3, 1)]).join(R, keep_resSeq=False))),
    ("left last resSeq 0", lambda: nums(mk([(0, 1)]).join(R, keep_resSeq=False))),
    ("empty left, right has two chains", lambda: nums(mk().join(mk([(42, 1)], [(1, 1), (2, 1)]), keep_resSeq=False))),
    ("empty left, bond kept", bonded),
    ("inputs not modified", nomut),
    ("last residue's atom deleted", deleted),
    ("only atom deleted", alldeleted),
    ("subset([]) left", lambda: nums(R.subset([]).join(R, keep_resSeq=False))),
    ("chained joins from empty", lambda: nums(mk().join(R, keep_resSeq=False).join(R, keep_resSeq=False))),
    ("left atoms added out of residue order", split),
    ("left from dataframe", df),
    ("left resSeq None", none_resseq),
    ("Trajectory.stack, empty left", lambda: stack(mk(), R, keep_resSeq=False)),
    ("Trajectory.stack, empty left, keep", lambda: stack(mk(), R)),
    ("not a Topology", lambda: mk().join(3, keep_resSeq=False)),
]
for n, f in cases:
    try:
        o = f()
    except Exception as e:
        o = f"{type(e).__name__}: {e}"
    print(f"{n:40} {o}")
