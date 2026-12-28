# qclib #221: `LdMcSpecialUnitary` with no control qubits

**Check it in two minutes** (needs `uv` and `git`; downloads qclib's source at commit `a0969be42048` and its
dependencies, about 400 MB unpacked):

    uv run --quiet --no-project --python 3.13 --with 'qclib @ https://github.com/qclib/qclib/archive/a0969be42048b408bc48c4306c4d72fd971aae6c.zip' --with numpy==2.5.5 --with qiskit==2.6.3 --with scipy==1.18.1 python check_patch.py

It runs `reproduce.py` on that commit, then on a copy with `patch.diff` applied, and compares each circuit's matrix with
the expected one:

| Case | Right before | Right after |
|---|---|---|
| the report's matrix, 0 controls | **0 of 1, `TypeError: 'numpy.ndarray' object is not callable`** | 1 of 1 |
| 100 random SU(2) matrices, 0 controls | **0 of 100, the same error** | 100 of 100 |
| the same through `ldmcsu()` and `transpile` | **0 of 100, a `TranspilerError`** | 100 of 100 |
| the same with 1 control | 100 of 100 | 100 of 100 |
| the same with 3 controls | 100 of 100 | 100 of 100 |

**The project's own tests** (all of `test/` with pytest, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 182 | 0 | 19 |
| After | 183 | 0 | the same 19 |

No test changed outcome. The extra pass is the new regression test, which fails without the fix. The 19 skipped tests
need SynQ, which was not installed. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

With no controls, `_define` called `self.unitary(...)`. That is the gate's matrix, not a method. The call was meant for
the circuit, so the patch changes one line:

    self.definition.unitary(self.unitary, self.target_qubit)

`Mcg`, in `qclib/gates/mcg.py`, already does the same for zero controls. The new test, `test_lcmcsu_op_without_controls`,
is 11 lines in `test/gates/test_ldmcsu.py`.

## What to know before merging

- **The other class in the same file, `Ldmcsu`, is also wrong with no controls, and says nothing.** It returns the
  identity for every matrix: 104 of 104 in `other_inputs.py` (output in `other_inputs.txt`). The report does not mention
  it and this patch does not touch it. `Mcg` never sends it zero controls. `MultiTargetMCSU2.multi_target_mcsu2` passes a
  single matrix on to it whatever the number of controls; we did not check whether anything in qclib does that with none.
- Inside qclib, only `cvoqram.py` uses `LdMcSpecialUnitary`, and always with two or more controls. The bug therefore
  reaches only people who call the gate themselves.
- `inverse()`, `control(1)` and an empty `ctrl_state` also work with zero controls after the patch (`other_inputs.txt`).

## What this does not show

- One platform. The full suite ran with one set of versions (qiskit 2.6.3). `check_patch.py` gave the same result with
  qiskit 1.0.2 on Python 3.12.
- The project's CI runs `python -m unittest` on Python 3.12. We ran the same folder with pytest on 3.13 instead.
- The project's tests, the new one included, draw random matrices without a seed, so each run uses different ones.
- We read the issue only through a page-reading model's summary, and did not look for other people's fixes.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. No person has reviewed it. Nothing has
been sent to the project.

The repository has no contribution guide or pull request template, and we found no rule on AI-written patches in it. Its
CI runs the unit tests on every pull request to `master`. Whoever sends this should say that an AI wrote it.
