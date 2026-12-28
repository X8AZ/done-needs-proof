# blosc 1.11.4

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The tutorial's first two statements fail with a current NumPy, so the page cannot be followed; the outputs also predate Python 3.

## Where it comes from

this package: snappy is not compiled by default since the change from 1.5.1 to 1.6.1, according to its release notes; the header byte comes from the bundled C-Blosc, version not found (no older wheels to run); the first two statements fail because of a dependency, NumPy (which release changed it was not looked up)

## Proposed change

````text
doc/tutorial.rst (checked with NumPy 2.5.5)
-  >>> a = np.linspace(0, 100, 1e7)
+  >>> a = np.linspace(0, 100, int(1e7))
(twice on the page)
-  >>> bytes_array = a.tostring()  # get an array of bytes
+  >>> bytes_array = a.tobytes()  # get an array of bytes
-  ['blosclz', 'lz4', 'lz4hc', 'snappy', 'zlib', 'zstd']
+  ['blosclz', 'lz4', 'lz4hc', 'zlib', 'zstd']
and in the three compress() outputs
-  '\x02\x01\x03\x01...
+  b'\x02\x01\x13\x01...
and in the three decompress() outputs
-  'abcdefghijklmnopqrstuvwxyz'
+  b'abcdefghijklmnopqrstuvwxyz'
The sizes and ratios after the first example need to be measured again.
````

## How it was checked

The examples were run with blosc 1.11.4 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for blosc in `rerun/full/checked.jsonl`.
