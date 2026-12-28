# contourpy 1.4.0

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release is fine; the page is out of date or has a slip.

## What a reader sees

Three calls on three pages do not give the output shown: lines(0.1) for 0.01, chunk_count as 25 where it is (5, 5), and lines(0.5) with the output of lines(2).

## Where it comes from

this package's pages: 1.0.0 already gives (5, 5), 0.1 and the other points for lines(0.5), so none of the three ever matched a 1.x release; the Shapely row #22 is a dependency, GEOS

## Proposed change

````text
docs/user_guide/calculate/limitations.md
->>> cont_gen.lines(0.1)
+>>> cont_gen.lines(0.01)
 (second call only)
docs/user_guide/calculate/threads.md
->>> cont_gen.chunk_count
-25
+>>> cont_gen.chunk_count
+(5, 5)
docs/user_guide/external/shapely.md (output of cont_gen.lines(0.5))
-([array([[0.58, 1.], [1., 0.44], [1.38, 1.], [1., 1.36], [0.58, 1.], [2.6, 2.], [3., 1.57]])],
-   [array([0, 5, 7], dtype=uint32)])
+([array([[2.44, 0.], [2., 0.8], [1.96, 1.], [1., 1.89], [0., 1.25], [2., 2.], [2.33, 1.], [3., 0.71]])],
+   [array([0, 5, 8], dtype=uint32)])
````

## How it was checked

The examples were run with contourpy 1.4.0 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for contourpy in `rerun/full/checked.jsonl`.
