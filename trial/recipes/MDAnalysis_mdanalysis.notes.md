# MDAnalysis/mdanalysis: recipe notes (2026-12-27)

Recipe: `trial/recipes/MDAnalysis_mdanalysis.py`. The numbers re-count from `trial/tasks/MDAnalysis_mdanalysis.*`,
`/srv/dnp-trial/envs/MDAnalysis_mdanalysis/*/env.json`, the build cache's `build.json` files, and the logs in
`/tmp/claude-0/s/518496990074/scratchpad/jobs/job1/mda_notes/`.

## What the codebase needs

- Compiled: 13 Cython extensions, setuptools. They are built once per distinct set of build inputs and copied into
  each working copy. The 56 candidates need 15 builds. A build took 3 to 6 minutes on this busy machine; a cached
  install takes 3 to 7 seconds. A tree whose `.pyx`, `.c`, `.h` or `setup.py` files were edited is built in place.
- Test data (about 100 MB) is in the repository. Nothing is fetched.
- Two distributions (`package/`, `testsuite/`), both put on the path of the tree's own venv.
- Test ids: some tests put a data file's full path in their id, which differs in every working copy. Without the small
  plugin the recipe installs, 3189d484fa had 2 false fail-to-pass ids that no run could ever have passed (3 F2P and 283
  P2P before, 1 and 285 after). Five records were made before the plugin; none of their ids contains a path.
- Requirements are the parent's plus the fix's, because two fixes start to use a new optional library (519ac56825:
  imdclient, 9988556572: pooch) and c4af00babc raises the lowest rdkit. The working agent can see that such a library
  is installed.

## Proof: 11 tried, 10 validated, 1 rejected

| Fix | Date | Source .py files | F2P | P2P | Flaky | Skipped | Seconds | Environment |
|---|---|---|---|---|---|---|---|---|
| 5656fe406e | 2024-12-28 | 3 | 70 | 919 | 0 | 0 | 844.9 | 4581042389ed |
| 66e7e5c061 | 2025-03-29 | 1 | 3 | 14 | 0 | 0 | 264.8 | d36d33ebaf46 |
| af2fe66eb5 | 2025-04-16 | 3 | 9 | 328 | 0 | 0 | 633.8 | d36d33ebaf46 |
| c4af00babc | 2025-07-21 | 4 | 762 | 0 | 0 | 6 | 290.9 | 6bac71fcbf84 |
| 519ac56825 | 2025-09-23 | 3 | 246 | 0 | 0 | 22 | 909.3 | 3c6f006b4e76 |
| 3189d484fa | 2025-11-17 | 1 | 1 | 285 | 0 | 0 | 167.3 | c3bc16df78f2 |
| 3be9117633 | 2026-04-08 | 1 + .pyx | 19 | 0 | 0 | 0 | 483.7 | 49d77f938cbc |
| f765ecd77c | 2026-06-23 | 1 | 2 | 1186 | 0 | 1 | 1017.5 | 0de349001f81 |
| 6cd1f7e582 | 2026-10-19 | 1 + .pyx, .h | 21 | 3797 | 0 | 1 | 199.5 | 6c8b24c20644 |
| 5ed8609195 | 2026-12-12 | 1 | 2 | 54 | 0 | 0 | 270.0 | 6c8b24c20644 |

- Rejected: 9988556572 (`no_fail_to_pass`). It adds `fetch_pdb()`; 10 of its 11 tests skip because they cannot
  reach files.wwpdb.org, and one skips because pooch is installed. The rig's recorded detail ("already pass on the
  parent") is wrong for this case: nothing passes.
- Skips are the project's own: unsupported IMDReader operations, xfails, a test that needs 10 GB of memory, a test
  for the minimum-dependency build.
- c4af00babc, 519ac56825 and 3be9117633 have no pass-to-pass test: a changed test file cannot be imported on the
  parent. The first two are new features more than bugs, and their tests use names a bug report may not give.
- Seconds are wall time for the whole candidate at `--jobs 1`, with a load average of 20 to 33 on 4 CPUs, and include
  any environment or extension build. The three test runs alone took 12 to 673 s, 212 s on average.
- `python -m trial.selftest --task` (stand-in agents, no model) passes 4 of 4 checks on 3189d484fa and on 3be9117633,
  whose fix changes a `.pyx` file; the second one compiled the changed module in the working copy.

## Environments

Python 3.12. Dependencies are resolved as of six fixed days, 0 to 138 days before the fix, never after it. That
gives 10 environments (some fixes in one window declare slightly different requirements); 8 are built.

- 839 to 968 MB each by `env.json`. The 8 together hold 5.2 GB, **over the 4 GB asked for**. All but about 170 MB of
  each is hard-linked to uv's cache, so deleting one frees little until the cache is cleaned too.
- The 170 MB is bytecode. The rig's bytecode sharing (`envs.dedupe_pyc`) saves nothing here: each `.pyc` holds the
  path of its own environment, so no two are equal. Two environments with almost the same pins still differ by
  160 to 172 MB. This probably holds for every codebase; it was only measured here.
- To get smaller: leaving out openmm (87 MB in each window) changes no candidate's test files.
- imdclient 0.2.2 is named by URL in the 2025-07-20 window: it was uploaded a day after the cut and is needed there.

## Not installed

distopia 0.4 or later, HOLE2 and ClustalW exist only on conda. b79c77da31 (distopia 0.4 compatibility) has not been
tried and may be rejected for that reason.

## Full validation

    python -m trial.validate mdanalysis --jobs 1

45 candidates are left, with 2 environments and 4 extension builds still to make. Estimate, not measured: about
200 minutes at `--jobs 1` under the load seen today.
