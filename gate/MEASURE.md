# Does the gate help? Two weeks before, two weeks after

**Nothing has been measured yet.** This page says how, so that the answer can be counted again by anyone.

## The question

| | Before (24-27 Nov 2026, `examples/board_review_log.json`) | Target |
|---|---|---|
| Hand-ins the reviewer sent back | 50 of 83 (60%) | under 20% |
| Tickets approved per day | 8.25 (33 in 4 days) | no lower |
| Tickets approved at first hand-in | 20 of 47 | higher; no number was set |

Those four days are the published log. For a fair comparison take a fresh export of the full two weeks before the switch.

## Steps

1. Just before switching the gate on, export the review log of the last 14 days as `before.json`.
2. Switch it on ([INSTALL_ON_BOARD.md](INSTALL_ON_BOARD.md)) and write down the moment. Leave that day out of both windows.
3. For 14 days change nothing else: same agents, same models, same reviewer and instructions, similar tickets.
4. Export those days as `after.json` and run

```
python gate/compare.py before.json after.json --before 2026-12-01:2026-12-15 --after 2026-12-16:2026-12-30
```

The end day is not included and days are in UTC. Without `--before` and `--after`, the export's own window is used.

## The export

Same format as `examples/board_review_log.json`: `{"rows": [{"ticket", "verdict", "at", "handed_in_by"}, ...]}`, one row per review
decision, `verdict` either `approved` or anything else (sent back). Export **all** earlier decisions on a ticket too, not only those in the
window: otherwise a second hand-in looks like a first one. If you count reports of files that do not exist, add `"missing_file_reports": N`.

## The reviewer is never told

The gate must never tell the reviewer whether it ran, or the reviewer may trust gated tickets more and the numbers mean nothing.

- Start the reviewer with the environment variable `DONE_GATE_ROLE=reviewer`: the gate then neither blocks it nor says anything to it.
- Do not put the gate's result, log or a badge on the ticket. The checker's own report file is removed after each run.
- Agents are asked not to mention the gate. In trial runs before that was added, four of eight closing messages did. Search the messages for
  "gate" after the first day, and if they still do, have the board drop those lines from what the reviewer reads.
- The reviewer does see `claims.json`. That is its evidence, and it was asked for before the gate as well.

## Reading the result

- Look at both targets together. Fewer send-backs with fewer approved tickets is not a gain; the script says so.
- The script prints a 95% interval. Near 20%, two weeks may be too short to tell.
- A drop can have other causes: a new model, easier tickets, a milder reviewer. Before and after is not an experiment. If the board can,
  gate half of the tickets, chosen by an even or odd ticket number, and compare the halves over the same days.
- `python ~/.done-gate/app/done_gate.py log` shows how often the gate sent work back before review. It explains the result, it is not
  the result: a gate that blocks a lot is not thereby useful. `gave_up` and `not_done` are tickets that need a person.
