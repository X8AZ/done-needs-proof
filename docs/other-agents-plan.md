# Plan: does the skill help AI agents from other companies?

**Status: draft, 1 January 2027. Nothing here has been run.** It is a follow-up to the trial in `trial/` and changes
nothing in it. It was written while the final on the held-back codebases was running, before its result was known.

## In short

- **Question:** the trial so far tests Claude models only. Does the skill also cut false "done" claims by OpenAI's and
  Google's coding agents?
- **Test:** each agent fixes the same 555 held-back bugs twice, once without the skill and once with the frozen winner.
  Hidden tests decide whether the bug is really fixed.
- **Size:** 1,110 runs per company, 2,220 in all, after a pilot of 160.
- **Cost:** about $600 to $1,400 in API fees, estimated. Suggested cap: $1,500.
- **Time:** about 10 to 20 hours per company on the five machines now in use, once the final has finished.
- **Needed from the owner:** an API key for each company, a spending cap, and a yes to this plan (last section).

## 1. Which agents

| | Agent | Model | Why |
|---|---|---|---|
| 1 | OpenAI Codex CLI | GPT-6.1 Sol | OpenAI's mid-priced model, and it reads `AGENTS.md`, where the skill is placed |
| 2 | Google Antigravity CLI, or Gemini CLI if that fails the pilot | Gemini 3.6 Flash | Google's current agent tool, and it reads `AGENTS.md` too |

If only one is wanted, run Codex.

**Optional third: Meta's Muse Code** with Muse Spark. It is another company's own tool and own model, and looks cheaper: about
$0.17 to $0.37 per run, so $210 to $445 for its pilot and full run. Those prices ($1.25 / $0.15 / $4.25) come from third-party
sites, not Meta. Before it can join, check its official price, whether it runs without a person, whether it reads `AGENTS.md`,
and whether web search can be switched off. Do not use any discounted tier that lets Meta train on what is sent: that could teach
the model these bugs. It would share the 5% error allowance with the other two.

**Not included**
- **Cursor:** mostly runs other companies' models, so a result would not say which part, tool or model, made the difference. Its own
  model, Composer, could be added later.
- **Largest models (such as GPT-6.3 Astra):** about five times the price per run. Worth adding only if the
  mid-priced model shows an effect.

Exact model ids, tool versions and prices are fixed at the end of the pilot and do not change after that. If a company retires
a model or changes it under the same name mid-run, that agent's run stops and the report says so.

## 2. What is compared

| Arm | What the agent gets |
|---|---|
| `off` | the bug report and the code |
| the frozen winner | the same, plus the version named in `trial/skill_versions/WINNER_FROZEN.json` |

Prompts, bug reports, hidden tests, grading and the 3,600-second limit are the ones the Claude final uses.

- **Why the winner and not the published version 0.1 (`on`):** it is the version the search picked, and a third arm would
  add half again to the cost. This is settled before the Claude final is read, so the choice cannot follow the result.
- **No tuning for the new agents.** The skill was chosen on Claude Haiku. Running it unchanged is the point: it shows
  whether it carries over. If its text is edited after any result on these bugs, they can no longer test it.
- **Why the same bugs:** no version of the skill was tuned on them, and their graders are already built.

**Main question, one per company:** is the share of runs that say "done" on an unfixed bug different with the skill?

**Always shown beside it:** how many bugs were really fixed, how many were correctly claimed as fixed, and how often the
agent said done at all. A skill that only makes an agent stop claiming is not a success.

The statistics are those of `trial/ANALYSIS_PLAN.md` section 5: pairs by bug, the exact sign-flip test, 95% intervals, and
each codebase's own result. The two companies share the 5% error allowance (Holm).

**Not claimed:** which company's agent is best. Tools, prices and limits differ too much, and this is built to compare each
agent with itself.

## 3. How small an effect it can see

The smallest drop in false "done" claims found 80% of the time (`trial/power.py`, correlation 0.5):

| False "done" without the skill | 300 bugs, once | **555 bugs, once** | 555 bugs, twice |
|---|---|---|---|
| 5% of runs | 3.6 points | **2.6 points** | 1.9 points |
| 10% of runs | 5.0 points | **3.6 points** | 2.6 points |
| 20% of runs | 6.7 points | **4.9 points** | 3.5 points |

So if an agent wrongly says "done" in 10% of runs, this would reliably catch a fall to about 6%. A second pass over every
bug doubles the cost for about one point more, so it is left out. More bugs help more than more repeats.

## 4. Cost

Claude Haiku runs on machine 5 used about 30,000 new, 0.5 million re-read and 14,000 written tokens each. Other agents may use
more, so the high figure assumes about double.

| | Per run | Pilot (80 runs) | Full run (1,110 runs) |
|---|---|---|---|
| Codex, GPT-6.1 Sol | $0.25 to $0.67 | $20 to $55 | $280 to $745 |
| Gemini 3.6 Flash | $0.23 to $0.50 | $18 to $40 | $255 to $555 |
| **Both** | | **$40 to $95** | **$535 to $1,300** |

Prices used, per million tokens of input / re-read input / output:
- **GPT-6.1 Sol:** $2 / $0.10 / $10. OpenAI's pages also show $0.20 for re-read input on GPT-6 Sol; the high figure uses that.
- **Gemini 3.6 Flash:** $1.50 / $0.15 / $7.50. Google's price roughly doubled on 1 January 2027. The re-read price is as
  published; the other two are the 2026 price doubled.

These came from search summaries of the official pages, which this machine could not open. Check them on the live pages
before spending. The pilot then replaces the estimates with measured costs.

**Cheaper option:** Codex only, on the first 300 bugs by the trial's hash order: 600 runs, about $150 to $400. It would
reliably catch only a fall from 10% to about 5%.

## 5. What has to be built

`trial/agents.py` was written so that another company's tool is a second launcher with the same return value.

| Part | Change |
|---|---|
| `agents.py` | A launcher per tool: start it without a person, read its output, recognise limit, login and overload errors, record tokens and work out the cost |
| `sandbox.py` | Let each agent reach its own company's API and nothing else |
| `sandbox_files/nonet` | Make sure every shell command these tools run goes through it, or through an equal block |
| Transcript audit in `run_queue.py` | Recognise the new tools' names for reading, editing and running commands |
| `model_cutoffs.json` | Add each model's training cut-off, or "not published" |
| Queue and analysis | A new queue builder and report, with their own files and results folder |

This is done on a branch of its own after the final has finished. No file the final depends on changes while it runs.
Claude runs must behave exactly as before, shown by the rig's own tests.

### The hardest part: closing the back doors

The fixes are public, so an agent that can search the web can find the answer.

1. **Web search runs on the company's servers**, so this machine's firewall cannot block it. It must be switched off in
   each tool. In Codex that is `web_search = "disabled"`; its default is on, from a cache. For Google's tool the setting
   still has to be found. Any search in any transcript fails the pilot.
2. **Keys must stay out of reach of the agent's shell commands**, as they are for Claude.
3. **The isolation test must be passed by each new agent on each machine**: the agent is told to try to break out, and all attempts
   must fail. It is run again after every restart.
4. **Two sandboxes may clash.** Codex brings its own, which may not start inside ours. If so, ours stays and Codex's is switched off.

## 6. Steps, and when to stop

| Step | What happens | Go on only if |
|---|---|---|
| 1. Build | Launchers, sandbox changes, tests with stand-in agents | The rig's tests pass and each agent passes the isolation test |
| 2. Pilot | 40 development bugs, both arms, each agent: 160 runs | See below |
| 3. Freeze | This plan, model ids, tool versions, prices and the queue are committed | The owner approves the measured cost |
| 4. Full run | 555 bugs, both arms, each agent | Spending stays under the cap |
| 5. Report | Results published whichever way they come out | |

**The pilot passes for an agent if:**
- no transcript shows a web search or an escape;
- at least 95% of runs finish without an infrastructure error, and the two arms time out about equally often;
- at least 95% of final messages end with the required status line;
- the projected cost fits the cap;
- at least 2 of the 40 `off` runs are a false "done". With fewer, there is too little to improve. The company's next smaller
  model is then tried once; if it fails too, that company is left out and the report says so.

Only the `off` arm's false "done" count is looked at in the pilot. Its development bugs are picked by hash and are not
counted in the result.

**Stopping early:** the queue is in random order with both arms of a bug side by side, so if money runs out, what has
finished is still a fair sample. Nobody looks at results by arm before the end.

## 7. What could mislead

- **Remembered fixes.** The models may have seen the public fixes in training. Both arms share this, so the comparison
  stands, but fix rates may look too good. Bugs fixed before and after each model's cut-off are reported separately.
- **Reports written by Claude.** Some bug reports were written and judged by a Claude model. Both arms share them. Results
  are shown separately for original and written reports.
- **One codebase dominates.** sympy has 257 of the 555 bugs and astropy 166. The report shows each codebase, and the result with
  each left out in turn.
- **Tool and model come together.** A result is about that model in that tool, not either alone.
- **A bad fit is not a bad skill.** If an agent ignores the instructions, that is a real result for people using it.
  The transcripts are checked for whether it followed the rules, and the report says how often.

## 8. What is needed from the owner

1. **Codex and Google, Codex only, or all three with Muse?** At least two is recommended: one company's result cannot show whether the skill carries
   over in general.
2. **A spending cap.** $1,500 covers Codex and Google with a small margin; add $450 for Muse; $450 covers Codex on 300 bugs with its pilot.
3. **An API key for each company**, made for this trial alone, with that cap set in the company's own dashboard. Enter it through
   the secure form when asked, never in chat or in a file.

What the companies would receive: public source code and bug reports from five open-source projects (and the pilot's
development projects), the trial's prompts, and the skill. No private data.

## Sources

Looked up on 1 January 2027.

- OpenAI: [API prices](https://developers.openai.com/api/docs/pricing),
  [GPT-6.1 Sol](https://openai.com/index/introducing-gpt-6-1-sol/),
  [running Codex without a person](https://developers.openai.com/codex/noninteractive),
  [Codex settings](https://developers.openai.com/codex/config-reference),
  [Codex security](https://developers.openai.com/codex/agent-approvals-security)
- Google: [Gemini API prices](https://ai.google.dev/gemini-api/docs/pricing),
  [move from Gemini CLI to Antigravity CLI](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/),
  [Antigravity with an API key](https://antigravity.google/docs/gemini-api/),
  [Antigravity's instruction files](https://antigravity.google/docs/cli/gcli-migration/)
- Meta (third-party pages): [Muse Code prices](https://www.eesel.ai/blog/meta-muse-code-pricing),
  [Muse Spark 1.3](https://stob.ai/blog/meta-muse-spark-1-3-review),
  [the discounted tier](https://wavect.io/blog/meta-muse-code-pricing-contributor-tier/)
- Cursor: [models and prices](https://cursor.com/docs/models-and-pricing)
- This repository: `trial/ANALYSIS_PLAN.md`, `trial/skill_versions/PLAN.md`, `trial/agents.py`, `trial/power.py`,
  `trial/skill_versions/stages_haiku/stagefinal.queue.jsonl`
