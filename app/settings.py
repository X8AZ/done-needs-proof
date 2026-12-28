"""Everything the operator decides, read once from environment variables. See DEPLOY.md for what each one is."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent


@dataclass
class Settings:
    app_id: str = ""
    private_key_file: str = ""
    webhook_secret: str = ""
    api_url: str = "https://api.github.com"
    git_url: str = "https://github.com"
    data_dir: str = "/var/lib/done-check"          # the queue and the run log
    checker: str = str(HERE.parent / "done_check.py")   # used when the base branch has no checker of its own
    listen: str = "127.0.0.1:8080"
    backend: str = "container"                     # or "local"
    workers: int = 1                               # pull requests checked at the same time
    minutes: float = 30                            # the longest one run may take
    memory_mb: int = 2048
    disk_mb: int = 1024
    processes: int = 256
    container_image: str = "done-check-runner"
    container_runtime: str = "runsc"
    setup_docker_network: str = ""                 # empty: set-up commands get no network
    setup_proxy: str = ""                          # given to set-up commands as HTTPS_PROXY
    review_key: str = ""                           # empty: no second-vendor review, for anyone
    review_vendor: str = ""
    review_model: str = ""
    review_url: str = ""
    stamp: str = "off"                             # "opentimestamps", or no outside stamp; any other value is off
    stamp_calendars: str = ""                      # empty: the library's own list of public calendars
    stamp_hours: float = 6                         # how long new rows may wait for a stamp; 1 to 24
    stamp_dir: str = ""                            # copies of the stamps; empty: "stamps" in the data folder
    pricing: str = "off"                           # any other value than "on" is off
    plans_file: str = ""

    @classmethod
    def from_env(cls, env=os.environ) -> "Settings":
        """DONE_CHECK_APP_ID, DONE_CHECK_WEBHOOK_SECRET, ...: one variable per field above."""
        given = {}
        for name, kind in cls.__annotations__.items():
            value = env.get("DONE_CHECK_" + name.upper())
            if value not in (None, ""):
                given[name] = {"int": int, "float": float}.get(kind, str)(value)
        return cls(**given)

    def missing(self) -> list[str]:
        return ["DONE_CHECK_" + n.upper() for n in ("app_id", "private_key_file", "webhook_secret")
                if not getattr(self, n)]

    def stamps_folder(self) -> str:
        return self.stamp_dir or str(Path(self.data_dir) / "stamps")

    def stamper_on(self) -> bool:
        return self.stamp == "opentimestamps"

    def stamper(self):
        """None unless the operator switched stamping on by its exact name. StampError if it cannot work as set."""
        if not self.stamper_on():
            return None
        from app.stamp import OpenTimestamps, StampError
        if not 1 <= self.stamp_hours <= 24:         # less floods a free service; more, and rows come late by the checker's rule
            raise StampError("DONE_CHECK_STAMP_HOURS must be from 1 to 24")
        return OpenTimestamps([u.strip() for u in self.stamp_calendars.split(",") if u.strip()])

    def runner(self):
        from app import runner
        limits = dict(memory_mb=self.memory_mb, disk_mb=self.disk_mb, processes=self.processes,
                      setup_env={"HTTPS_PROXY": self.setup_proxy} if self.setup_proxy else {})
        if self.backend == "local":
            return runner.LocalRunner(**limits)
        if self.backend == "container":
            return runner.ContainerRunner(self.container_image, self.container_runtime, self.setup_docker_network,
                                          **limits)
        raise ValueError(f"unknown back end {self.backend!r}: use container or local")
