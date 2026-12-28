# geomet 1.1.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README's WKB bytes for 3D shapes use an old type code and lack a point count (geomet itself rejects them), and the SRID is shown as text where it is now an integer.

## Where it comes from

this package: 0.3.0 and 1.0.0 already write today's bytes and the integer SRID, for GeoPackage too

## Proposed change

````text
README.md: replace the WKB/GeoPackage outputs by the current ones, e.g. wkb.dumps(point) -> b'\x00\x00\x00\x03\xe9@]\x19\x99\x99\x99\x99\x9a@F\x99\x99\x99\x99\x99\x9a@&333333' (all of them are in the 'actual' field of the rows);
-    {'type': 'Point', 'coordinates': [10.0, 20.0], 'meta': {'srid': '4326'}}
+    {'type': 'Point', 'coordinates': [10.0, 20.0], 'meta': {'srid': 4326}}
-    >>> wkb.loads('\x00 \x00...')
+    >>> wkb.loads(b'\x00 \x00...')
-    {'meta': {'srid': '4326'}, 'type': 'Point', 'coordinates': [10.0, 20.0]}
+    {'type': 'Point', 'coordinates': [10.0, 20.0], 'meta': {'srid': 4326}, 'crs': {'type': 'name', 'properties': {'name': 'EPSG4326'}}}
and put the missing b in front of the output of the wkb.dumps example with an SRID
````

## How it was checked

The examples were run with geomet 1.1.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for geomet in `rerun/full/checked.jsonl`.
