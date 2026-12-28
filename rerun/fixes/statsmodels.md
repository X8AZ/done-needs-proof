# statsmodels 0.15.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The page prints dir() of three modules from an old release; five listed names are gone.

## Where it comes from

this package: page not updated; versions of the removals not looked up

## Proposed change

````text
docs/source/api-structure.rst: replace the three printed lists by the present output, or cut each to a few names followed by '...'; at the least drop 'categorical', 'version', 'AR', 'ARMA', 'periodogram' and 'grangercausalitytests'
````

## How it was checked

The examples were run with statsmodels 0.15.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for statsmodels in `rerun/full/checked.jsonl`.
