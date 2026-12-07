"""Phase 5: saved states (settings.jsx "States") and the port's own options."""
import os
import queue
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from typer_pc.controller import Controller  # noqa: E402
from typer_pc.core import styles  # noqa: E402
from typer_pc.core.storage import Storage  # noqa: E402


class Host:
    def __init__(self):
        self.opened = []

    def check(self):
        return ""

    def open_page(self, path, close_path=None, save_to=None):
        self.opened.append(path)
        return "", {"path": path, "saved": None, "closeError": None}


class StatesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.storage = Storage(os.path.join(tmp.name, "storage.json"))
        self.a, self.b = styles.new_style("A"), styles.new_style("B")
        self.storage.write({"text": "Page 1\nuno\nPage 2\ndos", "styles": [self.a, self.b],
                            "images": [{"name": "1.png", "path": "/c/1.png"}, {"name": "2.png", "path": "/c/2.png"}]})
        self.queue = queue.Queue()
        self.host = Host()
        self.c = Controller(host=self.host, storage=self.storage, schedule=lambda fn, *a: self.queue.put((fn, a)))
        self.c.connected = True

    def drain(self):
        while True:
            try:
                fn, args = self.queue.get(timeout=0.3)
            except queue.Empty:
                return
            fn(*args)

    def test_save_and_load(self):
        c = self.c
        c.act("set_current_line_index", 3)
        c.act("set_current_style_id", self.b["id"])
        self.assertFalse(c.save_state("  "))
        self.assertEqual(c.message, ("error", c.t("settingsStateNameRequired")))
        self.assertTrue(c.save_state("Capítulo 3"))
        snap = c.saved_states()["Capítulo 3"]
        self.assertEqual((snap["text"], snap["currentLineIndex"], snap["currentStyleId"], snap["version"]),
                         ("Page 1\nuno\nPage 2\ndos", 3, self.b["id"], 1))
        # the snapshot survives the normal saving of the state
        c.act("set_text", "otro guion")
        c.set_images([])
        self.assertIn("Capítulo 3", Storage(self.storage.path).read("states"))
        self.drain()
        self.host.opened.clear()
        self.assertTrue(c.load_state("Capítulo 3"))
        self.drain()
        self.assertEqual(c.state["text"], "Page 1\nuno\nPage 2\ndos")
        self.assertEqual(c.state["currentLine"]["text"], "dos")
        self.assertEqual(c.state["currentStyleId"], self.b["id"])
        self.assertEqual(self.host.opened, ["/c/2.png"])  # the snapshot's page is opened
        self.assertEqual(len(c.state["styles"]), 2)  # styles are not part of a state

    def test_load_missing_and_delete(self):
        c = self.c
        self.assertFalse(c.load_state("nope"))
        c.save_state("x")
        c.save_state("y")
        c.delete_states(["x"])
        self.assertEqual(list(c.saved_states()), ["y"])

    def test_port_options(self):
        c = self.c
        self.assertFalse(c.option("globalShortcuts", False))
        c.set_port_option("globalShortcuts", True)
        c.act("next_line")  # a state save must keep it
        self.assertTrue(Storage(self.storage.path).read("photocraft")["globalShortcuts"])



class NoChannelTest(unittest.TestCase):
    def test_photocraft_open_without_channel(self):
        class Host:
            def check(self):
                return "connection refused"

            def photocraft_running(self):
                return True
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        q = queue.Queue()
        c = Controller(host=Host(), storage=Storage(os.path.join(tmp.name, "s.json")),
                       schedule=lambda fn, *a: q.put((fn, a)))
        c.check_connection()
        fn, args = q.get(timeout=5)
        fn(*args)
        self.assertFalse(c.connected)
        self.assertEqual(c.message, ("error", c.t("errorPhotoCraftNoChannel")))
        self.assertEqual(c.status_text, c.t("errorPhotoCraftNoChannel"))
        c.check_connection()  # told once, not on every retry
        c.message = None
        fn, args = q.get(timeout=5)
        fn(*args)
        self.assertIsNone(c.message)


if __name__ == "__main__":
    unittest.main()
