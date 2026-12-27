"""python -m app serve | selftest | stats | cost"""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import threading

from app import cost, web, worker
from app.review import client_from
from app.selftest import selftest
from app.settings import Settings
from app.store import Store


def serve(settings: Settings) -> int:
    if settings.missing():
        print("not started; set " + ", ".join(settings.missing()), file=sys.stderr)
        return 1
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    store, wake, stop = Store(settings.data_dir), threading.Event(), threading.Event()
    store.recover()
    runner, client = settings.runner(), client_from(settings)
    threads = [threading.Thread(target=worker.loop, args=(settings, store, runner, client, wake, stop), daemon=True)
               for _ in range(max(1, settings.workers))]
    server = web.server(settings.listen, settings.webhook_secret, store, wake)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    for t in threads:
        t.start()
    logging.info("listening on %s; %s; second-vendor review %s; pricing %s", settings.listen, runner.describe(),
                 f"{client.vendor} {client.model}" if client else "off", settings.pricing)
    server.serve_forever()
    stop.set()                      # a run cut short here goes back in the queue at the next start
    return 0


def main(argv: list[str]) -> int:
    settings = Settings.from_env()
    if argv == ["serve"]:
        return serve(settings)
    if argv == ["selftest"]:
        runner = settings.runner()
        print(runner.describe())
        held = selftest(settings, runner, [p for p in (settings.private_key_file, settings.data_dir) if p])
        for name, ok in held.items():
            print(f"{'held' if ok else 'DID NOT HOLD':<14}{name}")
        return 0 if all(held.values()) else 1
    if argv == ["stats"]:
        print(json.dumps(Store(settings.data_dir).stats(), indent=2))
        return 0
    if argv == ["cost"]:
        print(cost.table())
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    os.umask(0o022)
    sys.exit(main(sys.argv[1:]))
