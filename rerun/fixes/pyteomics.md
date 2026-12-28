# pyteomics 5.0.2

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

most_probable_isotopic_composition can return a composition that is not the most probable (for C60, one C13). The project has already corrected this on its master branch; no release has it yet. Numbers on the documentation page are out of date.

## Where it comes from

this package: the count of the main isotope is N * abundance rounded to nearest, because the parenthesis in int(math.ceil(N)) * abundance closes too early. Already corrected on the master branch (CHANGELOG, 5.1a28: "return more correct counts"), but not in any release on PyPI at the time of checking.

## Proposed change

````text
No change to the code is proposed: master already has one, and it waits for a release.

doc/source/mass.rst, still so on master: the abundances should be 1.3225000000000001e-08 and 0.00022997355 (twice), and the output now shown for 'PEPTIDE'*100 is that of the old code; the right one is
H[1] 5102, C[12] 3364, C[13] 36, O[16] 1399, O[18] 2, N[14] 698, N[15] 2, abundance 0.0012897609809812988
````

## How it was checked

The examples were run with pyteomics 5.0.2 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for pyteomics in `rerun/full/checked.jsonl`.
