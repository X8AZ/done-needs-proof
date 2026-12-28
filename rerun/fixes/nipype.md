# nipype 1.12.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The developer guide reads rlgn.inputs.infile; the input is called in_files, so the line raises AttributeError.

## Where it comes from

this package: the input has another name than the page says; when it was renamed was not found

## Proposed change

````text
doc/devel/interface_specs.rst:
-	    >>> rlgn.inputs.infile
+	    >>> rlgn.inputs.in_files
````

## How it was checked

The examples were run with nipype 1.12.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for nipype in `rerun/full/checked.jsonl`.
