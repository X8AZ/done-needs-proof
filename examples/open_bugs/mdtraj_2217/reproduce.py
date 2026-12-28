"""mdtraj/mdtraj issue 2217: Topology.join(..., keep_resSeq=False) on an empty left topology.

Run with any Python that has mdtraj installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import mdtraj as md


def one_residue(resSeq):
    top = md.Topology()
    residue = top.add_residue("LIG", top.add_chain(), resSeq)
    top.add_atom("C", md.element.carbon, residue)
    return top


def joined(left):
    try:
        out = left.join(one_residue(42), keep_resSeq=False)
    except IndexError as exc:
        return f"IndexError: {exc}"
    return [r.resSeq for r in out.residues]


no_atoms = md.Topology()
no_atoms.add_residue("GLY", no_atoms.add_chain(), 7)

ok = True
for name, left, want in (
    ("left has residue 7 (always worked)", one_residue(7), [7, 8]),
    ("left is empty (the report)", md.Topology(), [1]),
    ("left has residue 7 but no atoms", no_atoms, [7, 8]),
):
    got = joined(left)
    ok &= got == want
    print(f"{'ok  ' if got == want else 'FAIL'} {name}: residue numbers {got}, expected {want}")

print("mdtraj from", md.__file__)
sys.exit(0 if ok else 1)
