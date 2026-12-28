# archspec 0.2.9

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The page says the package knows 43 microarchitectures; the release knows 82.

## Where it comes from

this package: 43 in 0.1.0 and 0.1.1, 45 in 0.1.2, 59 in 0.2.0, 67 in 0.2.5, 82 in 0.2.9

## Proposed change

````text
docs/source/microarchitectures.rst:
     >>> len(archspec.cpu.TARGETS)
-    43
+    82
````

## How it was checked

The examples were run with archspec 0.2.9 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for archspec in `rerun/full/checked.jsonl`.
