"""A stand-in for the outside stamp, for tests only: an OpenTimestamps calendar, a Bitcoin chain of its own with next to no
work in it, and a block explorer. The app talks to it with the real opentimestamps library over HTTP.

Written from the library's source and the Esplora documentation. It has NOT been compared with the real services."""

from __future__ import annotations

import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.history import sha
from app.stamp import library

_, notary, op, serialize, timestamp = library()


class FakeCalendar:
    def __init__(self):
        self.received = []                              # everything ever sent to it: [(method, path, headers, body)]
        self.waiting, self.done, self.headers, self.down = {}, {}, [], False
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def reply(self, code, body=b""):
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                fake.received.append(("POST", self.path, dict(self.headers), body))
                if fake.down or self.path != "/digest" or len(body) != 32:
                    return self.reply(503)
                self.reply(200, fake.promise(body))

            def do_GET(self):
                fake.received.append(("GET", self.path, dict(self.headers), b""))
                self.reply(*((503, b"") if fake.down else fake.get(self.path)))

            def log_message(self, *args):
                pass
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    @staticmethod
    def raw(stamp) -> bytes:
        out = serialize.BytesSerializationContext()
        stamp.serialize(out)
        return out.getbytes()

    def promise(self, digest: bytes) -> bytes:
        stamp = timestamp.Timestamp(digest)
        end = stamp.ops.add(op.OpAppend(secrets.token_bytes(8))).ops.add(op.OpSHA256())
        end.attestations.add(notary.PendingAttestation(self.url))
        self.waiting[end.msg] = None
        return self.raw(stamp)

    def mine(self, at: float | None = None) -> bytes:
        """Put everything that waits into one block made at that time; its header."""
        steps = {m: timestamp.Timestamp(m) for m in self.waiting or [secrets.token_bytes(32)]}
        top = timestamp.make_merkle_tree(list(steps.values()), timestamp.cat_sha256d)
        top.attestations.add(notary.BitcoinBlockHeaderAttestation(len(self.headers)))
        before = sha(sha(self.headers[-1])) if self.headers else bytes(32)
        start = b"\1\0\0\0" + before + top.msg + int(time.time() if at is None else at).to_bytes(4, "little") + bytes.fromhex("ffff7f20")
        header = next(h for n in range(1 << 20) if sha(sha(h := start + n.to_bytes(4, "little")))[-1] < 0x7F)
        self.headers.append(header)
        self.done.update({m: self.raw(s) for m, s in steps.items()})
        self.waiting = {}
        return header

    def get(self, path: str) -> tuple[int, bytes]:
        what, _, name = path.strip("/").partition("/")
        if what == "timestamp":
            found = self.done.get(bytes.fromhex(name))
            return (200, found) if found else (404, b"Pending confirmation in Bitcoin blockchain")
        if what == "block-height" and int(name) < len(self.headers):
            return 200, sha(sha(self.headers[int(name)]))[::-1].hex().encode()
        if what == "block":
            return next(((200, h.hex().encode()) for h in self.headers if sha(sha(h))[::-1].hex() == name.split("/")[0]), (404, b""))
        return 404, b""
