"""pytest plugin: write one JSON line per test phase, per collection problem and for the session end.

Loaded with `-p dnp_pytest_report`; the output path comes from the environment variable DNP_REPORT. The rig
reads this file instead of pytest's terminal output, so a run that collected nothing, could not import a test
file or skipped a test is recorded as exactly that and can never be mistaken for a pass.
"""
import json
import os


class _Reporter:
    def __init__(self, path):
        self.fh = open(path, "w", encoding="utf-8")

    def _write(self, row):
        self.fh.write(json.dumps(row) + "\n")
        self.fh.flush()

    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self._write({"kind": "collect", "nodeid": report.nodeid, "outcome": report.outcome,
                         "detail": str(report.longrepr)[-1500:]})

    def pytest_runtest_logreport(self, report):
        row = {"kind": "test", "nodeid": report.nodeid, "when": report.when, "outcome": report.outcome,
               "duration": round(getattr(report, "duration", 0.0), 4)}
        if hasattr(report, "wasxfail"):
            row["wasxfail"] = True
        if report.skipped:
            longrepr = report.longrepr
            row["reason"] = str(longrepr[2] if isinstance(longrepr, tuple) and len(longrepr) == 3 else longrepr)[:300]
        elif report.failed:
            row["detail"] = str(report.longrepr)[-1500:]
        self._write(row)

    def pytest_sessionfinish(self, session, exitstatus):
        self._write({"kind": "session", "exitstatus": int(exitstatus), "collected": session.testscollected})
        self.fh.close()


def pytest_configure(config):
    path = os.environ.get("DNP_REPORT")
    if path and not hasattr(config, "workerinput"):
        config.pluginmanager.register(_Reporter(path), "dnp-reporter")
