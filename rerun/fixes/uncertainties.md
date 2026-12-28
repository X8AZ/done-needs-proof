# uncertainties 3.2.3

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

One README line is Python 2 syntax: on Python 3 it prints the wrong thing and raises AttributeError.

## Where it comes from

the page: left over from Python 2

## Proposed change

````text
README.rst:
-    >>> print (2*x+1000).derivatives[x]  # Automatic calculation of derivatives
+    >>> print((2*x+1000).derivatives[x])  # Automatic calculation of derivatives
````

## How it was checked

The examples were run with uncertainties 3.2.3 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for uncertainties in `rerun/full/checked.jsonl`.
