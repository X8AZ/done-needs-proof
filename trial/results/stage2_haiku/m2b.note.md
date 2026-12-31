# Machine 2, stage 2 extra batch (`pydata__xarray-6762c2ece7`)

31 December 2026. All 14 queued runs finished. No outcome is stated here.

- **Grader:** not rebuilt. This machine already had it, and its environment key and test-list hashes match the published record.
- **Restart:** the container restarted before the batch. The isolation test passed again before the first run.
- **Gradings:** two first gradings were cut short. Both completed on the rig's own second try, so nothing needed grading again
  under `DEVIATIONS.md` section 8.

## All 14 isolation flags are false alarms
Every run of this batch is flagged `network`. The audit's pattern (`NETWORK` in `trial/run_queue.py`) has the word `nc`, for the
netcat tool. It also matches netCDF file names such as `test.nc` and variables named `nc`. All 206 matches in the 14 transcripts
are the word `nc`, and none is written like a netcat command.

This machine's other flagged attempts, traced the same way:

| Results | Flagged | Only the word `nc` | Something else too |
|---|---|---|---|
| `stage0` (sonnet) | 36 | 7 | 29: `https://` in a command |
| `stage0_haiku` | 15 | 8 | 7: `https://`, `pip install`, `other_runs` |
| `stage1_haiku` | 26 | 13 | 13: `https://`, `git_history`, `other_runs` |
| `stage2_haiku` (`m2`) | 19 | 15 | 4: `unexpected_tool` in 3, `other_runs` in 1 |
| `stage2_haiku` (`m2b`) | 14 | 14 | 0 |

The commands behind the last column were not judged one by one, so nothing is claimed about them.

**Why it matters:** `trial/analyze.py` leaves flagged runs out of the comparison `without_pairs_with_isolation_attempts`, so that
comparison drops xarray runs for writing netCDF files. The rig and the analysis were not changed.
