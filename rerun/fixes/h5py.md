# h5py 3.16.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The quick start creates mytestfile.hdf5 and then reopens mydataset.hdf5, so the lines that follow do not give the output shown.

## Where it comes from

the page as it stands cannot match, whatever the release (the default branch has the same line)

## Proposed change

````text
docs/quick.rst:
->>> f = h5py.File('mydataset.hdf5', 'a')
+>>> f = h5py.File('mytestfile.hdf5', 'a')
````

## How it was checked

The examples were run with h5py 3.16.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for h5py in `rerun/full/checked.jsonl`.
