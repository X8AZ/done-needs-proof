"""The README's five minutes, run as they stand, and its numbers against the files they come from."""
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[2]
README = (ROOT / "vault/README.md").read_text()


def test_the_five_minutes_work(tmp_path):
    part = README.split("## Try it in five minutes")[1].split("For a real session")[0]
    script = "\n".join(re.findall(r"```\n(.*?)```", part, re.S)).replace("/tmp/try", str(tmp_path))
    env = {k: v for k, v in os.environ.items() if k not in ("DONE_VAULT", "COLUMNS")}        # as in a pipe that nobody has set a width for
    if tools := env.get("DONE_VAULT_TOOLS"):
        env["PATH"] += os.pathsep + tools
    p = subprocess.run(["bash", "-c", script], cwd=ROOT, env=env, capture_output=True, text=True, timeout=110)
    out = p.stdout
    assert p.stderr == "", p.stderr
    assert "blue-Lamp-42" not in out and "RESULT   The same as what was sealed." in out and "CHANGED  piece 2 was changed\n" in out
    first, second = [x.split("CHECKED MEMORY: ")[1][:1] for x in out.split("--- begins")[0].split("\n") if x.startswith("CHECKED MEMORY")]
    assert (first, second) == ("0", "1") and '"The build needs a clean cache." by my-agent, checked by bob' in out


def test_the_numbers_come_from_the_results():
    results = json.loads((ROOT / "vault/results/results.json").read_text())
    for number in results["in the README"]:
        assert number in README, number
    from vault.measure import load_set, score
    for name, want in results["secrets, the detector as it is now"].items():
        s = score(load_set(str(ROOT / f"vault/results/planted_{name}.json.gz")))
        got = [sum(r["found"] for r in s["secrets"]), len(s["secrets"]), sum(r["kept"] for r in s["harmless"]), len(s["harmless"])]
        assert got == want, name
