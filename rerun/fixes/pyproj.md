# pyproj 3.8.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

The geodesic area of the example polygon with a hole is given as -944373881400.339 m2; the same code now returns a value 10% larger, because the hole is added.

## Where it comes from

this package: 2.6.1.post1 prints the page's area, 3.0.0.post1 and every later release tried (3.1.0, 3.2.1, 3.4.0, 3.5.0, 3.6.1, 3.7.1, 3.8.0) print the new one (change log: 'Fix handling of polygon holes when calculating area in Geod', pull 686)

## Proposed change

````text
docs/examples.rst (checked: prints the published '-944373881400.339 3979008.036' on 3.8.0)
-                holes=[LineString([Point(1, 2), Point(3, 4), Point(5, 2)])],
+                holes=[LineString([Point(1, 2), Point(5, 2), Point(3, 4)])],
and add: Holes must run in the opposite direction to the exterior; use shapely.geometry.polygon.orient if unsure.
docs/advanced_examples.rst: say that the TransformerGroup(4326, 2964) and compound-CRS outputs need the grids us_noaa_alaska.tif and us_nga_egm96_15.tif (see Transformation Grids; checked with both files), and paste the present output of the second TransformerGroup example.
````

## How it was checked

The examples were run with pyproj 3.8.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for pyproj in `rerun/full/checked.jsonl`.
