# scikit-image 0.26.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The user guide's rescale numbers and its statistics of the camera image are from older releases.

## Where it comes from

this package: rescale smooths by default since 0.15, and the camera image was replaced in 0.18 for copyright reasons; both are in the release notes

## Proposed change

````text
doc/source/user_guide/data_types.rst
-    (dtype('float64'), 0.0147, 0.9456, (152, 192))
+    (dtype('float64'), 0.0189, 0.9156, (152, 192))
-    (dtype('float64'), 4.0, 241.0, (152, 192))
+    (dtype('float64'), 5.0, 233.0, (152, 192))
doc/source/user_guide/numpy_images.rst
-    118.31400299072266
+    129.06072616577148
-    153
+    200
doc/source/user_guide/plugins.rst (deprecated in 0.25, to be removed in 0.27): remove the two printed plugin lists, or replace them by the present output, which has no gtk or test entry and adds imread, tifffile, gdal, imageio, fits and simpleitk
````

## How it was checked

The examples were run with scikit-image 0.26.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for scikit-image in `rerun/full/checked.jsonl`.
