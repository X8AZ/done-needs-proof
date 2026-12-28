# pyopenjtalk-plus 0.4.1.post11

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README's labels show xx in a slot where the release prints 0 or 1.

## Where it comes from

this package: its bundled OpenJTalk has no such flag in 0.3.4.post5 and has it from 0.3.4.post7; the original pyopenjtalk 0.4.1 source does not have it

## Proposed change

````text
README, output of extract_fullcontext: replace '%0_xx_xx/H' with '%0_0_xx/H', '#0_xx@' with '#0_0@' and '!0_xx-xx' with '!0_0-xx', and add one line saying that this slot is 1 for a phrase ending in an exclamation mark
````

## How it was checked

The examples were run with pyopenjtalk-plus 0.4.1.post11 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for pyopenjtalk-plus in `rerun/full/checked.jsonl`.
