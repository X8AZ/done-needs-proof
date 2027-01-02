Machines 8 and 4 (changed 2 Jan: machine 10 has none now): machine 9 could not start agents, so its runs were split between you (DEVIATIONS.md section 13).
Machine 8 has m8b and m8c, machine 4 has m4c and m4d (after m4b) (about 165 runs each machine, astropy). Machines 6 and 7 have none.
After your own queue ends, do the same steps for each extra queue trial/results/final_haiku/QUEUE.queue.jsonl:
rebuild to rebuild.QUEUE.json (you may start this now, --jobs 1, beside your queue), run to QUEUE.results.jsonl,
regrades to QUEUE.regraded.jsonl. Push mN.DONE only when all your queues are done, and count all of them in it.
