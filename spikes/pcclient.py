"""Minimal PhotoCraft control-channel client (phase 0 spike).

Protocol: docs/control-protocol.md of PhotoCraft 0.23.1. One JSON object per line over
TCP on 127.0.0.1, first request on every connection must authenticate. We use the
challenge handshake (HMAC-SHA256), so the token is never sent.
"""
import hashlib
import hmac
import json
import os
import socket
import time

DEFAULT_PORT = 7878
DEFAULT_TOKEN_FILE = os.path.expanduser(
    "~/.var/app/ai.storyteller.photocraft/config/typer/control.token")


class ControlError(RuntimeError):
    pass


class PhotoCraftClient:
    def __init__(self, port=DEFAULT_PORT, token_file=DEFAULT_TOKEN_FILE, timeout=55.0):
        self.port = port
        self.token_file = token_file
        self.timeout = timeout
        self.sock = None
        self.buf = b""
        self.next_id = 1
        self.last_used = 0.0

    # -- connection -------------------------------------------------------
    def _token(self):
        with open(self.token_file, "r", encoding="ascii") as f:
            return f.read().strip().lower()

    def connect(self):
        self.close()
        s = socket.create_connection(("127.0.0.1", self.port), timeout=self.timeout)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock = s
        self.buf = b""
        token = self._token().encode("ascii")
        client_nonce = os.urandom(32).hex()
        res = self._roundtrip("auth.challenge", {"clientNonce": client_nonce})
        server_nonce = res["serverNonce"].lower()
        msg = "\n".join(["photocraft-control-v1 server", client_nonce, server_nonce]).encode()
        expected = hmac.new(token, msg, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, res["serverProof"].lower()):
            self.close()
            raise ControlError("server could not prove it holds the token")
        msg = "\n".join(["photocraft-control-v1 client", client_nonce, server_nonce]).encode()
        proof = hmac.new(token, msg, hashlib.sha256).hexdigest()
        self._roundtrip("auth", {"proof": proof})

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    # -- requests ---------------------------------------------------------
    def _roundtrip(self, method, params=None):
        rid = self.next_id
        self.next_id += 1
        line = json.dumps({"id": rid, "method": method, "params": params or {}}) + "\n"
        self.sock.sendall(line.encode("utf-8"))
        while True:
            while b"\n" not in self.buf:
                chunk = self.sock.recv(1 << 16)
                if not chunk:
                    self.close()
                    raise ControlError("connection closed by PhotoCraft")
                self.buf += chunk
            raw, self.buf = self.buf.split(b"\n", 1)
            reply = json.loads(raw)
            if reply.get("id") != rid:
                continue
            self.last_used = time.monotonic()
            if not reply.get("ok"):
                raise ControlError(reply.get("error"))
            return reply.get("result")

    def call(self, method, params=None):
        # The app drops idle connections after 30 s.
        if self.sock is None or time.monotonic() - self.last_used > 25:
            self.connect()
        return self._roundtrip(method, params)

    def run(self, command, **params):
        return self.call("engine.execute", {"command": command, "params": params})



def pipeline(client, requests):
    """Send several (method, params) at once and return their results in order.

    PhotoCraft serves queued requests in the same frame, so N pipelined calls cost
    about one round trip instead of N. Stops reporting at the first error but still
    drains every reply.
    """
    if client.sock is None or time.monotonic() - client.last_used > 25:
        client.connect()
    ids = []
    payload = b""
    for method, params in requests:
        rid = client.next_id
        client.next_id += 1
        ids.append(rid)
        payload += (json.dumps({"id": rid, "method": method, "params": params or {}}) + "\n").encode()
    client.sock.sendall(payload)
    replies = {}
    while len(replies) < len(ids):
        while b"\n" not in client.buf:
            chunk = client.sock.recv(1 << 16)
            if not chunk:
                client.close()
                raise ControlError("connection closed by PhotoCraft")
            client.buf += chunk
        raw, client.buf = client.buf.split(b"\n", 1)
        reply = json.loads(raw)
        if reply.get("id") in ids:
            replies[reply["id"]] = reply
    client.last_used = time.monotonic()
    return [replies[i] for i in ids]


def cmd(command, **params):
    return ("engine.execute", {"command": command, "params": params})


if __name__ == "__main__":
    import sys
    c = PhotoCraftClient()
    method = sys.argv[1] if len(sys.argv) > 1 else "session.inspect"
    params = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    if "." in method and method.split(".")[0] in ("engine", "ui", "app", "jobs", "auth"):
        print(json.dumps(c.call(method, params), indent=1, ensure_ascii=False))
    else:
        print(json.dumps(c.run(method, **params), indent=1, ensure_ascii=False))
