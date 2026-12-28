# scikit-posthocs 0.20.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The tutorial's Nemenyi-Friedman p-values are older approximations (0.823993, now 0.844289), and two melted calls now need block_id_col. No conclusion at 0.05 changes.

## Where it comes from

this package: 0.9.0 prints the published p-values (diagonal already 1), 0.10.0 the new ones, with the same statsmodels and scipy; it moved from statsmodels' psturng approximation to scipy's studentized_range; the melted call without block_id_col works in 0.10.0 and raises ValueError in 0.11.0

## Proposed change

````text
docs/source/tutorial.rst, both tables (array input and melted input):
          0         1         2         3
0  1.000000  0.220784  0.844289  0.031364
1  0.220784  1.000000  0.692333  0.844289
2  0.844289  0.692333  1.000000  0.220784
3  0.031364  0.844289  0.220784  1.000000
(the data array above them also needs '...' before its continuation lines)
and the two melted calls, which otherwise raise ValueError:
-  >>> sp.posthoc_nemenyi_friedman(data, y_col='y', block_col='blocks', group_col='groups', melted=True)
+  >>> sp.posthoc_nemenyi_friedman(data, y_col='y', block_col='blocks', block_id_col='blocks', group_col='groups', melted=True)
@@ posthoc_conover_friedman(data, melted=True, ...)
   >>>     block_col='cv_fold',
+  >>>     block_id_col='cv_fold',
````

## How it was checked

The examples were run with scikit-posthocs 0.20.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for scikit-posthocs in `rerun/full/checked.jsonl`.
