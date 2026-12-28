# numdifftools 0.11.2

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README says pip installs everything and then uses nd_algopy, which fails unless algopy is installed.

## Where it comes from

this package: algopy was a requirement in 0.9.40, is not listed in 0.9.41 and 0.9.42, and is in the optional "tools" extra since 0.11.0

## Proposed change

````text
README.rst:
-Compute the same with the easy to use interface to AlgoPy::
+Compute the same with the easy to use interface to AlgoPy
+(needs ``pip install "numdifftools[tools]"``)::
````

## How it was checked

The examples were run with numdifftools 0.11.2 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for numdifftools in `rerun/full/checked.jsonl`.
