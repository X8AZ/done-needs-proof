# awkward 2.16.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The AwkwardForth page shows the compiled bytecodes as a nested list; the release returns one flat list with a separate bytecodes_offsets.

## Where it comes from

this package: '(anonymous segment at 2)' is printed by 1.5.0 and no longer by 1.7.0; bytecodes was still nested in 1.10.5 and is a flat list, with a separate bytecodes_offsets, in 2.0.0

## Proposed change

````text
--- docs/reference/awkwardforth.rst
     >>> vm = ForthMachine32("0 if 123 else 321 then")
-    >>> ak.to_list(vm.bytecodes)
-    [[0, 0, 4, 60, 61], [0, 123], [0, 321]]
+    >>> vm.bytecodes
+    [0, 0, 4, 72, 73, 0, 123, 0, 321]
+    >>> vm.bytecodes_offsets
+    [0, 5, 7, 9]
@@
-    (4, 1, '(anonymous segment at 2)')
+    (4, 1, '321')
The same page needs the same update in five more statements:
"if 123 else 321 then": vm.bytecodes -> [4, 72, 73, 0, 123, 0, 321], vm.bytecodes_offsets -> [0, 3, 5, 7]; this replaces both the <ListOffsetArray ...> output and the ak.Array(vm.bytecodes) one
"1 2 pause 3 4": vm.bytecodes -> [0, 1, 0, 2, 2, 0, 3, 0, 4], vm.bytecodes_offsets -> [0, 9]
"( This does nothing. )" and "( outer ( inner ) still a comment )": vm.bytecodes -> [], vm.bytecodes_offsets -> [0, 0]
In the text, "are a ListOffsetArray of 32-bit integers" -> "are a flat list of integers, split into segments by bytecodes_offsets", and "bytecodes.content" -> "bytecodes".
````

## How it was checked

The examples were run with awkward 2.16.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for awkward in `rerun/full/checked.jsonl`.
