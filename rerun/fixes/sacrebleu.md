# sacrebleu 2.6.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

The README says a missing reference may be None or ''; since 2.2.0 '' counts as a real, empty reference, and TER in the example is 56.00 and not 45.16.

## Where it comes from

this package: 2.0.0 and 2.1.0 give nrefs:var and TER 45.16 with ''; 2.2.0, 2.3.0 and 2.6.0 give nrefs:2 and TER 56.00 (change log 2.2.0: 'Bugfix: allow empty references', issue 161)

## Proposed change

````text
README.md
-Let's now remove the first reference sentence for the first system sentence `The dog bit the man.` by replacing it with either `None` or the empty string `''`.
+Let's now remove the first reference sentence for the first system sentence `The dog bit the man.` by replacing it with `None`. (Since 2.2.0 an empty string counts as a real, empty reference.)
-   ...:          ['', 'It was not unexpected.', 'The man bit him first.'],
+   ...:          [None, 'It was not unexpected.', 'The man bit him first.'],
````

## How it was checked

The examples were run with sacrebleu 2.6.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for sacrebleu in `rerun/full/checked.jsonl`.
