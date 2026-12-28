# gala 1.13.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

Getting started builds the 'latest' Milky Way model but shows the numbers of 'v1'; the Hernquist acceleration shown does not follow from the parameters shown.

## Where it comes from

the page: 'latest' was introduced when the Milky Way classes were combined and the numbers were not updated; the Hernquist numbers never matched the parameters shown

## Proposed change

````text
docs/getting_started.rst: <Quantity [-0.16332274] kpc2 / Myr2>; 0.00688901; <Quantity [-156149.21843309] km2 / s2>; 6.73602033; and further down: pericenter 8.01582819 kpc, apocenter 9.46240046 kpc, eccentricity 0.08276424
docs/potential/index.rst
-    <Quantity [-0.06674208, -0.03367003, -0.01792115] kpc2 / Myr2>
+    <Quantity [-0.0074975, -0.0044985, -0.002999] kpc2 / Myr2>
docs/dynamics/index.rst: mark the np.std line '# doctest: +SKIP' or show about 1e-10 and 4e-11
````

## How it was checked

The examples were run with gala 1.13.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for gala in `rerun/full/checked.jsonl`.
