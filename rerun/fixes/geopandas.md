# geopandas 1.2.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The projections page shows to_epsg() returning 2163; it now returns None.

## Where it comes from

a dependency, pyproj and the PROJ database in it: 2.4.1 to 2.5.0 (PROJ 6.2.1 to 6.3.1) return 2163; 2.6.1.post1 (PROJ 7.0.1) to 3.7.2 (PROJ 9.5.1) return None, or 9311 with min_confidence=25; 3.8.0 (PROJ 9.8.1) returns None at every level

## Proposed change

````text
doc/source/docs/user_guide/projections.rst (checked: 32633 with pyproj 2.4.1 to 3.8.0); use the same string and code in the two lines above it
-   >>> crs = pyproj.CRS("+proj=laea +lat_0=45 +lon_0=-100 +x_0=0 +y_0=0 +a=6370997 +b=6370997 +units=m +no_defs")
+   >>> crs = pyproj.CRS("+proj=utm +zone=33 +datum=WGS84 +units=m +no_defs")
    >>> crs.to_epsg()
-   2163
+   32633
````

## How it was checked

The examples were run with geopandas 1.2.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for geopandas in `rerun/full/checked.jsonl`.
