# ansys-tools-common 0.5.4

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

raise AnsysTypeError("An invalid type was provided.") stops with an AttributeError about NoneType, not with the message the page shows.

## Where it comes from

this package; the page never matched: page and constructor are the same in every tag checked from v0.1.0 to v0.5.4 and on main

## Proposed change

````text
doc/source/user_guide/ansys_exceptions.rst:
-   >>> raise AnsysTypeError("An invalid type was provided.")
-   AnsysTypeError: An invalid type was provided.
+   >>> raise AnsysTypeError(expected_type="int", actual_type="str")
+   AnsysTypeError: Expected type int, but got str.
(the code should also stop offering a default that cannot work: in exceptions.py make actual_type required, or handle None)
````

## How it was checked

The examples were run with ansys-tools-common 0.5.4 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for ansys-tools-common in `rerun/full/checked.jsonl`.
