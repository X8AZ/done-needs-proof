# obspy #3850: ALSEP PSE and WTN times are one day late, and September 30, 1977 is dropped

**Check it in two minutes** (needs `uv` and `git`; downloads the obspy 1.5.2 wheel, compiles nothing):

    uv run --no-project --python 3.13 --with obspy==1.5.2 python check_patch.py

It writes two times into small tape files that ship with obspy and reads them with `obspy.read`, first on 1.5.2 as
released, then on a copy with `patch.diff` applied:

| | PSE frame with the reporter's 18,219,235,580 ms (1971) | WTN frames at noon of day 273, 1977 |
|---|---|---|
| Expected | July 29, 20:53:55.580 | September 30, 12:00 |
| Before | July 30, 20:53:55.580 | "Cannot open file/files" |
| After | July 29, 20:53:55.580 | September 30, 12:00 |

It then reads all eight bundled ALSEP files, before and after: PSE and WTN start times move by exactly one day, WTH
times do not move, and every trace keeps its samples.

**The project's own tests** (`obspy/io` and `obspy/core`, commit `9079f60ba418`, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 1720 | 1 | 31 |
| After | 1721 | 1 | 31 |

No test changed outcome. The extra pass is the new test, which fails without the fix. The failure in both runs is the
`read` doctest, which needs a download that is blocked here. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

`get_utc` adds the tape's millisecond counter to January 1, as if the counter started at zero. On PSE and WTN tapes it
starts at one day, like a day of year. The date check then sees September 30, 1977 as October 1 and drops it.
`get_utc` now takes the number of the first day, and the PSE and WTN readers pass 1. The patch also corrects two dates
in the module's example output (by arithmetic, not by reading that file again), adds a changelog line and one test.

## What to know before merging

- **The one-day offset rests on the reporter's evidence.** They matched 710 blocks of samples to the PDS timing
  channels, all exactly 86,400 seconds late. We could not repeat that comparison.
- **One independent sign agrees.** The module's own example for `pse.a15.1.2` starts at 18:52:00 on August 1, 1971.
  NASA's Apollo 15 Mission Report (section 4, read only as quoted by a web search) says the seismometer's first data
  arrived at 18:50 GMT on **July 31**. With the patch the example starts two minutes after that, not a day later.
- **Event tapes move too.** They go through the same reader as PSE tapes, so their times also shift by a day. The issue
  does not mention them, obspy ships no sample, and nobody has checked how they count.
- **Every PSE and WTN time changes by a day.** Anyone who already corrects for it in their own code will now be a day early.
- **WTH is unchanged**, as the reporter asked, because nobody has checked its dates independently. If WTH tapes count the
  same way, they are still a day late, and Apollo 17 times from WTH and WTN now follow different rules.
- **Apollo 17 on September 30, 1977 is still dropped.** `check_date` stops at the start of day 273 for that station,
  though its comment says "1977/273". The reporter calls this a separate cutoff; the patch leaves it alone.

## What this does not show

- The reporter's two excerpts were not read: the JAXA server is blocked on the machine used. Their 69 recovered traces
  from `wtn.21.3` are not confirmed here.
- Skipped tests are not passes, and the folders outside `obspy/io` and `obspy/core` were not run.
- One Python version on one platform. The compiled libraries came from the 1.5.2 wheel, whose C sources are the same.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. A second run of the
same model, which did not write it, tried 15 more inputs and re-ran the tests. No person has reviewed it, and nothing
has been sent.

The pull request template has a section "AI used?": "If AI tools were used in creating the PR please indicate here how
they were used". The project also asks for a word in the issue before a pull request, a test, a changelog line, and
**bug fixes against the latest maintenance branch**. This patch was made on `master`; its changelog line does
not apply to `maintenance_1.6.x` and has to be placed by hand. The rest applies there, and the ALSEP tests pass. The reporter asked in the issue whether a pull request from them would be welcome, so
ask there first.
