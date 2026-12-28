# pyts 0.14.2

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The SAXVSM score on the page is 0.76 and the release gives 0.9533; one shape differs by two, and shape is written as a call.

## Where it comes from

SAXVSM: this package, reworked in 0.11.0 as its change log says (0.9.0 and 0.10.0 give 0.76, 0.11.0 gives 0.96, 0.12.0 and later 0.9533); main already has a new example. WEASELMUSE: scikit-learn, between 1.0.2 and 1.1.3 (same pyts 0.12.0 gives 9086 before, 9088 after). shape(): the page never matched

## Proposed change

````text
doc/modules/classification.rst (already changed on main):
-    0.76
+    0.9533...
doc/modules/multivariate.rst:
-    (40, 9086)
+    (40, 9088)
doc/modules/transformation.rst:
-    >>> X_new.shape()
+    >>> X_new.shape
````

## How it was checked

The examples were run with pyts 0.14.2 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for pyts in `rerun/full/checked.jsonl`.
