"""python -m app serve | selftest | stats | cost | stamp | receipt FOLDER ROW...

stamp: do one round of outside stamping now. receipt: write rows, with their proofs, to files that can be handed to the team
they are about. A ROW is a number, or private:NUMBER. To check a history or a receipt: python -m app.verify --help"""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import threading
from pathlib import Path

from app import cost, history, stamp, web, worker
from app.review import client_from
from app.selftest import selftest
from app.settings import Settings
from app.store import InUse, Store


def serve(settings: Settings) -> int:
    if settings.missing():
        print("not started; set " + ", ".join(settings.missing()), file=sys.stderr)
        return 1
    try:
        stamper = settings.stamper()
    except stamp.StampError as exc:                 # asked for and not possible: say so, rather than run without
        print(f"not started; DONE_CHECK_STAMP is on, but {exc}", file=sys.stderr)
        return 1
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    store, wake, stop = Store(settings.data_dir), threading.Event(), threading.Event()
    try:
        store.recover()
    except InUse as exc:                            # and touch nothing of the runs it has under way
        print(f"not started; {exc}", file=sys.stderr)
        return 1
    runner, client = settings.runner(), client_from(settings)
    threads = [threading.Thread(target=worker.loop, args=(settings, store, runner, client, wake, stop), daemon=True)
               for _ in range(max(1, settings.workers))]
    if stamper:
        threads.append(threading.Thread(target=stamp.loop, daemon=True, args=(
            store, stamper, settings.stamps_folder(), settings.stamp_hours * 3600, stop)))
    server = web.server(settings.listen, settings.webhook_secret, store, wake)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    for t in threads:
        t.start()
    logging.info("listening on %s; %s; second-vendor review %s; pricing %s; outside stamps %s", settings.listen, runner.describe(),
                 f"{client.vendor} {client.model}" if client else "off", settings.pricing,
                 "by " + ", ".join(stamper.calendars) if stamper else "off")
    server.serve_forever()
    stop.set()                      # a run cut short here goes back in the queue at the next start
    return 0


def receipt(store: Store, folder: str, names: list[str]) -> int:
    stamps, out = store.stamps(), Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    for name in names:
        book, _, n = name.rpartition(":")
        book, n = book or "shared", int(n)
        rows = store.rows(book, n, n)
        if not rows:
            print(f"there is no {book} row {n}", file=sys.stderr)
            return 1
        file = out / f"{book}-row-{n}.json"
        file.write_bytes(rows[0])
        seal, proof = next(((s, p) for s, p in stamps if book == "shared" and s.first <= n <= s.seq), (None, b""))
        if seal:
            leaves = [history.leaf(r) for r in store.rows(book, seal.first, seal.seq)]
            Path(f"{file}.ots").write_bytes(stamp.row_proof(rows[0], history.path(leaves, n - seal.first), seal, proof, n))
        print(f"{file}" + (f" and {file}.ots" if seal else "  (no stamp" + (" yet)" if book == "shared" else ")")))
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
    if argv[:1] == ["receipt"] and len(argv) > 2:
        return receipt(Store(settings.data_dir), argv[1], argv[2:])
    if argv == ["stamp"]:
        try:
            stamper = settings.stamper()
        except stamp.StampError as exc:
            print(exc, file=sys.stderr)
            return 1
        if stamper is None:
            print("outside stamping is off; DONE_CHECK_STAMP=opentimestamps turns it on (read DEPLOY.md first)", file=sys.stderr)
            return 1
        problems = stamp.stamp_round(Store(settings.data_dir), stamper, settings.stamps_folder())
        print("\n".join(problems) or f"done; copies of all stamps are in {settings.stamps_folder()}")
        return 1 if problems else 0
    if argv == ["cost"]:
        print(cost.table())
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    os.umask(0o022)
    sys.exit(main(sys.argv[1:]))
