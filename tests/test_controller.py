"""Controller tests with a fake host (no PhotoCraft, no GTK)."""
import os
import queue
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from typer_pc.controller import Controller  # noqa: E402
from typer_pc.core import styles  # noqa: E402
from typer_pc.core.storage import Storage  # noqa: E402
from typer_pc.host.client import NotConnected  # noqa: E402


class FakeHost:
    def __init__(self, error="", fonts=True, raise_=None):
        self.error, self.fonts, self.raise_ = error, fonts, raise_
        self.calls = []

    def check(self):
        return ""

    def font_available(self, style):
        return self.fonts

    def forget_fonts(self):
        pass

    def font_families(self):
        return ["Tahoma"]

    def font_faces(self, family):
        return [{"postscriptName": "Tahoma", "style": "Regular"}]

    def create_text_layer_in_selection(self, text, style, **kw):
        if self.raise_:
            raise self.raise_
        self.calls.append((text, style, kw))
        return self.error, {"layer": 1}

    def set_active_layer_text(self, text, style, direction=None, rich_runs=None):
        self.calls.append(("set", text, style, direction, rich_runs))
        return self.error, {}

    def align_text_layer_to_selection(self, resize=False, padding=0):
        self.calls.append(("align", resize, padding))
        return self.error, {}

    def change_active_layer_text_size(self, delta):
        self.calls.append(("size", delta))
        return self.error, {}


class _Base(unittest.TestCase):
    def make(self, host, text="Page 1\nN: uno **dos**\ndos\nPage 2\ntres", images=True, **extra):
        self.tmp = tempfile.TemporaryDirectory()
        storage = Storage(os.path.join(self.tmp.name, "storage.json"))
        style = styles.new_style("Bocadillo", prefixes=["N:"])
        data = {"text": text, "styles": [style], "interpretMarkdown": True}
        if images:
            data["images"] = [{"name": "p1.png"}, {"name": "p2.png"}]
        data.update(extra)
        storage.write(data)
        # One queue per controller: late callbacks of an earlier controller in the same test
        # must not be taken for this one's.
        done = self.done = queue.Queue()
        c = Controller(host=host, storage=storage, schedule=lambda fn, *a: done.put((fn, a)))
        self.addCleanup(self.tmp.cleanup)
        return c

    def run_jobs(self, c):
        fn, args = self.done.get(timeout=5)
        fn(*args)

    def current_text(self, c):
        return c.state["currentLine"]["text"]


class ControllerTest(_Base):
    def test_paste_moves_to_next_line(self):
        host = FakeHost()
        c = self.make(host)
        c.paste()
        self.assertTrue(c.busy)
        self.run_jobs(c)
        text, style, kw = host.calls[0]
        self.assertEqual(text, "uno dos")  # Markdown removed, runs passed apart
        self.assertEqual(kw["rich_runs"][1]["bold"], True)
        self.assertEqual(kw["padding"], 10)
        self.assertEqual(self.current_text(c), "dos")
        self.assertFalse(c.busy)

    def test_paste_does_not_leave_last_line_of_page(self):
        host = FakeHost()
        c = self.make(host)
        c.next_line()
        self.assertEqual(self.current_text(c), "dos")
        c.paste()
        self.run_jobs(c)
        self.assertEqual(self.current_text(c), "dos")

    def test_paste_error_keeps_line(self):
        c = self.make(FakeHost(error="smallSelection"))
        c.paste()
        self.run_jobs(c)
        self.assertEqual(c.message, ("error", c.t("errorSmallSelection")))
        self.assertEqual(self.current_text(c), "uno **dos**")

    def test_not_connected(self):
        c = self.make(FakeHost(raise_=NotConnected("nope")))
        c.paste()
        self.run_jobs(c)
        self.assertFalse(c.connected)
        self.assertEqual(c.message[0], "error")

    def test_missing_font_warns_but_advances(self):
        c = self.make(FakeHost(fonts=False))
        c.paste()
        self.run_jobs(c)
        self.assertEqual(c.message[0], "warning")
        self.assertEqual(self.current_text(c), "dos")

    def test_empty_script(self):
        host = FakeHost()
        c = self.make(host, text="")
        c.paste()
        self.assertEqual(c.message, ("error", c.t("errorNoText")))
        self.assertEqual(host.calls, [])

    def test_text_scale(self):
        host = FakeHost()
        c = self.make(host, textScale=150)
        c.paste()
        self.run_jobs(c)
        self.assertEqual(styles.style_size(host.calls[0][1]), 21)  # 14 px * 150 %

    def test_state_is_saved(self):
        c = self.make(FakeHost())
        c.next_line()
        self.assertEqual(Storage(c.storage.path).read("currentLineIndex"), c.state["currentLineIndex"])



class PlacementTest(_Base):
    """Phase 3: Apply, Insert text, apply style, Center, Size ± (hotkeys.jsx / previewBlock.jsx)."""

    def test_apply_sends_text_and_scaled_style_and_advances(self):
        host = FakeHost()
        c = self.make(host, textScale=200, direction="rtl")
        c.apply()
        self.run_jobs(c)
        kind, text, style, direction, runs = host.calls[0]
        self.assertEqual((kind, text, direction), ("set", "uno dos", "rtl"))
        self.assertEqual(styles.style_size(style), 28)
        self.assertTrue(runs[1]["bold"])
        self.assertEqual(self.current_text(c), "dos")

    def test_apply_error_is_no_text_layer(self):
        c = self.make(FakeHost(error="layer"))
        c.apply()
        self.run_jobs(c)
        self.assertEqual(c.message, ("error", c.t("errorNoTextLayer")))
        self.assertEqual(self.current_text(c), "uno **dos**")
        c2 = self.make(FakeHost(error="whatever"))
        c2.apply()
        self.run_jobs(c2)
        self.assertEqual(c2.message, ("error", c2.t("errorNoTextLayer")))

    def test_apply_without_text_or_style(self):
        host = FakeHost()
        c = self.make(host, text="", styles=[])
        c.apply()
        self.assertEqual(c.message, ("error", c.t("errorNoTextNoStyle")))
        self.assertEqual(host.calls, [])

    def test_insert_text_keeps_layer_style(self):
        host = FakeHost()
        c = self.make(host)
        c.insert_text()
        self.run_jobs(c)
        self.assertEqual(host.calls[0][:3], ("set", "uno dos", None))
        self.assertEqual(self.current_text(c), "dos")

    def test_insert_given_line(self):
        host = FakeHost()
        c = self.make(host)
        target = next(l for l in c.state["lines"] if l["text"] == "tres")
        c.insert_text(target["rawIndex"])
        self.run_jobs(c)
        self.assertEqual(host.calls[0][1], "tres")

    def test_apply_style_unscaled_and_keep_size(self):
        host = FakeHost()
        c = self.make(host, textScale=200)
        sid = c.state["styles"][0]["id"]
        c.apply_style(sid)
        self.run_jobs(c)
        self.assertIsNone(host.calls[0][1])
        self.assertEqual(styles.style_size(host.calls[0][2]), 14)
        c.apply_style(sid, keep_size=True)
        self.run_jobs(c)
        self.assertNotIn("size", styles.text_style(host.calls[1][2]))
        self.assertEqual(styles.style_size(c.state["styles"][0]), 14)  # library untouched
        self.assertEqual(self.current_text(c), "uno **dos**")  # no advance

    def test_center_uses_settings(self):
        host = FakeHost()
        c = self.make(host, resizeTextBoxOnCenter=True, internalPadding=4)
        c.center()
        self.run_jobs(c)
        self.assertEqual(host.calls[0], ("align", True, 4))
        c2 = self.make(FakeHost(error="noSelection"))
        c2.center()
        self.run_jobs(c2)
        self.assertEqual(c2.message, ("error", c2.t("errorNoSelection")))

    def test_size_uses_increment(self):
        host = FakeHost()
        c = self.make(host, textSizeIncrement=3)
        c.change_size(-1)
        self.run_jobs(c)
        self.assertEqual(host.calls[0], ("size", -3))


if __name__ == "__main__":
    unittest.main()
