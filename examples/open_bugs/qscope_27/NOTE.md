# qscope #27: `StochasticNoiseSampler` on more than one qubit

**Check it in two minutes** (needs `uv` and `git`; downloads qscope's source at commit `50931d6d2d77` and its
dependencies):

    uv run --quiet --no-project --python 3.12 --with 'qscope @ https://github.com/Raunakg2005/qscope/archive/50931d6d2d7778682ee82f063b66a1af31ef449d.zip' --with numpy==2.5.5 --with scipy==1.18.1 python check_patch.py

It runs `reproduce.py` on that commit, then on a copy with `patch.diff` applied:

| Case | Before | After | Expected |
|---|---|---|---|
| the report's example: two-qubit operator, 3 qubits | **`ValueError`** | state unchanged | state unchanged |
| random two-qubit operator on each ordered pair of 3 qubits | **`ValueError`** | 6 of 6 right | 6 of 6 |
| X noise on qubit 0, 1 or 2 of 3 lands on that qubit | **1 of 3** | 3 of 3 | 3 of 3 |
| 30% bit flips on two qubits: none, first, second, both | **0.85, 0, 0, 0.15** | 0.49, 0.20, 0.21, 0.09 | 0.49, 0.21, 0.21, 0.09 |
| sampled depolarizing noise on two qubits against the project's exact `apply()`, largest difference | **0.16** | under 0.005 | below 0.02 (sampling error) |
| fidelity of `h, cnot, toffoli` with 10% depolarizing noise | **0.93** | 0.56 | 0.57 |

The last row matters most: `run_with_stochastic_noise` reported far too little noise, without an error. Its expected value
comes from density matrices built inside `reproduce.py`.

**The project's own tests** (all of `tests/`, Python 3.12, Linux):

| | Passed | Failed | Skipped | Expected failure |
|---|---|---|---|---|
| Before | 2504 | 0 | 54 | 1 |
| After | 2505 | 0 | the same 54 | the same 1 |

No test changed outcome. The extra pass is the new test, which fails without the fix. `python compare.py` recounts this
from `outcomes.json`.

## Cause and fix

`_expand_operator` had three faults:

1. An operator on two or more qubits was used as it was, without being extended to the whole system.
2. A single-qubit operator was put on every target at once (K⊗K). Only "all flip" or "none flip" could happen, and the
   probabilities were then rescaled to hide the missing cases.
3. It treated qubit 0 as the highest bit. `QuantumState` treats it as the lowest, so noise meant for qubit 0 of 3 landed
   on qubit 2. The report, as we read it, does not mention this one; placing an operator correctly needs it settled.

The patch removes `_expand_operator`. It uses `apply_gate_tensor`, the function `QuantumState.apply_gate` already uses,
and samples single-qubit noise once per qubit. Code: 37 lines added, 50 removed, in `qscope/noise/stochastic_sampler.py`.
Test: 32 lines added in `tests/unit/test_noise.py`.

## What to know before merging

- **The exact noise models have the third fault too, and this patch does not touch them.** On 3 qubits,
  `DepolarizingNoise(1.0).apply(state, [0])` on an ordinary state disturbs qubit 2 (`other_inputs.txt`). The two paths used
  to agree on the wrong qubit; now the sampler is right, so they can differ until `noise_models.py` is corrected.
- Results of `run_with_stochastic_noise` change for circuits with multi-qubit gates, or with noise on some qubits only.
  A fixed random seed also gives different samples, because there is now one draw per qubit.
- `qubits=None` with single-qubit noise now means all qubits, as the noise models document. It raised an error before,
  except on one qubit.
- An operator the size of the whole system is still accepted whatever `qubits` says, as before. Any other mismatch, such as
  a two-qubit operator after a single-qubit gate on 3 qubits, still raises `ValueError`, now with a readable message. So a
  two-qubit noise model cannot be used in `run_with_stochastic_noise` for a circuit of 3 or more qubits that also has
  single-qubit gates. What should happen there is the maintainer's choice.
- No 2ⁿ×2ⁿ matrix is built any more. The class is meant for more than 10 qubits, where that matrix was the main cost.

## What this does not show

- One platform and one set of versions. The project's CI also uses Python 3.10 and 3.11; we did not.
- The 54 skipped tests need Cirq, CuPy, TensorFlow, PyTorch and similar packages, or are marked as slow. Skipped is not
  passed.
- Three checks and half of the new test rest on random sampling, with a fixed seed.
- We read the issue only as a page-reading model's summary, not in the reporter's words. The search for an existing pull
  request was made by a separate screening step on 28 December 2026 and found none.
- `CHANGELOG.md` is not updated.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. No person and no second agent has
reviewed it. Nothing has been sent to the project.

`CONTRIBUTING.md` asks for tests, updated documentation, `black`, `flake8` with 100 characters, `mypy`, and a commit
message starting with `fix:`. `black` and `flake8` pass on the changed code; `mypy` was not run. We found no rule on
AI-written patches in it, the README or the code of conduct. Whoever sends this should say that an AI wrote it.
