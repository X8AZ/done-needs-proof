"""What 1,000 pull requests cost to check, with every number in sight: change one and run `python -m app cost`.

MEASURED here: OVERHEAD (see results/overhead.json). QUOTED from third-party pages or search results on 2026-12-27, to
be checked before you rely on them: the prices. ASSUMED, not measured: everything else. No real repository has used
this yet.
"""

RUNS_PER_PR = 4             # assumed: opened, two more pushes, one approval; each starts a run
CLAIM_MINUTES = 5.0         # assumed: all claims once, plus once more each with its control applied
OVERHEAD_SECONDS = 5.0      # measured (rounded up): everything else, fetch to posted check, on a very small repository
VM_HOUR = 0.1785            # quoted: AWS c7i.xlarge on demand, us-east-1 (4 vCPU, 8 GB), dollars
AT_ONCE = 2                 # assumed: two runs side by side on that machine, 2 vCPU each
TOKENS_IN, TOKENS_OUT = 20_000, 1_000          # assumed, per review; the most the app sends is 130,000 characters
MODELS = {"small (GPT-5 list price)": (1.25, 10.00), "large (GPT-5.5 list price)": (5.00, 30.00)}   # quoted, per million


def table() -> str:
    runs = 1000 * RUNS_PER_PR
    machine_hours = runs * (CLAIM_MINUTES * 60 + OVERHEAD_SECONDS) / 3600 / AT_ONCE
    lines = [f"runs            1,000 pull requests x {RUNS_PER_PR} runs = {runs:,}",
             f"machine hours   {runs:,} x ({CLAIM_MINUTES:g} min + {OVERHEAD_SECONDS:g} s) / {AT_ONCE} at once = {machine_hours:.0f} h",
             f"machine         {machine_hours:.0f} h x ${VM_HOUR} = ${machine_hours * VM_HOUR:.0f} while busy; "
             f"left on all month (730 h) = ${730 * VM_HOUR:.0f}"]
    for name, (inp, out) in MODELS.items():
        each = (TOKENS_IN * inp + TOKENS_OUT * out) / 1e6
        lines.append(f"AI review       {name}: ({TOKENS_IN:,} x ${inp:g} + {TOKENS_OUT:,} x ${out:g}) / 1M = ${each:.3f} "
                     f"x {runs:,} = ${each * runs:.0f}")
    return "\n".join(lines)
