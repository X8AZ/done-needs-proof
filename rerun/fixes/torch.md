# torch 2.16.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The page says torch.device(0) raises an error when no accelerator is detected; the standard Linux build returns a cuda device on a machine without a GPU.

## Where it comes from

this package: aten/src/ATen/DeviceAccelerator.cpp at v2.16.0 asks isBuilt() for CUDA; the version where it changed was not looked for

## Proposed change

````text
docs/source/tensor_attributes.md:
-This method will raise a RuntimeError if no accelerator is currently detected.
+This method will raise a RuntimeError if this build of PyTorch has no accelerator support. A CUDA build returns a cuda device even on a machine without a GPU; use torch.accelerator.is_available() to check.
->>> torch.device(0)  # no current accelerator detected
+>>> torch.device(0)  # a CPU-only build
````

## How it was checked

The examples were run with torch 2.16.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for torch in `rerun/full/checked.jsonl`.
