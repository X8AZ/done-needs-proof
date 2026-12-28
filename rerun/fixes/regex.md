# regex 2026.12.28

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

The README says timeout=2 stops a slow replacement function; on Linux it does not, because time spent sleeping or waiting is not counted.

## Where it comes from

this package; the page never matched on Linux: clock() is already used in 2020.4.4, 2022.10.31 behaves the same, and so does the newer 2026.12.31. The page's traceback shows a Windows path, where clock() counts elapsed time (Windows not tested here)

## Proposed change

````text
README.rst, section Timeout:
-The matching methods and functions support timeouts. The timeout (in seconds) applies to the entire operation:
+The matching methods and functions support timeouts. The timeout (in seconds) applies to the entire operation. On Windows it is elapsed time; on other systems it is the processor time used by the whole process, all threads together, so time spent sleeping or waiting is not counted and the last example below does not time out:
(or, in src/_regex.c, replace the clock() calls and CLOCKS_PER_SEC with a monotonic wall clock; not tried here. The Windows half rests on the page's traceback and on how clock() is documented there, not on a test.)
````

## How it was checked

The examples were run with regex 2026.12.28 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for regex in `rerun/full/checked.jsonl`.
