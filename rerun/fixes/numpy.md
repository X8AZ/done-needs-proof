# numpy 2.5.5

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The multithreading page shows numbers from before the stream change of 1.19.0 and omits a fill(); one line on the subclassing page passes self twice (already corrected on main).

## Where it comes from

this package: SeedSequence.spawn changed in numpy 1.19.0 (1.17.5 and 1.18.5 print the page's numbers, 1.19.5 and later do not); the __array_wrap__ line is a slip in the page, already corrected on the main branch

## Proposed change

````text
doc/source/reference/random/multithreading.rst:
-    Out[3]: 2.4545724517479104
+    Out[3]: 1.7302070024946896
        ...: mrng = MultithreadedRNG(10000000, seed=12345, threads=1)
+       ...: mrng.fill()
        ...: print(mrng.values[-1])
-    Out[7]: 1.1800150052158556
+    Out[7]: -0.5339751720679311
doc/source/user/basics.subclassing.rst (already fixed on main):
-          return super().__array_wrap__(self, out_arr, context, return_scalar)
+          return super().__array_wrap__(out_arr, context, return_scalar)
````

## How it was checked

The examples were run with numpy 2.5.5 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for numpy in `rerun/full/checked.jsonl`.
