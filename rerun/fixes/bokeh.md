# bokeh 3.10.2

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The page calls the Spectral6 palette a list; the release holds the same six colours in a tuple.

## Where it comes from

this package: already a tuple in 2.0.0

## Proposed change

````text
docs/bokeh/source/docs/user_guide/styling/visuals.rst
-    ['#3288bd', '#99d594', '#e6f598', '#fee08b', '#fc8d59', '#d53e4f']
+    ('#3288bd', '#99d594', '#e6f598', '#fee08b', '#fc8d59', '#d53e4f')
(and 'a list that contains' -> 'a tuple that contains')
````

## How it was checked

The examples were run with bokeh 3.10.2 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for bokeh in `rerun/full/checked.jsonl`.
