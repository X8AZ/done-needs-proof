# pyquaternion 0.9.9

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The page calls elements() in three examples; elements is a property, so they raise TypeError.

## Where it comes from

the page never matched: elements is already a property in 0.9.0, the first release

## Proposed change

````text
docs/index.md:
-	>>> my_elements = my_quaternion.elements() # Numpy array of individual elements
+	>>> my_elements = my_quaternion.elements # Numpy array of individual elements
-	>>> q1 + q2 == Quaternion(q1.elements() + q2.elements())
+	>>> q1 + q2 == Quaternion(q1.elements + q2.elements)
-	>>> q1 - q2 == Quaternion(q1.elements() - q2.elements())
+	>>> q1 - q2 == Quaternion(q1.elements - q2.elements)
````

## How it was checked

The examples were run with pyquaternion 0.9.9 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for pyquaternion in `rerun/full/checked.jsonl`.
