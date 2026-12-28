# art 6.5

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README shows an older error message for an argument that is not text; the release gives a clearer one.

## Where it comes from

this package: 3.3 prints the published message, 3.4 the new one

## Proposed change

````text
--- README.md
-{'Status': False, 'Message': "'int' object has no attribute 'split'"}
+{'Status': False, 'Message': "The 'text' type must be str."}
````

## How it was checked

The examples were run with art 6.5 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for art in `rerun/full/checked.jsonl`.
