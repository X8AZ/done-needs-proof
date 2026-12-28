# Open bugs in research codebases: what came of the first list

**Nothing has been sent.** No pull request, comment, issue or email has gone to any of these projects, and no person has
reviewed any of these patches. An AI (Claude Opus 5.6) wrote them, and a second agent of the same model checked them.

This covers the 88 bugs in `candidates.jsonl`, worked on 27 and 28 December 2026 by the method in `../lmfit_1072/`.
`python examples/open_bugs/recount_results.py` recounts the bugs and fixes, and the lines and tests of each kept fix, from
the files in this folder. It fails if this page differs.

## Counts

| | Bugs |
|---|---|
| On the first list | 88 |
| Dropped at screening | 43 |
| Worked on | 45 |
| Dropped after work | 14 |
| Fixed | 31 |

What the second agent said about the 31:

| | Fixes |
|---|---|
| Confirmed unchanged | 0 |
| Corrected | 25 |
| Rejected | 6 |
| Not reviewed | 0 |

"Corrected" means the fix was kept after something in its folder was put right. For 21 of the 25 that was the note or
the evidence, not the patch. The patch changed in four:

- pingouin #589 and hdmf #1646 had real faults: each broke an input that worked before.
- uxarray #1963 got a documentation line and one more test case.
- pymatgen #4818 got a corrected code comment.

The 25 kept fixes are in 18 projects.

### Why bugs were dropped

**At screening, without work (43).** 22 have an open pull request, 6 are already fixed, and for 15 someone else has a
fix or has offered one. Each reason, with its link, is the `skip_reason` in `candidates.jsonl`.

**After work (14).** `dropped_after_work.jsonl` has the reasons and commits. It was typed from the fixing agents'
final reports. Only pyscf #3755 has a folder here, so the other 13 cannot be re-run from this repository.

- **Documented or intended, or a design choice for the maintainers (9):** lightkurve #1609, scikit-bio #2712,
  pennylane #10170, pyvista #8237, wradlib #814, lifelines #1693, xclim #2504, diffrax #794, squidpy #1389. In several
  the reporter has a point; lightkurve, scikit-bio and squidpy would suit a question on the issue.
- **Already fixed on the default branch (3):** pymatgen #4770, pennylane #10843 and #10784.
- **Real, but no safe small fix found (2):** pyresample #745 (the fix tried made released Satpy return a wrong angle) and
  pyscf #3755 (the patch makes an existing test fail).

### Why fixes were rejected

| Fix | Reason |
|---|---|
| [mdtraj #2217](mdtraj_2217/) | The reporter's own open pull request, #2218, already fixes it. |
| [seaborn #4064](seaborn_4064/) | Two open pull requests, #3966 and #4101, already propose both changes. |
| [pynwb #2220](pynwb_2220/) | Open pull request #2240 names the issue and covers part of it. |
| [nipype #3816](nipype_3816/) | A commenter had already posted a fuller patch with tests. |
| [pingouin #591](pingouin_591/) | The maintainer closed the issue as not planned and has no capacity for changes this minor. |
| [matchms #1081](matchms_1081/) | Our patch is wrong: the time is in the wrong unit again after a spectrum is saved and loaded. |

Screening had missed the pull requests for mdtraj and seaborn. **So search the project's pull requests by hand before
sending anything.**

## The kept fixes

Lines are those added and removed in Python source, without tests, documentation or changelog. Tests are passed / failed
or error / skipped. No existing test changed outcome in any row; extra tests are the new ones. Most rows are part of the
project's suite, not all of it: each `NOTE.md` says which part. "No rule found" means a search of the contribution files
found nothing about AI. It does not mean the project agrees, and the sender should still say that an AI wrote the patch.

| Project and issue | What was wrong | Lines | Tests before | Tests after | What the project's policy asks |
|---|---|---|---|---|---|
| [anndata #2363](anndata_2363/) | A record array with an all-NaN text field could not be saved. | +13 -2 | 4222 / 4 / 811 | 4224 / 4 / 811 | Name the model; a person ticks that they reviewed and tested every changed line, or it is closed. |
| [cclib #1955](cclib_1955/) | CML and CJSON files got the last geometry, not the one asked for. | +21 -9 | 4900 / 161 / 1033 | 4905 / 161 / 1033 | No rule found. |
| [coffea #1710](coffea_1710/) | Jets with no b-tag correction got another correction's value instead of 1. | +4 -2 | 107 / 0 / 0 | 109 / 0 / 0 | No rule found. |
| [coffea #1711](coffea_1711/) | Weighted cutflow histograms stored far too large variances (10000 for 100). | +23 -0 | 199 / 0 / 32 | 203 / 0 / 32 | No rule found. |
| [coffea #1712](coffea_1712/) | Preprocessing wrote steps that start after the end of the file, then failed. | +2 -2 | 301 / 0 / 0 | 303 / 0 / 0 | No rule found. |
| [darts #3453](darts_3453/) | With a zero scale, one exact step made a wrong forecast score as perfect. | +29 -31 | 3194 / 0 / 27 | 3197 / 0 / 27 | Only issues a maintainer has labelled `ok`; a person drives the work and names the tool. |
| [hdmf #1625](hdmf_1625/) | Reading the first row of a ragged column by negative index failed. | +3 -1 | 1975 / 0 / 82 | 1976 / 0 / 82 | No rule found. |
| [hdmf #1646](hdmf_1646/) | A column `[1, 2.7]` was saved as `[1, 2]` without a warning. | +38 -1 | 1975 / 0 / 82 | 1976 / 0 / 82 | No rule found. |
| [lifelines #1766](lifelines_1766/) | Predicted median survival was wrong when a curve goes back up. | +4 -2 | 610 / 4 / 76 | 611 / 4 / 76 | No rule found. |
| [matchms #1084](matchms_1084/) | `n_max=0` emptied every spectrum in a collection instead of raising an error. | +10 -5 | 4069 / 5 / 2 | 4073 / 5 / 2 | No rule found on AI; agreement on the issue first. |
| [mne-bids #1759](mne_bids_1759/) | Anonymizing a dataset failed on recordings split over several files. | +9 -4 | 568 / 1 / 3 | 568 / 1 / 3 | As for #1762. |
| [mne-bids #1762](mne_bids_1762/) | The sidecar's count of MISC channels left out bio channels. | +4 -1 | 568 / 1 / 3 | 568 / 1 / 3 | Disclose; a person understands the change; no AI-written text in the pull request; no AI co-author line. |
| [obspy #3850](obspy_3850/) | Apollo seismometer times (PSE, WTN) were one day late. | +14 -7 | 1720 / 1 / 31 | 1721 / 1 / 31 | Fill in "AI used?"; a word in the issue first; fix against the maintenance branch. |
| [pingouin #589](pingouin_589/) | Repeated-measures correlation gave a "significant" result where none exists. | +12 -0 | 285 / 0 / 0 | 285 / 0 / 0 | AI welcome, with a human-written summary, an AI review and `/simplify` run; minor changes need agreement first. |
| [pymatgen #4818](pymatgen_4818/) | The energy correction of PdH depended on the order of its elements. | +5 -2 | 1573 / 5 / 124 | 1581 / 5 / 124 | **Forbids contributions from autonomous AI agents.** |
| [pyscf #3756](pyscf_3756/) | Periodic integrals crashed when memory was short. | +2 -0 | 352 / 0 / 3 | 353 / 0 / 3 | Disclose; a person submits and can explain it; AI does not write the discussion. |
| [qutip #3238](qutip_3238/) | Results depended on where the coupling strength was written. | +9 -7 | 2144 / 2 / 64 | 2147 / 2 / 64 | Disclosure section; own words; `Assisted-by:` allowed, `Co-authored-by:` for an AI not. |
| [simpeg #1872](simpeg_1872/) | Unit vectors given as magnetization lost the field strength. | +1 -1 | 620 / 0 / 4 | 623 / 0 / 4 | No rule yet; open pull request #1869 would add one. |
| [simpeg #1875](simpeg_1875/) | The target misfit for magnetic amplitude data was three times too large. | +8 -8 | 1523 / 0 / 4 | 1528 / 0 / 4 | As for #1872. |
| [sktime #12582](sktime_12582/) | A dataset said it had 14 columns; it has 12. | +3 -3 | 626 / 32 / 13 | 641 / 35 / 13 | AI-written text must carry a header naming the model. |
| [squidpy #1400](squidpy_1400/) | Ripley's F and G found structure in random points. | +2 -2 | 620 / 5 / 0 | 624 / 5 / 0 | A person must review it; AI-written parts of the text marked. |
| [uxarray #1963](uxarray_1963/) | Faces near longitude 0 were said to contain a pole. | +3 -201 | 1435 / 8 / 1 | 1436 / 8 / 1 | Name all AI tools; the sender ticks that they tested it and take responsibility; draft first. |
| [uxarray #1967](uxarray_1967/) | A face with an edge over a pole gave a wrong polygon or an error. | +32 -2 | 1490 / 7 / 1 | 1493 / 7 / 1 | As for #1963. |
| [yt #5593](yt_5593/) | Weighted particle profiles gave wrong means after the first field, and a spread of zero. | +24 -2 | 175 / 0 / 19 | 176 / 0 / 19 | A person owns it and explains every line; disclosure section; **commit messages must not mention AI**. |
| [yt #5608](yt_5608/) | A field added after a unit change landed in the wrong bins. | +16 -13 | 175 / 0 / 19 | 176 / 0 / 19 | As for #5593. |

- **mne-bids and pingouin** put the new checks inside an existing test, so their counts do not move.
- **sktime:** the 3 extra failures are cases of the new test whose data must be downloaded, which this machine blocks.
- **lifelines:** the counts include two test files that were run a second time with a display (73 passed, 4 failed).
- **cclib:** the 161 come from optional packages that were not installed.

## Which to send first

This order is a judgement, not a measurement. It favours results that were wrong without a warning, a small change, and
nobody else in line. One fix per project; wait for the answer before offering that project another. For each one a
person has to read the patch, be able to explain it, search for an existing pull request, and write the text themselves.

**Nobody else is known to be in line:**

1. **mne-bids #1762.** Four lines, and the official BIDS validator's warning goes away.
2. **cclib #1955.** The wrong molecule geometry was written; output without `indices` is unchanged.
3. **yt #5593.** The most serious: wrong means and a zero spread, possibly in published plots. Its rules are strict.
4. **uxarray #1967.** Of 1500 random faces with an edge over a pole, 0 were right before and 1500 after.
5. **hdmf #1646.** Data lost on saving. Say clearly that lists mixing numbers and strings now raise an error.
6. **squidpy #1400.** Two lines. Say clearly that for clusters well above `n_observations` it widens the gap for random
   points, because two errors had partly cancelled.

**Someone else comes first.** Write on the issue, offer the test and evidence, and send only if they agree:

7. **qutip #3238.** The reporter offered a fix. It changes a documented default.
8. **coffea #1711.** The reporter offered a fix.
9. **lifelines #1766.** The reporter offered a fix. Look at open pull request #1715, which is listed as changing the
   same lines.
10. **obspy #3850.** The reporter asked whether a pull request would be welcome. The one-day offset rests on their
    evidence, which we could not repeat.

**Later, once the first fix in that project is answered:** yt #5608, uxarray #1963, hdmf #1625, coffea #1710 and #1712.

**Ask on the issue, do not send yet:**

- **simpeg #1875, then #1872.** The reporter offered both fixes. #1872 also waits for the maintainers to choose.
- **anndata #2363.** Fixes only part of the problem, and the maintainers have not settled what should happen.
- **matchms #1084.** The reporter offered a fix, and the project wants agreement first.

## Not worth sending as they stand

- **pymatgen #4818.** The project forbids contributions from autonomous AI agents, and which value is right for a tie is a
  scientific choice.
- **pyscf #3756.** The one-line fix is the reporter's own. Our test and evidence could support their pull request.
- **pingouin #589.** Minor on the project's own scale, and its only maintainer says there is no capacity for such changes.
- **sktime #12582.** Pull request #12587 may already fix it, and the reporter wants it as a first contribution.
- **darts #3453.** Not allowed until a maintainer labels the issue `ok`, and someone else has asked to take it.
- **mne-bids #1759.** Wait for open pull request #1757, which rewrites the same function.
- **The six rejected fixes** above.

## What this does not show

- That a maintainer would accept any of these. That is the only score that counts, and it is still zero of zero.
- That the second check is independent in the full sense: it was the same model. No person has looked.
- That these issues are still open and unclaimed. The pages were read as summaries by a page-reading model on 27 and 28
  December 2026, mostly not in the reporters' own words.
- That the full test suites pass. Skipped tests are not passes, and nearly everything ran on one Linux machine.

## The second list

Other folders here belong to `candidates_2.jsonl`, 82 bugs in mostly smaller projects, handled by a separate run. They
are not in the counts or the order above, and nothing from them has been sent either. The last lines of
`recount_results.py` count their verdicts as they are on the day you run it.
