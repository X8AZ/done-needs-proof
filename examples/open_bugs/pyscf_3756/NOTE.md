# PySCF #3756: FFTDF Gamma-point integrals crash when memory is short

**Check it in two minutes** (needs `uv` and `git`; downloads the PySCF 2.15.1 wheel; nothing is compiled):

    uv run --no-project --python 3.13 --with pyscf==2.15.1 --with numpy==2.5.5 --with scipy==1.18.1 python check_patch.py

It runs `reproduce.py` on 2.15.1 as released, then on a copy with `patch.diff` applied. The patched file is identical in
2.15.1 and on `master` (`d01fdccd6cf0`); the script checks that first. "Right" means equal to the integrals computed with
ample memory, to 1e-10.

| | Before | After |
|---|---|---|
| Memory for 27 or 26 orbital pairs (`nao` is 26) | right | right |
| Memory for 25 pairs, the report's case, or for 1 | **TypeError**: buffer is too small for requested array | right |
| No memory left | **ValueError**: negative dimensions are not allowed | right |
| `FFTDF.get_eri`, cubic cell, 70 MB to spare | right | right |
| The same crystal and memory, skewed lattice vectors | **TypeError**, as above | right |

The two cells describe the same crystal, and with ample memory their integrals agree to 1e-13. The skewed one needs a
mesh about three times larger, so the same memory holds fewer orbital pairs.

**The project's own tests** at that commit: all of `pyscf/pbc/df/test`, `pbc/mp/test` and `pbc/ci/test`, plus
`cc/test_rccsd.py`, `scf/test_hf.py`, `scf/test_newton.py` and `tdscf/test_rhf.py` under `pbc`:

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 352 | 0 | 3 |
| After | 353 | 0 | 3 |

No test changed outcome. The extra pass is the new test, which fails without the fix. 23 of the existing tests reach the
patched function. `python compare.py` recounts the table from `outcomes.json`.

## Cause and fix

`_contract_compact` turns the free memory into a number of orbital pairs, `blksize`, and allocates one buffer of that
size. It then fills the buffer row by row of the lower triangle, and a row cannot be split: the last one has `nao` pairs.
Nothing kept `blksize` at `nao` or more.

The patch adds that minimum, in one line and a comment, plus a 13-line test. When there was already enough memory for one
row, `blksize` is what it was, so nothing changes for calls that worked.

## For the maintainer to decide

- **Memory use can now go above `max_memory`** in the cases that used to crash, because one full row is always processed.
  Other block sizes in `pbc/df` have a minimum in the same way (`max(16, ...)`, `max(2048, ...)`). The report would also
  have accepted a clear memory error, and your review template prefers a clear failure to a silent fallback; if you want
  that here, raise an error or log a warning in place of the new line. Splitting rows would keep to the limit, but is a
  larger change.
- `_contract_plain`, next to it, has a related weakness that the patch leaves alone: with no memory left it stops at a
  bare `assert blksize > 0`. It does not overrun its buffer.

## What this does not show

- The whole test suite was not run, only the files above. The project's `pytest.ini` leaves out its high-cost tests.
- One platform (Linux, Python 3.13). PySCF's own C code was compiled from the commit; libcint, libxc, xcfun, OpenBLAS and
  `libsolvent.so` came from the 2.15.1 wheel.
- `reproduce.py` cuts the report's mesh from 63 to 21 points a side to save time. The report's script as we have it, with
  the full mesh, was also run at the commit: it fails without the patch and passes with it.
- The lattice pair is ours; the report's own pair was not in the summary we worked from. We did not open the issue page.
- Peak memory was not measured. No second agent and no person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test, the scripts and this note. Nothing has been sent to the
project. The reporter said they may send a fix of their own, so check the issue first.

`AI_POLICY.md` allows AI-assisted patches if the use is disclosed, with the tool and how it was used, and if a person has
reviewed the code, can explain it, and submits it themselves. An agent may not open the pull request. The policy also asks
people not to let AI speak for them in issues and pull requests, so this note should not be pasted there. The pull
request template asks for a summary, the linked issue, the tests, and a line on AI use.
