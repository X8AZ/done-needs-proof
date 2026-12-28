# poliastro 0.17.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The quickstart shows the second Hohmann impulse as +1.42 km/s; the release gives -1.42 km/s, which is right.

## Where it comes from

the page never matched: the source has the minus sign in every release read from 0.2.1 to 0.17.0 (older releases read, not run)

## Proposed change

````text
docs/source/quickstart.md:
-(<Quantity 15729.741535747102 s>, <Quantity [ 0.        , 1.41999995, 0.        ] km / s>)
+(<Quantity 15729.73314712 s>, <Quantity [ 0.        , -1.42000067,  0.        ] km / s>)
````

## How it was checked

The examples were run with poliastro 0.17.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for poliastro in `rerun/full/checked.jsonl`.
