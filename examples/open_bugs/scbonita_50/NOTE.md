# scBONITA #50: genes without regulators do not keep their value in the simulation

**Check it in two minutes** (needs `uv`, `git`, `make`, `gcc` and github.com):

    uv run --no-project --python 3.9 --with numpy==1.26.4 --with scipy==1.13.1 --with pandas==2.3.3 --with networkx==3.2.1 --with scikit-learn==1.6.1 --with deap==1.4.3 --with statsmodels==0.14.6 --with matplotlib==3.9.4 --with seaborn==0.13.2 --with bioservices==1.16.0 --with beautifulsoup4==4.15.0 --with lxml==5.4.0 --with requests==2.32.5 python check_patch.py

It fetches `main` (`979bbf087681`), builds `simulator.so`, simulates four tiny networks, applies `patch.diff`, builds
again and repeats. Add `other_inputs.py` to the end of the command for the last two rows.

| | Before | After |
|---|---|---|
| The report's genes, A = 1 and B = 0: fitness errors | A 0, **B 1** | A 0, B 0 |
| Tiny networks where such a gene changes | 4 of 4 | 0 of 4 |
| Your `hsa00010` example, 100 cells: total error of the 5 genes without regulators | 464 | 0 |
| 200 random networks: end in another state than a plain Python simulation | 143 | 0 |

The reporter's own script also goes from `{'A': 0, 'B': 1}` to `{'A': 0, 'B': 0}`.

**The project's own tests say nothing about this patch.** There is one, `test_pipeline`, and it fails before and after:
`pipeline() got an unexpected keyword argument 'maxSamples'`. It never reaches the simulator. The evidence is the table
above and the new test, which fails without the fix.

## Cause and fix

For a gene without regulators, `simulator.c` reads `oldValue[andNodes[i][0][0]]`. Such a gene has no entry in
`andNodes`; `__updateCpointers` fills the gap with 0. So the gene copies whichever gene is first in the network.

The fix reads `oldValue[i]`, the gene's own value. Your Python version of the same step (`__cluster` in
`singleCell.py`) already does that, and `__writeNode` says "if no inputs, maintain value".

The same line is replaced in six places: `scSyncBool`, `cluster`, `importanceScore` (twice), and the older
`scSyncBool_old` and `scSyncBool_python`, which `ruleMaker.py` and `singleCell.py` do not call. One test is added to
`tests/tests.py`.

## Before merging

- **Results will change.** Fitness errors change wherever a network has a gene without regulators, unless that gene is
  first or agrees with the first. Raw importance scores change too: on the `hsa00010` example the highest goes from 184
  to 169.36. Rules and scores computed earlier may not be reproduced. We did not re-run rule inference or any published
  result.
- `simulator.so` has to be rebuilt with `make`.
- The new test needs `make` first and runs from `src/scBONITA`:
  `PYTHONPATH=. python -m pytest ../../tests/tests.py`.

## A second fault, not fixed here

Genes that do have regulators can still get wrong fitness errors. `__evaluateByNode` passes `andNodeInvert` to C as an
array of Python objects (`dtype=object`), so C reads memory addresses where it expects 0 or 1. With A = 0 activating
B = 0, B gets an error of 1, with and without this patch (last line of `other_inputs.py`). It deserves its own issue. In
the random networks above we passed integers, to test this fix alone.

## What this does not show

- That the whole pipeline (genetic algorithm, local search, pathway analysis) gives better rules. It was not run.
- Anything about Python 3.6 and numpy 1.19, which the project's environment file pins. We used Python 3.9, numpy 1.26 and
  gcc 13 on one Linux machine.
- One step of our method slipped: the project's test file was opened before the fix was written. It does not touch the
  simulation, so it gave no hint.
- We worked from a summary of the issue, not the issue page. The summary says the issue suggests a fix, but not which one.
- No second agent and no person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the scripts and this note. Nothing has been sent to the project.

We found no contributing guide and no rule about AI-written patches in the repository. That is not the same as
agreement: whoever sends this should say that an AI wrote it. The last commit is from July 2023, so an answer may not come.
