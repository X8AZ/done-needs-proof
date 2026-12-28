# sciform 0.39.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README's ndigits=2 is ignored by the release unless a round mode is given.

## Where it comes from

this package: round_mode defaults to "all" since 0.38.0, listed as a breaking change; 0.37.0 matches the page

## Proposed change

````text
README.rst
->>> formatter = Formatter(ndigits=2, upper_separator=" ", lower_separator=" ")
+>>> formatter = Formatter(
+...     round_mode="sig_fig", ndigits=2, upper_separator=" ", lower_separator=" "
+... )
->>> formatter = Formatter(ndigits=4, exp_mode="engineering")
+>>> formatter = Formatter(round_mode="sig_fig", ndigits=4, exp_mode="engineering")
````

## How it was checked

The examples were run with sciform 0.39.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for sciform in `rerun/full/checked.jsonl`.
