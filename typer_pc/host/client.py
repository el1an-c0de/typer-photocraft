"""PhotoCraft control-channel client.

Protocol: PhotoCraft 0.23.1, share/doc/photocraft/control-protocol.md. One JSON object per line
over TCP on 127.0.0.1; the first request of each connection authenticates. We use the challenge
handshake (HMAC-SHA256), so the token never leaves this process.

PhotoCraft serves requests once per frame (~42 ms each), but several lines sent together are
served in the same frame: use `batch()` for requests that do not depend on each other.
"""
import hashlib
import hmac
import json
import os
import socket
import threading
import time

DEFAULT_PORT = int(os.environ.get("TYPER_PC_PORT") or 7878)
DEFAULT_TOKEN_FILE = os.path.expanduser(
    "~/.var/app/ai.storyteller.photocraft/config/typer/control.token")
IDLE_RECONNECT = 25.0  # PhotoCraft closes connections idle for 30 s


class ControlError(RuntimeError):
    """PhotoCraft answered with ok: false."""


class NotConnected(RuntimeError):
    """PhotoCraft is not running with the control channel, or the token is wrong.
    no_channel: PhotoCraft is running, but was started without the channel."""

    def __init__(self, message="", no_channel=False):
        super().__init__(message)
        self.no_channel = no_channel


def cmd(command, **params):
    """A request running an engine command, for batch()."""
    return ("engine.execute", {"command": command, "params": params})


class Reply:
    __slots__ = ("ok", "result", "error")

    def __init__(self, raw):
        self.ok = bool(raw.get("ok"))
        self.result = raw.get("result")
        self.error = raw.get("error")

    def value(self):
        if not self.ok:
            raise ControlError(self.error)
        return self.result

    def __repr__(self):
        return "Reply(ok=%r, %s)" % (self.ok, self.result if self.ok else self.error)


class PhotoCraftClient:
    def __init__(self, port=DEFAULT_PORT, token_file=DEFAULT_TOKEN_FILE, timeout=55.0):
        self.port = port
        self.token_file = token_file
        self.timeout = timeout
        self.sock = None
        self.buf = b""
        self.next_id = 1
        self.last_used = 0.0
        self.lock = threading.RLock()

    # -- connection -------------------------------------------------------------
    def is_listening(self):
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=0.5):
                return True
        except OSError:
            return False

    def _token(self):
        try:
            with open(self.token_file, "r", encoding="ascii") as f:
                token = f.read().strip().lower()
        except OSError as e:
            raise NotConnected("token file not readable: %s" % e)
        if len(token) != 64:
            raise NotConnected("token file does not hold a 64-character token")
        return token.encode("ascii")

    def connect(self):
        with self.lock:
            self.close()
            try:
                s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
            except OSError as e:
                raise NotConnected("PhotoCraft is not listening on 127.0.0.1:%d (%s)" % (self.port, e))
            s.settimeout(self.timeout)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock = s
            self.buf = b""
            token = self._token()
            client_nonce = os.urandom(32).hex()
            res = self._exchange([("auth.challenge", {"clientNonce": client_nonce})])[0]
            if not res.ok:
                self.close()
                raise NotConnected("authentication refused: %s" % res.error)
            server_nonce = res.result["serverNonce"].lower()
            expected = hmac.new(token, ("photocraft-control-v1 server\n%s\n%s" % (client_nonce, server_nonce)).encode(),
                                hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, res.result["serverProof"].lower()):
                self.close()
                raise NotConnected("the listener could not prove it holds the token")
            proof = hmac.new(token, ("photocraft-control-v1 client\n%s\n%s" % (client_nonce, server_nonce)).encode(),
                             hashlib.sha256).hexdigest()
            res = self._exchange([("auth", {"proof": proof})])[0]
            if not res.ok:
                self.close()
                raise NotConnected("authentication failed: %s" % res.error)

    def close(self):
        with self.lock:
            if self.sock:
                try:
                    self.sock.close()
                except OSError:
                    pass
            self.sock = None

    # -- requests ---------------------------------------------------------------
    def _exchange(self, requests):
        ids = []
        payload = []
        for method, params in requests:
            rid = self.next_id
            self.next_id += 1
            ids.append(rid)
            payload.append(json.dumps({"id": rid, "method": method, "params": params or {}}, ensure_ascii=False))
        self.sock.sendall(("\n".join(payload) + "\n").encode("utf-8"))
        replies = {}
        wanted = set(ids)
        while len(replies) < len(ids):
            while b"\n" not in self.buf:
                chunk = self.sock.recv(1 << 16)
                if not chunk:
                    self.close()
                    raise NotConnected("PhotoCraft closed the connection")
                self.buf += chunk
            raw, self.buf = self.buf.split(b"\n", 1)
            reply = json.loads(raw)
            if reply.get("id") in wanted:
                replies[reply["id"]] = Reply(reply)
        self.last_used = time.monotonic()
        return [replies[i] for i in ids]

    def batch(self, requests):
        """Send requests together; returns one Reply per request, in order."""
        with self.lock:
            if self.sock is None or time.monotonic() - self.last_used > IDLE_RECONNECT:
                self.connect()
            try:
                return self._exchange(requests)
            except (OSError, ValueError) as e:
                # Never resend: an edit may already have been applied.
                self.close()
                raise NotConnected("connection lost: %s (the last operation may have run)" % e)

    def call(self, method, params=None):
        return self.batch([(method, params)])[0].value()

    def run(self, command, **params):
        return self.call("engine.execute", {"command": command, "params": params})
