# qiskit-ionq #293: transpiling `U` to native gates drops the global phase

**Check it in two minutes** (needs `uv` and `git`; fetches the project at the commit below, sends nothing to IonQ):

    uv run --no-project --python 3.13 --with "qiskit==2.6.3" --with "qiskit-ionq @ git+https://github.com/qiskit-community/qiskit-ionq@03572a838de8eb2fbd21fb979d427b6ee7699aff" python check_patch.py

It runs `reproduce.py` on the project as it is, then on a copy with `patch.diff` applied:

| | Before | After |
|---|---|---|
| The report's `U(0, 0, 0)` | **off by a factor i** (phase π/2) | equals the identity |
| Worst of 200 random `U` gates | **phase off by 0.9965 π** | 0 |
| `U` with symbolic angles, bound after transpiling | **phase off by 0.42 π** | 0 |
| Hadamard test of the compiled `U(0, 0, 0)`: probability of 0, should be 1 | **0.5** | 1 |

**The project's own tests** (the whole suite, commit `03572a838de8`, Python 3.13, qiskit 2.6.3, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 519 | 0 | 0 |
| After | 523 | 0 | 0 |

No test changed outcome. The four extra passes are one new regression test with four sets of angles; all four fail
without the fix. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

`u_gate_equivalence` registers `U(θ, φ, λ)` as GPI2, GPI, GPI2 with no global phase. Multiplied out, those three gates
are `U` times a factor. The patch records the missing phase, `(φ + λ - π)/2`, on the registered circuit. That is one
changed line of code and three added docstring lines in `qiskit_ionq/ionq_equivalence_library.py`, plus the test. The
gates and their angles stay the same.

## What to decide before merging

- **`CX` has the same fault, and this patch does not fix it.** `CX` to native is off by π/4 before and after. The
  registered rule through `MS` is off by +π/4 and the one through `ZZ` by -π/4. So circuits with two-qubit gates can
  still come out with a wrong global phase: `CZ` is off by π/4 and `RZZ(0.3)` by π/2 with the patch. `CH`, `CU`, `CP`
  and `SWAP` also stay off. The issue is about `U`, so the patch stops there, but it also asks to check controlled
  decompositions, and those go through `CX`. The reviewer tried the same one-argument change in a scratch copy, with
  `global_phase=-np.pi / 4` for the `MS` rule and `+np.pi / 4` for the `ZZ` rule: every gate listed here came out right
  and the 523 tests passed. It is not in `patch.diff`. **We suggest asking the maintainers whether they want it in the
  same pull request.**
  `python other_inputs.py` prints these numbers, and `other_inputs.txt` has them for both versions.
- **Job metadata changes.** The `global_phase` value in the `qiskit_header` of a submitted job is now the real one, so
  it is often not 0 for native circuits. The gates sent are the same, and the OpenQASM 3 text used for mid-circuit
  measurement has no `gphase` line before or after.

## Second check

A second agent repeated both runs above in a fresh clone and environment and got the same outcome for every test id.
It tried 12 more kinds of input (`review_inputs.py`, output in `review_inputs.txt`): other named gates, chains of `U`,
three-qubit circuits, shared parameters, large angles, the round trip back to standard gates, a compiled block under a
control, IonQ's own optimizer at levels 1 to 3, and submitted jobs. All one-qubit cases are wrong before and right
after. The `CX`-based ones stay wrong, as said above.

## What this does not show

- Measured probabilities of a circuit run as it is were right before and are unchanged. The phase matters only when
  the compiled block is controlled or compared as a matrix.
- Nothing was run on IonQ's service or hardware.
- `GPI2TwiceIsGPI` in `rewrite_rules.py` says in its docstring that it ignores a global phase. We did not look into it.
- One Python version, one qiskit version, one platform.
- The issue was read through a summary by a page-reading model, not word for word. On 28 December 2026 that summary
  showed no comments and no linked pull request. **Check again before sending.**
- The reviewer was another agent of the same model. No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

The repository has no AI rule of its own, but its CONTRIBUTING.md starts with "First read the overall project
contributing guidelines" and links Qiskit's. Those do have one (`docs/devguide/contributing.md` in Qiskit/qiskit, read
on 28 December 2026). A person must open the pull request and do all the talking, must have reviewed and understood all
the code and be able to explain it without an LLM writing the explanation, and must disclose the AI use in the
description. Posting by an agent is forbidden, and work to which a person added nothing beyond prompting is rejected. A contributor licence agreement must be signed. **So this patch should not
go out until a person has done that work.** (That rule is written for the Qiskit repository; we read it as applying here.)

The project also asks for a comment on the issue before starting, its pull request template ("If you do not respect this
template, your pull request will be closed"), a link to the issue, and tests. `ruff` 0.8.2 and `pylint` with the
project's settings report nothing on the two changed files.
