# Skill: "done" needs proof (verification for AI coding agents in research software)

Version 0.1. Paste this section into your repository's AGENTS.md, CLAUDE.md or SKILL.md. Any coding agent that reads
those files will follow it. Licence: CC BY 4.0.

## Rules for the agent

1. **"Done" is a claim, and every claim needs a check anyone can re-run.** Before you say a task is finished, add an
   entry to `claims.json`: the sentence you are claiming, the exact command that proves it, and the evidence the
   command must print (`expect`, `expect_all` or `expect_regex`). Run `python done_check.py` and paste its output.
   A claim that cannot be run is UNVERIFIED. UNVERIFIED is not done.
2. **Check what the code does, not just that it runs.** Prefer a functional or integration check that runs the real
   analysis on a small known input and compares the result with a value worked out independently (a published
   number, a hand calculation, an earlier trusted version). A unit test that only checks that a function returns
   something is not proof that the science is right.
3. **You cannot be the only check on your own work.** If you wrote the code, a test you also wrote is not enough on
   its own when the change can alter results. Mark such work for a different reviewer (a person, or an AI from a
   different vendor) and record them in the claim's `reviewer` field. The checker refuses a claim whose reviewer is
   its author.
4. **Never weaken a check to make it pass.** If a claim fails, fix the work or report the failure. Do not edit the
   expected evidence, loosen a tolerance, delete a test or skip a case without saying so in plain words.
5. **Report failures as plainly as successes.** "3 of 4 claims pass; DNP-004 fails: missing evidence 'rmse < 0.01'"
   is a good report. "All good" with no pasted output is not a report.
6. **Do not say a file was written, a test passes or a bug is fixed from memory.** Re-run the check and paste it.

## For the people supervising the agent

- `python done_check.py` re-runs every claim; exit code 0 means all pass, 1 means any fail, 2 means anything could
  not be checked.
- The GitHub Action in `.github/workflows/done-check.yml` runs it on every pull request, so a claim that no longer
  reproduces blocks the merge.
- Count how often an agent's "done" fails its re-run or review. That rate is the number to watch.
