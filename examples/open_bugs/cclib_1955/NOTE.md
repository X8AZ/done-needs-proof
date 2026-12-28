# cclib #1955: CML and CJSON writers ignore `indices`

An AI (Claude) wrote this patch, its test and this note. No person has reviewed it yet, and nothing has been sent.

## Check it in two minutes

At commit `d3e84f05`, with cclib installed in editable mode and Open Babel present:

```
python reproduce.py                             # exit 1, four WRONG lines
git apply patch.diff
python reproduce.py                             # exit 0, no WRONG lines
python -m pytest test/io/testfilewriter.py      # 7 passed; without the fix, 4 of the 7 fail
```

| Tests, same machine and environment | Before | After |
|---|---|---|
| CI's unit selection (`-m 'not is_method' -k 'not (data and pyscf)'`) | 4849 passed, 3 failed, 144 errors, 1031 skipped | 4854 passed, 3 failed, 144 errors, 1031 skipped |
| CI's method selection (`-m is_method`) | 51 passed, 14 failed, 2 skipped | the same |

Compared by test id, no outcome changed; the 5 extra passes are the new test. The failures and errors were there
before the patch and come from optional packages missing here (h5py for 139 of the 144 errors). `result.json` lists them.

## What was wrong

The writers keep the selected indices but read `atomcoords[-1]`. The Open Babel molecule was also built from the
last geometry, so correcting the coordinates alone would give the chosen geometry with the last geometry's bonds.
The patch uses the selected geometry for both. It changes 3 source files (21 lines added, 9 removed, of which 6 are
a block that moved) and adds one test. With no `indices`, output is unchanged: it was byte-identical over 150
outputs written from logs in `data/`.

A second agent, which did not write the patch, repeated all of this in a fresh clone and tried 29 further inputs. It
found no fault in the patch; its record is under `review` in `result.json`.

## For you to decide

- **Several indices.** CML and CJSON as written here hold one geometry. Given several, the patch writes the last of
  the selected ones, as the default writes the last of all, and gives no warning. Raising an error would be the
  stricter choice.
- **Out-of-range indices.** CML and CJSON used to write the last geometry; they now raise, as XYZ does. Because the
  Open Babel molecule is built for every writer, Molden and WFX now also raise when Open Babel is installed, though
  both otherwise still ignore `indices`. Without Open Babel those two are unchanged.

## What this does not show

- Only geometry, bonds and the other Open Babel fields follow the index. In CJSON, the total energy, orbitals,
  charges and dipole are still those cclib parsed, normally for the last geometry. So `indices=[0]` can pair an early
  geometry with the final energy. The report does not ask about this, and the patch does not address it.
- The issue was read as a summary, not in the reporter's own words.
- Not run: `test/regression*.py` (large download), the PySCF data tests, and any Python but 3.13. The new test needs
  Open Babel, as the existing CJSON test does.

## What the project asks of a patch

`doc/sphinx/development.rst` asks for a pull request from a fork, unit tests run beforehand, a test that reproduces
the bug, and review by a core developer. `ruff format` leaves the changed files as they are. No policy on
AI-written patches was found in the repository.

`claims.json` holds four claims for this project's `done_check.py`. To run them, copy it and `reproduce.py` into the
root of the patched checkout and commit there; all four passed that way.
