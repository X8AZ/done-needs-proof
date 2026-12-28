# scikit-learn 1.10.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The guide says one gradient boosting example scores 0.8965 and it scores 0.9024; 0.812 appears twice where 0.816 is right.

## Where it comes from

this package: the score changed in 1.9.0 (0.8965 with 1.4.2, 1.7.2 and 1.8.0; 0.9024 with 1.9.0 and 1.10.0, same numpy); the 0.812 is a typing slip in the page, it does not match the arithmetic

## Proposed change

````text
doc/modules/ensemble.rst:
-  0.8965
+  0.9024
-    array([0.107, 0.105, 0.113, 0.0987, 0.0947,
+    array([0.107, 0.105, 0.113, 0.0986, 0.0947,
doc/modules/preprocessing.rst (two places):
-  array([[ 0.408, -0.408,  0.812],
+  array([[ 0.408, -0.408,  0.816],
````

## How it was checked

The examples were run with scikit-learn 1.10.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for scikit-learn in `rerun/full/checked.jsonl`.
