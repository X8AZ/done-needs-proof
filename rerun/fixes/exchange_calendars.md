# exchange_calendars 4.13.4

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README's slice of calendar names ends in XBKK; the release ends in XBDA.

## Where it comes from

this package: XBDA is absent from 4.11 and present in 4.11.1

## Proposed change

````text
--- README.md
-['CMES', 'IEPA', 'XAMS', 'XASX', 'XBKK']
+['CMES', 'IEPA', 'XAMS', 'XASX', 'XBDA']
````

## How it was checked

The examples were run with exchange_calendars 4.13.4 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for exchange_calendars in `rerun/full/checked.jsonl`.
