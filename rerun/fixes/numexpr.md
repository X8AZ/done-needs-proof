# numexpr 2.14.2

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

The guide says sum(1)*(-1) raises a RuntimeError that explains the rule; the release raises an internal AttributeError. Beside the page, sum(2.0) of a bare number returned wrong values.

## Where it comes from

this package: expressions.py tests the literal against numpy.int32/int64 instead of int on Python 3 (same code in every release read from 2.4.6 to 2.14.2; 2.8.4 and 2.10.2 were run and fail the same way), so the page's output can only come from Python 2

## Proposed change

````text
doc/user_guide.rst
-    >>> ne.evaluate('sum(1)*(-1)')
+    >>> a = np.arange(3)
+    >>> ne.evaluate('sum(a)*(-1)')
numexpr/expressions.py, gen_reduce_axis_func (a constant is then returned as it is, which the function already does for a ConstantNode)
-        if isinstance(a, (bool, int_, long_, float, double, complex)):
-            a = ConstantNode(a)
+        if isinstance(a, (bool, int, int_, long_, float, double, complex)):
+            return ConstantNode(a)
(Tried by patching 2.14.2: sum(1) = 1, sum(2.0) = 2.0, prod(2.0) = 2.0, sums over arrays unchanged; the project's test suite was not run. sum(1)*(-1) then gives -1, so the page needs its change too. Adding int without the return makes sum(1) return 2, then 3.)
````

## How it was checked

The examples were run with numexpr 2.14.2 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for numexpr in `rerun/full/checked.jsonl`.
