# scikit-image/scikit-image: recipe notes (2026-12-27)

Recipe: `trial/recipes/scikit_image_scikit_image.py`. The numbers re-count from
`trial/tasks/scikit_image_scikit_image.tasks.jsonl`, `.rejected.jsonl` and `.testids.jsonl.gz`, from `env.json` in
`/srv/dnp-trial/envs/scikit_image_scikit_image/*/`, from `build.json` in
`.../jobs/job1/buildcache/scikit_image_scikit_image/*/` and from `.../jobs/job1/logs/validate_skimage_chain4.log`
(`...` is `/tmp/claude-0/s/518496990074/scratchpad`).

## What the codebase needs

- **Compiled modules.** meson-python, Cython, two pythran modules, C and C++; gcc 13 is enough. A build makes about 55
  modules. The recipe builds once per distinct set of build inputs, inside the sandbox, and copies the modules
  into every tree of that bug. Trees whose Cython/C/meson inputs are equal share one build.
- **Neighbouring builds share work.** `cc`, `c++` and `cython` go through small wrappers that reuse a C or object file
  when its input is byte-identical. A second commit with the same Cython version then compiles only what changed.
- **Three layouts** (`skimage/`, `src/skimage/` with `tests/`, `src/_skimage2/`), detected from the tree.
- **Data.** 15 files (0.3 GB) that the repository does not hold come from gitlab.com/scikit-image/data, checked
  against the registry's sha256. All 15 in the registries of the commits tried could be fetched. No test was skipped in any validated bug.
- **pytest**: `-o addopts=` plus the codebase's own `--import-mode`, and `--continue-on-collection-errors`.

## Tried: 9 of 29

Final recipe, `--jobs 1`, load average 24 to 44 on 4 CPUs (other jobs).

| Fix | Date | Source files | F2P | P2P | Flaky | Skipped | Seconds | Note |
|---|---|---|---|---|---|---|---|---|
| 2dc7c192a8 | 2026-12-23 | 1 | 4 | 138 | 0 | 0 | 116.4 | includes building the environment |
| ff19f486a6 | 2026-12-23 | 2 | 2 | 11 | 0 | 0 | 71.3 | build reused |
| ae5a9eba9b | 2026-11-21 | 2 | 11 | 13 | 0 | 0 | 11.8 | build reused |
| 753cf5075d | 2026-11-21 | 5 | 117 | 15 | 0 | 0 | 33.9 | see 1 below |
| 1bde2058c4 | 2026-09-22 | 1 | 5 | 30 | 0 | 0 | 217.0 | includes a build with every file reused (89 s) |
| a6a24f58e1 | 2025-05-28 | 1 | 2 | 187 | 0 | 0 | 77.4 | includes building the environment |
| 7ac3334ceb | 2025-05-02 | 1 | 61 | 126 | 0 | 0 | 29.5 | build reused |
| 45b8345826 | 2026-12-23 | 1 | - | - | - | - | 13.2 | rejected `no_fail_to_pass`: a docs change whose new tests already pass on the parent |
| 57675d3609 | 2026-10-29 | 1 | - | - | - | - | 606.5 | rejected `reference_timeout`: see 2 below |

`python -m trial.selftest --task scikit-image__scikit-image-2dc7c192a8` (stand-in agents, no model): 4 of 4 checks pass.

## Build times (one build at a time, ninja -j2)

| Build | Wall seconds | CPU seconds |
|---|---|---|
| first commit of an environment, 2025-05 | 1303.7 | 669.5 |
| first commit of an environment, 2026-11 | 1785.1 | 603.6 |
| later commit, 101 files reused, 8 built | 201.7 | 67.5 |
| later commit, 99 reused, 10 built | 315.9 | 84.8 |
| later commit, all 109 reused | 89.1 | 24.0 |

## Environments

5 for the 29 candidates, dated 2025-01-12, 2025-05-01, 2025-11-08, 2026-05-07 and 2026-09-21; each serves the fixes up to
the next date, so dependencies are 0 to 125 days older than the fix. All 29 candidates resolve. The final forms of two
are built and proven (2025-05-01 and 2026-09-21: 639 and 923 MB; the first `du` counts holds the SimpleITK copy
they share). The other three were built once with a different SimpleITK pin and then deleted; **no scikit-image build or
test has run in them**.

Disk for everything: about 3.5 GB of environments, 0.3 GB of data and up to about 1 GB of build cache. `objects/` in the
build cache is needed only while new commits are built; delete it after full validation.

## Things the coordinator should know

1. **753cf5075d**: one held-back test file cannot be imported on the parent (it imports a name the fix adds), so all of
   its tests count as fail-to-pass. That is the rig's rule, but 117 overstates what the bug broke.
2. **57675d3609**: the bug is a hang in C code (`unwrap_phase` with NaN). The parent run never ends, so the rig cannot
   validate it. `TEST_TIMEOUT` is 600 s so that it costs 10 minutes, not 30.
3. **f024821753** (not tried): the real fix also changes `.pyx` and `.c` files. Modules are rebuilt for the fix and
   grading trees, but not inside an agent's session, and an agent has no way to see a compiled edit take effect. Consider
   leaving it out if it validates.
4. Several candidates are not bug reports: 7ac3334ceb deprecates names and a6a24f58e1 adds a property. They validate because
   the new tests need the new names.

## Full validation on machine 3 (2026-12-28): 24 of 29 validated, 5 rejected

This section replaces "Tried: 9 of 29" and the statement that three environments were never used: all five are now
built and used. `--jobs 3`, final recipe, build cache already warm from a first full pass: 637 s for all 29, median
11.7 s per bug. The first pass, with an empty cache and the earlier recipe (SimpleITK not pinned, 1800 s limit), took
2,973 s, median 260 s per bug. Both passes gave identical fail-to-pass and pass-to-pass id hashes for all 24 bugs and
the same verdict for all 29. 0 flaky ids.

| Fix | Date | Source files | F2P | P2P | Parent collection errors | Seconds |
|---|---|---|---|---|---|---|
| 2dc7c192a8 | 2026-12-23 | 1 | 4 | 138 | 0 | 35.5 |
| ff19f486a6 | 2026-12-23 | 2 | 2 | 11 | 0 | 43.6 |
| ae5a9eba9b | 2026-11-21 | 2 | 11 | 13 | 0 | 4.0 |
| 753cf5075d | 2026-11-21 | 5 | 117 | 15 | 1 | 11.8 |
| 1bde2058c4 | 2026-09-22 | 1 | 5 | 30 | 0 | 43.5 |
| b6e9c5ce5a | 2026-09-09 | 2 | 4 | 672 | 0 | 36.0 |
| aaecc921be | 2026-09-01 | 5 | 2 | 253 | 0 | 7.8 |
| d24379184d | 2026-08-25 | 1 | 4 | 20 | 0 | 15.1 |
| 745baa05fc | 2026-08-17 | 1 | 8 | 290 | 0 | 9.0 |
| 8ce7e09423 | 2026-05-30 | 1 | 1 | 69 | 0 | 9.5 |
| e370be4457 | 2026-05-15 | 2 | 2 | 136 | 0 | 7.8 |
| f024821753 | 2026-05-14 | 1 | 1 | 16 | 0 | 5.0 |
| 02693c8c73 | 2026-01-30 | 5 | 12 | 27 | 1 | 38.6 |
| dc020276c1 | 2026-01-14 | 2 | 111 | 113 | 1 | 5.5 |
| ba297773e0 | 2025-11-17 | 1 | 2 | 248 | 0 | 9.7 |
| f331442e7e | 2025-11-11 | 1 | 1 | 249 | 0 | 11.7 |
| 61b32225cc | 2025-08-22 | 1 | 1 | 588 | 0 | 61.8 |
| a6a24f58e1 | 2025-05-28 | 1 | 2 | 187 | 0 | 22.2 |
| 7ac3334ceb | 2025-05-02 | 1 | 61 | 126 | 0 | 7.5 |
| 866c8794ba | 2025-04-04 | 2 | 93 | 0 | 1 | 10.2 |
| 17cb184237 | 2025-03-17 | 1 | 24 | 90 | 0 | 7.1 |
| 3b3a339e10 | 2025-02-26 | 2 | 6 | 0 | 1 | 4.8 |
| 4f0201547b | 2025-01-31 | 1 | 1 | 82 | 0 | 30.0 |
| 8f3dc17314 | 2025-01-24 | 1 | 1 | 37 | 0 | 19.2 |

Rejected: `no_fail_to_pass` 4 (45b8345826, a6a9591dd1, c301380f6a, cf6daa9ceb) and `reference_timeout` 1 (57675d3609,
the hang on the parent described above).

List separately: f024821753 validated (1 fail-to-pass, 16 pass-to-pass), but its fix also changes `.pyx`, `.c` and `.h`
files, and an agent's session cannot rebuild them.
