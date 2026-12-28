# tmtools 0.3.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The user-alignment example passes one alignment and shows the scores of another.

## Where it comes from

the page never matched: the alignment argument is new in 0.3.0 and the numbers were copied from the example above; where the old RMSD digits come from is unknown

## Proposed change

````text
README.md
-0.39002811082975875
+0.3904721170730076
@@
->>> alignment = ["A-YLP", "AR-N-"]
+>>> alignment = ["A-YLP", "ARN--"]
````

## How it was checked

The examples were run with tmtools 0.3.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for tmtools in `rerun/full/checked.jsonl`.
