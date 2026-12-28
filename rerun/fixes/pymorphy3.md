# pymorphy3 2.0.6

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

Two design notes quote memory sizes of empty objects from an old Python, and one measures {} where it means set().

## Where it comes from

a dependency: the Python interpreter (version not pinned down); the {} for set() slip is the page's own

## Proposed change

````text
--- docs/misc/2trie.rst
-    >>> sys.getsizeof({})
-    280
+    >>> sys.getsizeof(set())
+    216
--- docs/internals/dict.rst
-        56
+        40
(the next sentence in 2trie.rst says one empty set per stem takes about 80 MB; scaled from 280 to 216 bytes that is about 60 MB, an estimate, not a measurement)
````

## How it was checked

The examples were run with pymorphy3 2.0.6 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for pymorphy3 in `rerun/full/checked.jsonl`.
