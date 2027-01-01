Machines 6, 7, 8 and 10: machine 9 could not start agents, so its runs were split among you (DEVIATIONS.md section 13).
After your own queue ends, do the same steps for trial/results/final_haiku/mNb.queue.jsonl (about 83 runs, astropy):
rebuild to rebuild.mNb.json (you may start this now, --jobs 1, beside your queue), run to mNb.results.jsonl,
regrades to mNb.regraded.jsonl. Push mN.DONE only when both queues are done, and count both in it.
