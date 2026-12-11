"""done_check: re-run every claim of "done" and refuse to grade on adjectives.

A claim is a sentence ("the parser handles empty files") plus a command anyone can re-run and the evidence that
command must show. A claim PASSES only when its command exits with the expected code AND prints the expected
evidence. A command that cannot run is UNVERIFIED, never PASS. A partial run is never a pass.

Usage:
    python done_check.py                      # claims.json in the current folder
    python done_check.py --claims path/to/claims.json --fast --json

Exit codes: 0 all PASS; 1 any FAIL or an invalid claims file; 2 any UNVERIFIED or skipped.
Licence: Apache-2.0.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

VALID_KEYS = {"id", "claim", "cmd", "expect", "expect_all", "expect_regex", "expect_empty",
              "expect_exit", "reject_regex", "tier", "timeout", "author", "reviewer"}
EVIDENCE_KEYS = ("expect", "expect_all", "expect_regex", "expect_empty")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def validate(spec: dict) -> list[str]:
    """Structural problems that make the claims file ungradeable."""
    errors, ids = [], set()
    claims = spec.get("claims")
    if not isinstance(claims, list):
        return ["'claims' is missing or not a list"]
    for i, c in enumerate(claims):
        tag = c.get("id") or f"index {i}"
        unknown = set(c) - VALID_KEYS
        if unknown:
            errors.append(f"{tag}: unknown keys {sorted(unknown)}")
        if not c.get("id"):
            errors.append(f"index {i}: missing id")
        elif c["id"] in ids:
            errors.append(f"{tag}: duplicate id")
        ids.add(c.get("id"))
        if not str(c.get("cmd", "")).strip():
            errors.append(f"{tag}: empty cmd")
        if not any(k in c for k in EVIDENCE_KEYS):
            errors.append(f"{tag}: no evidence key (expect / expect_all / expect_regex / expect_empty)")
        if c.get("tier", "fast") not in ("fast", "slow"):
            errors.append(f"{tag}: bad tier {c.get('tier')!r}")
        if c.get("author") and c.get("reviewer") and c["author"] == c["reviewer"]:
            errors.append(f"{tag}: reviewer is the author; review must come from someone else")
    return errors


def grade(claim: dict, returncode: int, out: str) -> tuple[str, str]:
    """Verdict and reason for one finished command. Pure function: easy to test."""
    if returncode in (127, 9009):
        return "UNVERIFIED", "command not found"
    verdict, detail = "PASS", []
    want_exit = int(claim.get("expect_exit", 0))
    if returncode != want_exit:
        verdict = "FAIL"
        detail.append(f"exit {returncode} != {want_exit}")
    if claim.get("expect_empty"):
        if out.strip():
            verdict = "FAIL"
            detail.append("expected no output")
    else:
        missing = []
        if claim.get("expect") and claim["expect"] not in out:
            missing.append(repr(claim["expect"]))
        missing += [repr(t) for t in claim.get("expect_all", []) if t not in out]
        if claim.get("expect_regex") and not re.search(claim["expect_regex"], out, re.M):
            missing.append(f"regex {claim['expect_regex']!r}")
        if missing:
            verdict = "FAIL"
            detail.append("missing evidence " + ", ".join(missing))
    if claim.get("reject_regex") and re.search(claim["reject_regex"], out, re.M):
        verdict = "FAIL"
        detail.append(f"rejected pattern {claim['reject_regex']!r} present")
    return verdict, "; ".join(detail)


def run(claim: dict, cwd: Path) -> dict:
    t0 = time.monotonic()
    timeout = int(claim.get("timeout", 900 if claim.get("tier") == "slow" else 180))
    try:
        p = subprocess.run(claim["cmd"], cwd=str(cwd), shell=True, capture_output=True, text=True,
                           timeout=timeout, errors="replace", creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return {**claim, "verdict": "UNVERIFIED", "detail": f"timeout after {timeout}s"}
    except OSError as exc:
        return {**claim, "verdict": "UNVERIFIED", "detail": f"not runnable: {exc}"}
    out = (p.stdout or "") + (p.stderr or "")
    verdict, detail = grade(claim, p.returncode, out)
    tail = "\n".join([ln for ln in out.splitlines() if ln.strip()][-4:])[:800]
    return {**claim, "verdict": verdict, "detail": detail, "exit": p.returncode, "output_tail": tail,
            "seconds": round(time.monotonic() - t0, 1)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--claims", default="claims.json")
    ap.add_argument("--fast", action="store_true", help="skip tier=slow claims (they count as skipped, not passed)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--jobs", type=int, default=1, help="run claims in parallel (only if they share no files)")
    args = ap.parse_args(argv)

    path = Path(args.claims).resolve()
    spec = json.loads(path.read_text(encoding="utf-8"))
    errors = validate(spec)
    if errors:
        print("CLAIMS FILE INVALID - refusing to grade:")
        for e in errors:
            print("  -", e)
        return 1

    all_claims = spec["claims"]
    skipped = [c["id"] for c in all_claims if args.fast and c.get("tier", "fast") == "slow"]
    todo = [c for c in all_claims if c["id"] not in skipped]
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        results = list(ex.map(lambda c: run(c, path.parent), todo))

    counts = {v: sum(r["verdict"] == v for r in results) for v in ("PASS", "FAIL", "UNVERIFIED")}
    report = {"ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "total": len(all_claims),
              "counts": counts, "skipped_ids": skipped, "results": results}
    (path.parent / "claims_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for r in results:
            print(f"{r['id']:<10}{r['verdict']:<12}{r.get('claim', '')[:60]:<62}{r['detail']}")
        print(f"PASS {counts['PASS']}   FAIL {counts['FAIL']}   UNVERIFIED {counts['UNVERIFIED']}   "
              f"SKIPPED {len(skipped)}   TOTAL {len(all_claims)}")
    if counts["FAIL"]:
        return 1
    if counts["UNVERIFIED"] or skipped:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
