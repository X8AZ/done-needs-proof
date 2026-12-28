# ligo.skymap 2.5.4

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The hidden test code behind the constellations page imports ligo.skymap.too, so the page's own test cannot pass; the shown output also lacks the header line. The probabilities shown were not checked.

## Where it comes from

the page: the typo is there from v0.5.0, the oldest tag seen with this test, to main; the tool has written a header line since at least v0.1.8, so the output never matched in full

## Proposed change

````text
docs/tool/ligo_skymap_constellations.rst:
-   from ligo.skymap.too.ligo_skymap_constellations import main
+   from ligo.skymap.tool.ligo_skymap_constellations import main
-   main([filename])
+   main([filename, '-o', 'constellations.dat'])
+   print(open('constellations.dat').read(), end='')
 .. testoutput::

+   prob	constellation
    0.49372269756706605	Virgo
(writing to a file and printing it was tried under doctest with a made-up sky map; the numbers themselves remain unchecked)
````

## How it was checked

The examples were run with ligo.skymap 2.5.4 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for ligo.skymap in `rerun/full/checked.jsonl`.
