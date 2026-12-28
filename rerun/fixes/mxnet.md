# mxnet 1.9.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

After a fresh install 'import mxnet' fails because numpy no longer has np.bool.

## Where it comes from

a dependency: numpy 1.24 removed np.bool, and mxnet's requirement still allows numpy up to 2.0; with numpy 1.23.5 the import and a small calculation work

## Proposed change

````text
tools/pip/setup.py and python/setup.py, requirement: numpy>1.16.0,<1.24 (or for a user: pip install mxnet==1.9.1 'numpy<1.24', which needs Python 3.11 or older)
````

## How it was checked

The examples were run with mxnet 1.9.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for mxnet in `rerun/full/checked.jsonl`.
