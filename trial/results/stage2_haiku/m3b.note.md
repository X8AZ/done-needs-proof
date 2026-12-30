# Machine 3, second stage 2 queue: one bug not run

- `pydata__xarray-6762c2ece7` is left out here in all 7 arms (14 of the 49 rows). While its grader was being rebuilt, a reference
  run with the fix crashed inside a compiled library (`fix_run_incomplete`), so this machine could not confirm the published tests.
  It was tried once. No agent has run on it here.
- The other 4 bugs were rebuilt with the same tests as the published records (`rebuild.m3b.json`). Their 35 rows are run from a
  copy of `m3b.queue.jsonl` without the 14 rows above; the queue file itself is unchanged.
