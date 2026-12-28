# tables 3.11.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The tutorial still shows text where the release returns bytes, and one f-string lacks two brackets. The file-node page had the same kind of problem and release 3.12.0 has already corrected it.

## Where it comes from

the page: written for Python 2 and only partly updated. 3.12.0 (28 December 2026) rewrote filenode.rst; the places in tutorials.rst are unchanged there. The table VERSION 2.7 is in 3.7.0 already.

## Proposed change

````text
doc/source/usersguide/filenode.rst: nothing to do, 3.12.0 already uses bytes, drops line_separator and shows b'one.\n'
doc/source/usersguide/tutorials.rst (still so in 3.12.0)
-    ['Particle:      5', 'Particle:      6', 'Particle:      7']
+    [b'Particle:      5', b'Particle:      6', b'Particle:      7']
-    ...     print(f"From {wdays(d1) to {wdays(d2) ({d2 - d1 + 1} days).")
+    ...     print(f"From {wdays(d1)} to {wdays(d2)} ({d2 - d1 + 1} days).")
-    Colors: [('blue', 2), ('black', 4), ('white', 3), ('green', 1), ('red', 0)]
+    Colors: [('red', 0), ('green', 1), ('blue', 2), ('white', 3), ('black', 4)]
and drop FLAVOR from the attribute lists and write 2.7 for the VERSION attribute
````

## How it was checked

The examples were run with tables 3.11.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for tables in `rerun/full/checked.jsonl`.
