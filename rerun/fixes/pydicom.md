# pydicom 3.0.2

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

Several pages show sizes of older sample images, and one tutorial warns of a KeyError that is now a warning.

## Where it comes from

this package: printing the non-DICOM file raised KeyError in 2.0.0 and only warns by 2.1.0; the CID names changed between 2.4.4 and 3.0.0; pydicom.examples pointed at US1_UNCR.dcm and MR-SIEMENS-DICOM-WithOverlays.dcm in 3.0.0 and at smaller bundled files from 3.0.1 (with the old files 3.0.2 still gives 921600, 29282 and (484, 484); the two compressed lengths come out as 440514 and 194536, so those published numbers were not reproduced even with the old file)

## Proposed change

````text
doc/guides/encoding/rle_lossless.rst: 921600 -> 230400; 424152 -> 127578; 187460 -> 59252
doc/guides/user/working_with_overlays.rst: 'Array of 29282 elements' -> 'Array of 18150 elements'; (484, 484) -> (300, 484)
doc/tutorials/dataset_basics.rst, replace the traceback and its lead-in 'You'll only run into problems when trying to use the dataset::' with:
You'll only get a warning, and meaningless elements, when trying to use the dataset::

    >>> print(ds)
    UserWarning: VR lookup failed for the raw element with tag (6854,7369) - setting VR to 'UN'
    (6854,7369)                                     UN: Array of 17 elements
doc/tutorials/sr_basics.rst: ['ObserverType', 'ObservationSubjectClass', 'SpecificObservationSubjectClass', 'EchoFindingObservationType']
(also in working_with_overlays.rst: the tag is now printed '(6000,3000)', without a space)
````

## How it was checked

The examples were run with pydicom 3.0.2 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for pydicom in `rerun/full/checked.jsonl`.
