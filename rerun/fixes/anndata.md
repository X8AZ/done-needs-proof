# anndata 0.14.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

In both tabs of the file-format page, 'from anndata import write_elem' raises ImportError, and the Zarr tabs then call visititems, which zarr 3 groups do not have.

## Where it comes from

two causes: the import line is the page's own mistake (anndata/__init__.py has no write_elem in 0.11.0, the release whose page introduced the line, nor in 0.12.10, 0.13.5 or 0.14.0); the visititems call broke with a dependency: zarr 3 has no Group.visititems; anndata 0.14.0 requires zarr>=3.1

## Proposed change

````text
docs/fileformat-prose.md, both tabs (lines 555 and 576)
->>> from anndata import write_elem
+>>> from anndata.io import write_elem
Zarr tabs (seven visititems calls); the one that can be run:
->>> null_store.visititems(print)
-nullable_integer <zarr.hierarchy.Group '/nullable_integer'>
-nullable_integer/mask <zarr.core.Array '/nullable_integer/mask' (4,) bool>
-nullable_integer/values <zarr.core.Array '/nullable_integer/values' (4,) int64>
+>>> for k, v in sorted(null_store.members(max_depth=None)): print(k, v)
+nullable_integer <Group memory://.../nullable_integer>
+nullable_integer/mask <Array memory://.../nullable_integer/mask shape=(4,) dtype=bool>
+nullable_integer/values <Array memory://.../nullable_integer/values shape=(4,) dtype=int64>
(zarr.open() without a path gives a store in memory, not a file. Both problems are still on the main branch.)
````

## How it was checked

The examples were run with anndata 0.14.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for anndata in `rerun/full/checked.jsonl`.
