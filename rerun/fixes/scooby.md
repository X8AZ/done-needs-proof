# scooby 0.12.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README shows 'Could not import' where the release says 'Module not found'.

## Where it comes from

this package: the text changed in 0.5.10 (0.5.9 still has 'Could not import'); the README on the default branch still shows the old text

## Proposed change

````text
README.md (two places):
-    does_not_exist : Could not import
+    does_not_exist : Module not found
-('does_not_exist', 'Could not import')
+('does_not_exist', 'Module not found')
````

## How it was checked

The examples were run with scooby 0.12.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for scooby in `rerun/full/checked.jsonl`.
