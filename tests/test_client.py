"""Finding PhotoCraft's control channel (typer_pc.host.client.resolve_endpoint)."""
import json
import os
import tempfile
import unittest
from unittest import mock

from typer_pc.host import client


class EndpointTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = os.path.join(self.tmp.name, "photocraft")
        os.makedirs(self.config)
        env = {"PHOTOCRAFT_CONFIG_DIR": self.config, "XDG_CONFIG_HOME": self.tmp.name,
               "HOME": self.tmp.name}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("TYPER_PC_PORT", None)

    def publish(self, **data):
        info = {"version": 1, "pid": os.getpid(), "port": 7900,
                "tokenFile": os.path.join(self.config, "agent-control.token")}
        info.update(data)
        with open(os.path.join(self.config, client.CONNECTION_FILE), "w") as f:
            json.dump(info, f)

    def test_published_connection(self):
        self.publish()
        self.assertEqual(client.resolve_endpoint(),
                         (7900, os.path.join(self.config, "agent-control.token")))

    def test_stale_file_of_a_dead_process_is_ignored(self):
        self.publish(pid=2 ** 22 + 12345)  # above pid_max: never a live process
        self.assertEqual(client.resolve_endpoint(), (client.DEFAULT_PORT, client.DEFAULT_TOKEN_FILE))

    def test_unknown_format_is_ignored(self):
        self.publish(version=2)
        self.assertEqual(client.resolve_endpoint()[0], client.DEFAULT_PORT)

    def test_explicit_port_wins(self):
        self.publish()
        os.environ["TYPER_PC_PORT"] = "7999"
        self.assertEqual(client.resolve_endpoint()[0], 7999)

    def test_client_follows_the_published_port(self):
        c = client.PhotoCraftClient()
        self.publish(port=7911)
        c._resolve()
        self.assertEqual(c.port, 7911)
        fixed = client.PhotoCraftClient(port=7000, token_file="/x")
        fixed._resolve()
        self.assertEqual((fixed.port, fixed.token_file), (7000, "/x"))


if __name__ == "__main__":
    unittest.main()
