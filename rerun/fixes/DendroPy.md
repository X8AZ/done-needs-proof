# DendroPy 5.1.3

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The first read() call on the page lacks a comma, so the example is a syntax error as printed.

## Where it comes from

the page never matched (syntax error as printed)

## Proposed change

````text
docs/source/primer/reading_and_writing.rst
-    ...         file=open("pythonidae.nex.run1.t", "r")
+    ...         file=open("pythonidae.nex.run1.t", "r"),
````

## How it was checked

The examples were run with DendroPy 5.1.3 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for DendroPy in `rerun/full/checked.jsonl`.
