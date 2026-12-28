# dask 2026.11.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

The array-overlap page's full workflow (periodic overlap, then trim_internal without boundary) returns a 44x44 array for a 40x40 input, with no message.

## Where it comes from

this package: trim_internal without boundary trimmed the outer edges in 2022.2.1 (40x40 comes back) and no longer does in 2022.3.0 (44x44); trim_internal itself is the same in both, the default in coerce_boundary changed from 'reflect' to 'none' (changelog of 2022.03.0: 'Finish making map_overlap default boundary kwarg none', PR 8743)

## Proposed change

````text
docs/source/array-overlap.rst
-   >>> y = da.overlap.trim_internal(x, {0: 2, 1: 1})
+   >>> y = da.overlap.trim_internal(x, {0: 2, 1: 1}, boundary={0: 'periodic', 1: 'periodic'})
...
-   >>> result = da.overlap.trim_internal(g2, {0: 2, 1: 2})
+   >>> result = da.overlap.trim_internal(g2, {0: 2, 1: 2},
+   ...                                   boundary={0: 'periodic', 1: 'periodic'})
(and in the sentence above the first example: takes the same ``depth`` and ``boundary`` arguments given to ``overlap``)
````

## How it was checked

The examples were run with dask 2026.11.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for dask in `rerun/full/checked.jsonl`.
