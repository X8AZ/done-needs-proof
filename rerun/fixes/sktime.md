# sktime 1.3.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The introduction computes smape with a class that now gives the plain percentage error by default, so the variable's name no longer fits.

## Where it comes from

this package: the default changed from symmetric=True to False in 0.11.0 according to its change log (pull 2069); older releases were not run

## Proposed change

````text
docs/source/user_guide/introduction.rst
-    smape = MeanAbsolutePercentageError()
+    smape = MeanAbsolutePercentageError(symmetric=True)
and give the forest a random_state so that the number can be repeated.
````

## How it was checked

The examples were run with sktime 1.3.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for sktime in `rerun/full/checked.jsonl`.
