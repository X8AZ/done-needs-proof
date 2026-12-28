# pytensor 3.4.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The custom rewriter taught in graph_rewriting.rst stops with a TypeError about enforce_tracks; two other pages show older text forms.

## Where it comes from

this package: enforce_tracks is absent in 2.32.0 and passed to every rewriter from 2.33.0

## Proposed change

````text
doc/extending/graph_rewriting.rst (re-run with this change: gives the published result):
-       def transform(self, fgraph, node):
+       def transform(self, fgraph, node, enforce_tracks=True):
doc/extending/graphstructures.rst:
->>> y.owner.op.name
-'Elemwise{mul,no_inplace}'
+>>> str(y.owner.op)
+'Mul'
-InplaceDimShuffle{x,x}.0
+ExpandDims{axes=(0, 1)}.0
-[TensorConstant{2.0}]
+[TensorConstant(TensorType(float64, shape=()), data=array(2.))]
(and the pytensor.dprint(y) output just below)
-Elemwise{mul,no_inplace} [id A] ''
- |x [id B]
- |InplaceDimShuffle{x,x} [id C] ''
-   |TensorConstant{2.0} [id D]
+Mul [id A]
+ ├─ x [id B]
+ └─ ExpandDims{axes=(0, 1)} [id C]
+    └─ 2.0 [id D]
doc/tutorial/adding.rst (two places):
-TensorType(float64, ())
+TensorType(float64, shape=())
````

## How it was checked

The examples were run with pytensor 3.4.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for pytensor in `rerun/full/checked.jsonl`.
