"""Phase 4: pages (chapter images, Page N, autoClosePSD) and multi-bubble."""
import os
import queue
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from typer_pc.controller import Controller  # noqa: E402
from typer_pc.core import pages, styles  # noqa: E402
from typer_pc.core.state import TyperState  # noqa: E402
from typer_pc.core.storage import Storage  # noqa: E402


def bounds(x, y, w, h):
    return {"left": x, "top": y, "right": x + w, "bottom": y + h, "width": w, "height": h,
            "xMid": x + w / 2, "yMid": y + h / 2}


class PagesCoreTest(unittest.TestCase):
    def test_images_natural_order_and_filter(self):
        images = pages.images_from_paths(["/c/p10.png", "/c/p2.PSD", "/c/notes.txt", "/c/p1.jpg"])
        self.assertEqual([i["name"] for i in images], ["p1.jpg", "p2.PSD", "p10.png"])
        self.assertEqual(images[0], {"name": "p1.jpg", "baseName": "p1", "path": "/c/p1.jpg"})

    def test_work_path(self):
        self.assertEqual(pages.work_path({"path": "/c/01.png"}), "/c/01.psd")
        self.assertEqual(pages.work_path({"path": "/c/01.psd"}), "/c/01.psd")
        self.assertEqual(pages.open_path({"path": "/c/01.png", "work": "/nope/01.psd"}), "/c/01.png")

    def test_page_of_line(self):
        state = TyperState({"text": "Page 1\nuno\nPage 2\ndos\nPage 9\ntres",
                            "images": [{"name": "a", "path": "/a"}, {"name": "b", "path": "/b"}]})
        line = lambda text: next(l["rawIndex"] for l in state["lines"] if l["text"] == text)  # noqa: E731
        self.assertEqual(state.page_image_for_line(line("uno"))["path"], "/a")
        self.assertEqual(state.page_image_for_line(line("dos"))["path"], "/b")
        self.assertEqual(state.page_image_for_line(line("tres"))["path"], "/b")  # no image 9

    def test_selection_hash(self):
        self.assertEqual(pages.selection_hash(bounds(10, 20, 100, 50)), "60_45_100_50")

    def test_plan_uses_captured_lines_and_styles(self):
        a = styles.new_style("A", prefixes=["A:"])
        b = styles.new_style("B")
        state = TyperState({"text": "uno\nA: dos\n## nota\ntres\ncuatro", "styles": [a, b],
                            "currentStyleId": b["id"], "textScale": 200})
        state.add_selection(bounds(0, 0, 100, 100), 0)
        state.add_selection(bounds(0, 0, 100, 100), 1)
        state.add_selection(bounds(0, 0, 100, 100))      # no line: the next free line (3)
        state.add_selection(bounds(0, 0, 100, 100))      # 4
        state.add_selection(bounds(0, 0, 100, 100))      # script exhausted
        plan = pages.plan_stored_selections(state)
        self.assertEqual([line["text"] for line, _ in plan], ["uno", "dos", "tres", "cuatro"])
        self.assertEqual([s["name"] for _, s in plan], ["B", "A", "B", "B"])
        self.assertEqual(styles.style_size(plan[0][1]), 28)
        self.assertEqual(styles.style_size(b), 14)  # the library is not scaled

    def test_multi_bubble_off_clears(self):
        state = TyperState({})
        state.set_option("multiBubbleMode", True)
        state.add_selection(bounds(0, 0, 50, 50), 0)
        state.remove_selection(5)
        self.assertEqual(len(state["storedSelections"]), 1)
        state.set_option("multiBubbleMode", False)
        self.assertEqual(state["storedSelections"], [])


class FakeHost:
    def __init__(self):
        self.calls = []
        self.selection = ("", bounds(100, 100, 200, 150))
        self.open_result = None

    def check(self):
        return ""

    def font_families(self):
        return []

    def forget_fonts(self):
        pass

    def font_available(self, style):
        return True

    def current_selection(self):
        return self.selection

    def create_text_layers_in_stored_selections(self, items, **kw):
        self.calls.append(("multi", items, kw))
        return "", {"layers": [1] * len(items)}

    def create_text_layer_in_selection(self, text, style, **kw):
        self.calls.append(("paste", text))
        return "", {}

    def open_page(self, path, close_path=None, save_to=None):
        self.calls.append(("open", path, close_path, save_to))
        return self.open_result or ("", {"path": path, "saved": save_to if close_path else None,
                                         "closeError": None})


class ControllerPagesTest(unittest.TestCase):
    def make(self, **data):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        storage = Storage(os.path.join(self.tmp.name, "storage.json"))
        storage.write(data)
        self.queue = queue.Queue()
        self.host = FakeHost()
        c = Controller(host=self.host, storage=storage, schedule=lambda fn, *a: self.queue.put((fn, a)))
        c.connected = True
        return c

    def drain(self):
        while True:
            try:
                fn, args = self.queue.get(timeout=0.3)
            except queue.Empty:
                return
            fn(*args)

    def opens(self):
        return [c for c in self.host.calls if c[0] == "open"]

    def test_line_change_opens_page_once(self):
        images = [{"name": "01.png", "path": "/c/01.png"}, {"name": "02.png", "path": "/c/02.png"}]
        c = self.make(text="Page 1\nuno\ndos\nPage 2\ntres", images=images)
        c.sync_page()
        self.drain()
        c.next_line()
        self.drain()
        c.next_line()
        self.drain()
        self.assertEqual([o[1] for o in self.opens()], ["/c/01.png", "/c/02.png"])
        self.assertIsNone(self.opens()[1][2])  # autoClosePSD off: nothing closed
        self.assertEqual(c.state["lastOpenedImagePath"], "/c/02.png")

    def test_auto_close_saves_previous_page_as_psd(self):
        images = [{"name": "01.png", "path": "/c/01.png"}, {"name": "02.png", "path": "/c/02.png"}]
        c = self.make(text="Page 1\nuno\nPage 2\ndos", images=images, autoClosePSD=True)
        c.sync_page()
        self.drain()
        c.next_page()
        self.drain()
        self.assertEqual(self.opens()[1], ("open", "/c/02.png", "/c/01.png", "/c/01.psd"))
        self.assertEqual(c.state["images"][0]["work"], "/c/01.psd")

    def test_page_outside_root(self):
        c = self.make(text="Page 1\nuno", images=[{"name": "01.png", "path": "/x/01.png"}])
        self.host.open_result = ("root", {"path": None, "saved": None, "closeError": None})
        c.sync_page()
        self.drain()
        self.assertEqual(c.message, ("error", c.t("errorPageOutsideRoot") % "/x/01.png"))

    def test_poll_stores_new_selections_and_advances(self):
        c = self.make(text="uno\ndos\ntres", multiBubbleMode=True)
        c.poll_selection()
        self.drain()
        c.poll_selection()  # same selection: nothing
        self.drain()
        self.assertEqual(len(c.state["storedSelections"]), 1)
        self.assertEqual(c.state["currentLine"]["text"], "dos")
        self.host.selection = ("", bounds(400, 100, 200, 150))
        c.poll_selection()
        self.drain()
        self.assertEqual(len(c.state["storedSelections"]), 2)
        self.assertEqual(c.state["storedSelections"][1]["lineIndex"], 1)

    def test_poll_does_nothing_outside_multi_mode(self):
        c = self.make(text="uno\ndos")
        c.poll_selection()
        self.drain()
        self.assertEqual(c.state["storedSelections"], [])

    def test_paste_fills_stored_selections_and_clears(self):
        c = self.make(text="uno **x**\ndos\ntres", multiBubbleMode=True, interpretMarkdown=True)
        for x in (0, 300):
            self.host.selection = ("", bounds(x, 0, 200, 150))
            c.poll_selection()
            self.drain()
        c.paste()
        self.drain()
        kind, items, _kw = self.host.calls[-1]
        self.assertEqual(kind, "multi")
        self.assertEqual([i[0] for i in items], ["uno x", "dos"])
        self.assertTrue(items[0][2][1]["bold"])
        self.assertEqual(items[1][3]["left"], 300)
        self.assertEqual(c.state["storedSelections"], [])
        self.assertEqual(c.state["currentLine"]["text"], "tres")  # no extra advance

    def test_remove_and_toggle(self):
        c = self.make(text="uno\ndos", multiBubbleMode=True)
        c.capture_selection()
        self.drain()
        c.remove_last_selection()
        self.assertEqual(c.state["storedSelections"], [])
        c.capture_selection()
        self.drain()
        c.toggle_multi_bubble()
        self.assertFalse(c.state["multiBubbleMode"])
        self.assertEqual(c.state["storedSelections"], [])


if __name__ == "__main__":
    unittest.main()
