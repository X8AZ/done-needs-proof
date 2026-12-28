# PyVISA-sim 0.7.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The front page shows one resource; the default simulator lists 20, that one first.

## Where it comes from

this package: 16 resources in 0.6.0, 20 in 0.7.1

## Proposed change

````text
docs/source/index.rst
-    ('ASRL1::INSTR')
+    ('ASRL1::INSTR', 'USB0::0x1111::0x2222::0x1234::0::INSTR', ...)
````

## How it was checked

The examples were run with PyVISA-sim 0.7.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for PyVISA-sim in `rerun/full/checked.jsonl`.
