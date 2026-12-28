# pandas 3.1.2

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The contributing guide's example of a documented exception, to_datetime(["712-01-01"]), no longer raises in pandas 3.

## Where it comes from

this package: raises in 2.3.3, does not in 3.0.0 (the default time resolution changed)

## Proposed change

````text
doc/source/development/contributing_docstring.rst (re-run on 3.1.2: raises with this message):
-    >>> pd.to_datetime(["712-01-01"])
+    >>> pd.to_datetime(["712-01-01"]).as_unit("ns")
````

## How it was checked

The examples were run with pandas 3.1.2 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for pandas in `rerun/full/checked.jsonl`.
