# PuLP 4.4.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The page's Python introduction uses Python 2 prints, and its class listing is not indented, so it cannot be run as printed.

## Where it comes from

this package: page not updated since Python 2; the code is right

## Proposed change

````text
doc/source/main/basic_python_coding.rst
->>> print a # This calls the Pattern.__str__() function
-"PatternA"
+>>> print(a) # This calls the Pattern.__str__() function
+PatternA
In the class listing just above, indent the three methods with their bodies by four more spaces, and the return line of trim by eight.
The other Python 2 prints are on lines 52, 53, 130, 132, 168, 181, 183, 184, 186, 188 and 189 of the page at tag 4.4.0.
````

## How it was checked

The examples were run with PuLP 4.4.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for PuLP in `rerun/full/checked.jsonl`.
