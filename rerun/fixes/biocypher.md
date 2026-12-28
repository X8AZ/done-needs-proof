# biocypher 0.19.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The docstring guide tells contributors that 'import biocypher as pd' is already done and then uses pd.to_datetime, which biocypher does not have.

## Where it comes from

the page never matched

## Proposed change

````text
docs/community/biocypher-docstring-guide.md:
-* Import all needed libraries (except for biocypher and NumPy, those are already
-  imported as ``import biocypher as pd`` and ``import numpy as np``) and define
+* Import all needed libraries (except for pandas and NumPy, those are already
+  imported as ``import pandas as pd`` and ``import numpy as np``) and define
-    >>> pd.to_datetime(["712-01-01"])
+    >>> pd.to_datetime(["712-01-01"]).as_unit("ns")
(the same line also in the 'Code in examples is assumed to always start with these two lines' block, and in the sample docstring of 'method')
-    import biocypher as pd
+    import pandas as pd
-        Do not import NumPy and biocypher.
+        Do not import NumPy and pandas.
-        >>> import biocypher as pd
+        >>> import pandas as pd
````

## How it was checked

The examples were run with biocypher 0.19.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for biocypher in `rerun/full/checked.jsonl`.
