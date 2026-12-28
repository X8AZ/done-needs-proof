# opensimplex 0.4.5.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README outputs of noise2array, noise3array and noise4array do not come out of any release from 0.4 on; the array functions do agree with the scalar ones.

## Where it comes from

the page never matched: releases 0.4 to 0.4.5.1 all give today's numbers (0.4 returned only the matching pairs), and no seed from 0 to 19999 gives the page's

## Proposed change

````text
README.md (and the same docstrings in api.py), default seed:
noise2array:
    array([[-0.03227674,  0.08184565],
           [-0.00041986,  0.12132079]])
noise3array:
    array([[[0.29447802, 0.1412156 ],
            [0.28844538, 0.13900684]],
           [[0.30006739, 0.13561297],
            [0.29788388, 0.13895093]]])
noise4array:
    array([[[[-0.11677605, -0.22234483],
             [-0.12663011, -0.22851965]],
            [[-0.16260075, -0.3014239 ],
             [-0.17268049, -0.30998049]]],
           [[[-0.00394502, -0.07450889],
             [-0.01580241, -0.08370182]],
            [[-0.0758466 , -0.16889288],
             [-0.08834796, -0.18005926]]]])
````

## How it was checked

The examples were run with opensimplex 0.4.5.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for opensimplex in `rerun/full/checked.jsonl`.
