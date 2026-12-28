# ibis-substrait 4.0.1

**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull request (that was not possible here) and check that the page still reads this way on the default branch.

Kind: the release does something other than its page promises.

## What a reader sees

After a fresh install the package cannot be imported: 'substrait' has no attribute '__substrait_version__'.

## Where it comes from

a dependency: substrait 0.25.0 breaks the reading of its extension files, 0.27.0 drops __substrait_version__, and in 0.37.1 substrait.gen is gone too; ibis-substrait 4.0.1 asks for substrait>=0.2.1 with no upper limit; the default branch already asks for substrait>=0.25.0, but no release has that

## Proposed change

````text
pyproject.toml (for a 4.0.x release)
-substrait = ">=0.2.1"
+substrait = ">=0.2.1,<0.25"
README.md
->>> ibis.show_sql(expr)
+>>> print(ibis.to_sql(expr))
and replace the two outputs, which also look different now: the SQL reads SELECT "t1"."b", "t1"."sum" FROM (SELECT "t0"."a", "t0"."b", SUM("t0"."c") AS "sum" FROM "t" AS "t0" GROUP BY 1, 2) AS "t1", and expr prints Aggregate[r0] and Project[r1] instead of Aggregation[r0] and Selection[r1]
````

## How it was checked

The examples were run with ibis-substrait 4.0.1 and the dependencies a fresh install brought in on 28 December 2026; two readers then looked at the page and the output. What each of them ran or only read is in the row for ibis-substrait in `rerun/full/checked.jsonl`.
