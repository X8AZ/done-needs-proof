# altair 6.4.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The page lists the registered data transformers as default, json and csv; the release also has vegafusion and returns the list sorted.

## Where it comes from

this package: 'vegafusion' is registered since 5.1.0 (not in 5.0.1); the page on the default branch is unchanged

## Proposed change

````text
doc/user_guide/data_transformers.rst
-    ['default', 'json', 'csv']
+    ['csv', 'default', 'json', 'vegafusion']
````

## How it was checked

The examples were run with altair 6.4.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for altair in `rerun/full/checked.jsonl`.
