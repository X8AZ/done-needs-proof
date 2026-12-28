# bitmath 2.1.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The README says parse_string_unsafe("1gb") equals GB(1); the release returns GiB(1), which is 7.4% larger.

## Where it comes from

this package: default system changed from SI to NIST in 2.0.0 (1.4.0.1 still matches the page)

## Proposed change

````text
README.rst (and docsite/source/index.rst)
->>> a_gig = bitmath.parse_string_unsafe("1gb")
+>>> a_gig = bitmath.parse_string("1gb", strict=False)
 >>> print(type(a_gig))
-<class 'bitmath.GB'>
+<class 'bitmath.GiB'>
->>> a_gig == bitmath.GB(1)
+>>> a_gig == bitmath.GiB(1)
 True
and rename the heading above it, since parse_string_unsafe() is deprecated since 2.0.0 and gives a DeprecationWarning (parse_string_unsafe("1gb", system=bitmath.SI) still equals GB(1))
````

## How it was checked

The examples were run with bitmath 2.1.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for bitmath in `rerun/full/checked.jsonl`.
