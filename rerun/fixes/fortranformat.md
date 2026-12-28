# fortranformat 2.0.3

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The guide's last example shows [0, 1] while its own text says zeros are returned, and the release returns [0, 1, 0]; a setting from the section above also carries over.

## Where it comes from

the page never matched itself; the code does what the text says

## Proposed change

````text
docs/wiki/guide.md, section RET_UNWRITTEN_VARS_NONE:
+>>> config.reset()
 >>> format = FortranRecordReader('(3I10)')
 >>> config.RET_UNWRITTEN_VARS_NONE = True  # default
 >>> format.read('         0         1')
 [0, 1, None]
 >>> config.RET_UNWRITTEN_VARS_NONE = False
 >>> format.read('         0         1')
-[0, 1]
+[0, 1, 0]
````

## How it was checked

The examples were run with fortranformat 2.0.3 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for fortranformat in `rerun/full/checked.jsonl`.
