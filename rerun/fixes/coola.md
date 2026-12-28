# coola 2.0.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The page shows 'pathlib.Path'; on Python 3.13 only, the same call gives 'pathlib._local.Path'.

## Where it comes from

a dependency: Python 3.13 only, where Path lives in pathlib._local; 3.14 reports 'pathlib' again

## Proposed change

````text
docs/docs/uguide/utils.md: use a class whose module does not depend on the Python version
->>> from pathlib import Path
+>>> from collections import OrderedDict
->>> get_qualified_class_name(Path)
-'pathlib.Path'
+>>> get_qualified_class_name(OrderedDict)
+'collections.OrderedDict'
````

## How it was checked

The examples were run with coola 2.0.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for coola in `rerun/full/checked.jsonl`.
