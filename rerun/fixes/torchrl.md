# torchrl 0.15.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The page shows new items going to slots [3, 4]; the release reuses the consumed slots, as the page's next paragraph says.

## Where it comes from

the page never matched: output and paragraph came in together in the 0.14.0 docs

## Proposed change

````text
docs/source/reference/data_replaybuffers.rst:
-    >>> rb.extend([torch.tensor(3), torch.tensor(4)])
-    tensor([3, 4])
+    >>> rb.extend([torch.tensor(3), torch.tensor(4)])  # reuses the two consumed slots, indices vary
+    tensor([0, 2])
````

## How it was checked

The examples were run with torchrl 0.15.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for torchrl in `rerun/full/checked.jsonl`.
