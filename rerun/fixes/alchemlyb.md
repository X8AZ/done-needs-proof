# alchemlyb 2.5.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The TI page shows an uncertainty of 0.016362 where the release computes 0.021568 (the release is right, checked by hand error propagation), and the convergence page shows A_c = 0.7085 where the release gives 0.6355.

## Where it comes from

this package: d_delta_f_ matches the page in 0.1.0 and has the new values from 0.3.0 ('fixed TI estimator', PR 61); A_c is 0.6355 in 1.0.0 (the release that added it), 2.0.0 and 2.5.0, so that number matched none of the releases tried

## Proposed change

````text
docs/estimators-ti.rst, replace the d_delta_f_ table by
              0.00      0.25      0.50      0.75      1.00
    0.00  0.000000  0.009706  0.016023  0.019462  0.021568
    0.25  0.009706  0.000000  0.008736  0.014083  0.016874
    0.50  0.016023  0.008736  0.000000  0.007458  0.011918
    0.75  0.019462  0.014083  0.007458  0.000000  0.006447
    1.00  0.021568  0.016874  0.011918  0.006447  0.000000
docs/convergence.rst
-    >>> value = A_c(dhdl_list, tol=2)
-    0.7085
+    >>> value = A_c(dhdl_list, tol=2)
+    >>> print(round(value, 4))
+    0.6355
````

## How it was checked

The examples were run with alchemlyb 2.5.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for alchemlyb in `rerun/full/checked.jsonl`.
