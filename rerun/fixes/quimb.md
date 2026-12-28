# quimb 1.16.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The page's random density matrix for seed 42 has other numbers than the release prints; the promise that a seed repeats holds.

## Where it comes from

unknown: the page's matrix matches no release tried; 0.4.5, 1.0.0, 1.1.2 and 1.2.0 (run on Python 3.8 with numpy 1.23.5) all give a third one, with diagonal 0.060588, 0.939412

## Proposed change

````text
docs/matrix/matrix-generate.md, both outputs, as the release prints them:
[[ 0.484407+4.235212e-18j -0.455201+5.327321e-02j]
 [-0.455201-5.327321e-02j  0.515593-2.989110e-19j]]
````

## How it was checked

The examples were run with quimb 1.16.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for quimb in `rerun/full/checked.jsonl`.
