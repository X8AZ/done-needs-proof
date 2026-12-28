# traits 7.3.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The manual's interface example raises KeyError 'first' because it passes name= where first= is meant.

## Where it comes from

the page never matched (the same slip is in the pages of 4.6.0, 5.0.0, 6.0.0, 6.4.0, 7.0.0 and main)

## Proposed change

````text
--- docs/source/traits_user_manual/advanced.rst
-            return name.format(name=self.first_name, last=self.last_name)
+            return name.format(first=self.first_name, last=self.last_name)
@@
-    >>> print 'Renter is: ', apt1.renter.get_name()
-    Renter is: William Adams
+    >>> print('Renter is:', apt1.renter.get_name())
+    Renter is: William Adams
````

## How it was checked

The examples were run with traits 7.3.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for traits in `rerun/full/checked.jsonl`.
