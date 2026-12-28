# scrubadub 2.0.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

The page says installing the package is all the TextBlob detector needs, but it stops until some NLTK data is downloaded.

## Where it comes from

the page omits the download step; the extra data name comes from a dependency, nltk (seen with 3.10.4; first version needing it not checked)

## Proposed change

````text
docs/names.rst, before the TextBlob example:
+The detector also needs some NLTK data:
+
+.. code-block:: console
+
+    $ python -m nltk.downloader punkt_tab
````

## How it was checked

The examples were run with scrubadub 2.0.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for scrubadub in `rerun/full/checked.jsonl`.
