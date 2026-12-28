# scipy 1.18.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

Six small stale spots, for example 109 distributions where there are 110, and an ARPACK example that is said to fail and now converges.

## Where it comes from

this package, or the page: 1.13.1, 1.14.1, 1.16.3, 1.17.0 and 1.18.1 all converge for all 25 matrices, have no pmf in dir(rv) and give 4095, 7359 and 13902 calls; the count of distributions is 108 in 1.13.1, 109 in 1.14.1 and 110 from 1.16.3; older releases were not run

## Proposed change

````text
doc/source/tutorial/stats/sampling_pinv.rst
-    11454       # may vary
+    7359        # may vary
     ...
     ...                                  random_state=urng)
+    >>> dist.callbacks
     13902     # may vary
doc/source/tutorial/stats/probability_distributions.rst
-    number of continuous distributions: 109
+    number of continuous distributions: 110
and in the dir(rv) list drop 'logpmf' and 'pmf' and add 'support'.
doc/source/tutorial/optimize.rst (trust-ncg, Hessian product example)
-             Hessian evaluations: 0
+             Hessian evaluations: 74
doc/source/tutorial/arpack.rst: say that which='SM' may stop with ArpackNoConvergence, in place of showing the error as the result of this matrix.
````

## How it was checked

The examples were run with scipy 1.18.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for scipy in `rerun/full/checked.jsonl`.
