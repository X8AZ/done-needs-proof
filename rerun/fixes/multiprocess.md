# multiprocess 0.70.19

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README's last example uses xrange, which Python 3 does not have; two printed Condition objects differ by one bracket.

## Where it comes from

the page: xrange is Python 2; the bracket is the same in the standard library's multiprocessing

## Proposed change

````text
README.md
-    >>> print (p.map(lambda x: (lambda y:y**2)(x) + x, xrange(10)))
+    >>> print (p.map(lambda x: (lambda y:y**2)(x) + x, range(10)))
-    <Condition(<RLock(None, 0)>), 0>
+    <Condition(<RLock(None, 0)>, 0)>
-    <Condition(<RLock(MainProcess, 1)>), 0>
+    <Condition(<RLock(MainProcess, 1)>, 0)>
````

## How it was checked

The examples were run with multiprocess 0.70.19 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for multiprocess in `rerun/full/checked.jsonl`.
