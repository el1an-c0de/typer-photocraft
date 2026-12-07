import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from typer_pc.core import i18n, layout, markdown, styles
from typer_pc.core.state import TyperState, build_lines, normalize_folders
from typer_pc.core.storage import Storage


def make_style(name, prefixes=(), folder=None, size=20):
    st = styles.new_style(name, folder=folder, prefixes=list(prefixes))
    styles.text_style(st)["size"] = size
    return st


class MarkdownTest(unittest.TestCase):
    def test_runs(self):
        p = markdown.parse_markdown_runs("**Hola** *mundo* ***ambos*** fin")
        self.assertEqual(p["text"], "Hola mundo ambos fin")
        self.assertEqual([(r["text"], r["bold"], r["italic"]) for r in p["runs"]], [
            ("Hola", True, False), (" ", False, False), ("mundo", False, True), (" ", False, False),
            ("ambos", True, True), (" fin", False, False)])
        self.assertTrue(p["hasFormatting"])

    def test_escape_and_unmatched(self):
        p = markdown.parse_markdown_runs(r"a \*no\* b *c")
        self.assertEqual(p["text"], "a *no* b *c")
        self.assertFalse(p["hasFormatting"])

    def test_underscore_and_nesting(self):
        p = markdown.parse_markdown_runs("__x *y*__")
        self.assertEqual([(r["text"], r["bold"], r["italic"]) for r in p["runs"]],
                         [("x ", True, False), ("y", True, True)])

    def test_payload_and_ranges(self):
        text, runs = markdown.build_rich_text_payload("**A** b", True)
        self.assertEqual(text, "A b")
        self.assertEqual(markdown.runs_to_ranges(runs), [(0, 1, True, False)])
        self.assertEqual(markdown.build_rich_text_payload("**A** b", False), ("**A** b", None))
        self.assertEqual(markdown.build_rich_text_payload("plain", True), ("plain", None))


class LinesTest(unittest.TestCase):
    def setUp(self):
        self.reg = make_style("Regular", ["REG:"])
        self.sfx = make_style("SFX", ["SFX:", "S:"])
        self.state = TyperState()
        self.state.save_style(self.reg)
        self.state.save_style(self.sfx)

    def test_parse(self):
        self.state.set_text("Page 1\nHola\n## nota\n\nSFX:¡Boom!\n//sigue\nREG: Normal\nPage 2\nFin")
        lines = self.state["lines"]
        self.assertEqual([l["ignore"] for l in lines], [True, False, True, True, False, False, False, True, False])
        self.assertEqual([l["index"] for l in lines if not l["ignore"]], [1, 2, 3, 4, 5])
        self.assertEqual(lines[4]["text"], "¡Boom!")
        self.assertEqual(lines[4]["style"]["id"], self.sfx["id"])
        self.assertEqual(lines[5]["style"]["id"], self.sfx["id"])  # "//" reuses the previous style
        self.assertEqual(lines[5]["text"], "sigue")
        self.assertEqual(lines[6]["text"], "Normal")

    def test_ignore_tags_and_prefixes(self):
        self.state.set_ignore_tags("[x];<y>")
        self.state.set_ignore_line_prefixes("#;%")
        self.state.set_text("a [x]b<y>\n# skip\n% skip")
        lines = self.state["lines"]
        self.assertEqual(lines[0]["text"], "a b")
        self.assertTrue(lines[1]["ignore"] and lines[2]["ignore"])

    def test_disabled_prefixes(self):
        self.state.toggle_style_prefixes(self.sfx["id"])
        self.state.set_text("SFX: x")
        self.assertIsNone(self.state["lines"][0]["style"])
        self.assertEqual(self.state["lines"][0]["text"], "SFX: x")

    def test_folder_priority(self):
        fid = self.state.save_folder({"name": "Serie"})
        other = make_style("Other REG", ["REG:"], folder=fid)
        self.state.save_style(other)
        self.state.set_current_style_id(other["id"])
        self.state.set_text("REG:hola")
        self.assertEqual(self.state["lines"][0]["style"]["id"], other["id"])
        self.state.set_current_style_id(self.reg["id"])
        self.state.set_text("REG:hola ")
        self.assertEqual(self.state["lines"][0]["style"]["id"], self.reg["id"])

    def test_navigation_and_style_selection(self):
        self.state.set_default_style_id(self.reg["id"])
        self.state.set_text("uno\nSFX:dos\n## x\ntres")
        self.assertEqual(self.state["currentLineIndex"], 0)
        self.state.next_line()
        self.assertEqual(self.state["currentLineIndex"], 1)
        self.assertEqual(self.state["currentStyleId"], self.sfx["id"])
        self.state.next_line()
        self.assertEqual(self.state["currentLineIndex"], 3)
        self.assertEqual(self.state["currentStyleId"], self.reg["id"])  # default style
        self.state.next_line()
        self.assertEqual(self.state["currentLineIndex"], 3)
        self.state.prev_line()
        self.assertEqual(self.state["currentLineIndex"], 1)

    def test_last_line_of_page_and_next_page(self):
        self.state.set_images([{"name": "01.png", "path": "/x/01.png"}, {"name": "02.png", "path": "/x/02.png"}])
        self.state.set_text("Page 1\na\nb\nPage 2\nc")
        self.state.set_current_line_index(2)
        self.assertTrue(self.state["currentLine"]["last"])
        self.assertFalse(self.state.next_line(add=True))  # a paste does not leave the page
        self.assertEqual(self.state["currentLineIndex"], 2)
        self.state.set_current_line_index(1)
        self.assertTrue(self.state.next_page())
        self.assertEqual(self.state["currentLineIndex"], 4)
        self.assertEqual(self.state.page_image_for_line()["name"], "02.png")
        self.assertEqual(self.state.page_image_for_line(1)["name"], "01.png")

    def test_invalid_current_line_repaired(self):
        self.state.set_text("## a\n\nreal")
        self.assertEqual(self.state["currentLineIndex"], 2)

    def test_persistence(self):
        saved = {}
        st = TyperState(on_store=saved.update)
        st.set_text("hola")
        self.assertEqual(saved["text"], "hola")
        self.assertNotIn("lines", saved)
        st2 = TyperState(stored=saved)
        self.assertEqual(st2["lines"][0]["text"], "hola")


class FoldersTest(unittest.TestCase):
    def test_normalize(self):
        f = normalize_folders([{"id": "a", "order": 5}, {"id": "b", "parentId": "zz", "order": 1},
                               {"id": "c", "parentId": "a"}])
        by = {x["id"]: x for x in f}
        self.assertIsNone(by["b"]["parentId"])
        self.assertEqual((by["b"]["order"], by["a"]["order"]), (0, 1))

    def test_delete_and_style_order(self):
        st = TyperState()
        fa = st.save_folder({"name": "A"})
        fb = st.save_folder({"name": "B", "parentId": fa})
        s1 = make_style("in B", folder=fb)
        s0 = make_style("loose")
        st.save_style(s1)
        st.save_style(s0)
        self.assertEqual([s["name"] for s in st["styles"]], ["loose", "in B"])
        st.delete_folder(fa)
        self.assertEqual(st["folders"], [])
        self.assertIsNone(next(s for s in st["styles"] if s["name"] == "in B")["folder"])


class StyleTranslationTest(unittest.TestCase):
    def test_default_style(self):
        st = styles.new_style("x")
        pc = styles.to_photocraft(st, px_per_pt=300 / 72)
        c = pc["character"]
        self.assertEqual(c["font"], "Tahoma")
        self.assertAlmostEqual(c["size"], 14 * 72 / 300, places=3)
        self.assertEqual(c["leading"], "auto")
        self.assertEqual(c["color"], "#000000")
        self.assertEqual(pc["paragraph"]["align"], "center")
        self.assertIsNone(pc["stroke"])
        self.assertEqual(pc["antialias"], "smooth")

    def test_fields(self):
        st = styles.new_style("x")
        ts = styles.text_style(st)
        ts.update({"leading": 30, "syntheticBold": True, "fontCaps": "allCaps", "underline": "underlineOnLeftInVertical",
                   "strikethrough": "strikethroughOff", "baseline": "superScript", "autoKern": "opticalKern",
                   "color": {"red": 255, "green": 16, "blue": 1}})
        styles.paragraph_style(st)["alignment"] = "justifyAll"
        st["stroke"] = {"enabled": False, "size": 4, "opacity": 80, "color": {"r": 255, "g": 255, "b": 255}}
        pc = styles.to_photocraft(st)
        c = pc["character"]
        self.assertEqual((c["leading"], c["fauxBold"], c["caps"], c["underline"], c["strikethrough"],
                          c["baseline"], c["kerning"], c["color"]),
                         (30, True, "all", True, False, "superscript", "optical", "#FF1001"))
        self.assertEqual(pc["paragraph"]["align"], "justifyAll")
        # host.js applies the stroke when size > 0 even if enabled is false
        self.assertEqual(pc["stroke"], {"size": 4, "position": "outside", "color": "#FFFFFF", "opacity": 80})

    def test_missing_size_and_scale(self):
        st = styles.new_style("x")
        del styles.text_style(st)["size"]
        self.assertEqual(styles.to_photocraft(st)["size_px"], styles.FALLBACK_TEXT_SIZE)
        st2 = make_style("y", size=20)
        styles.text_style(st2)["leading"] = 24
        scaled = styles.scaled_style(st2, 150)
        self.assertEqual((styles.text_style(scaled)["size"], styles.text_style(scaled)["leading"]), (30, 36))
        self.assertEqual(styles.text_style(st2)["size"], 20)

    def test_prefixes_and_hex(self):
        self.assertEqual(styles.parse_prefixes("A:; B:\nC:"), ["A:", "B:", "C:"])
        self.assertEqual(styles.hex_to_rgb("#0A0B0C"), {"red": 10, "green": 11, "blue": 12})


class LayoutTest(unittest.TestCase):
    def test_dimensions(self):
        sel = layout.bounds_from_xywh([100, 50, 400, 200])
        self.assertEqual(sel["xMid"], 300)
        self.assertEqual(layout.calculate_selection_dimensions(sel, 0), {"width": 360, "height": 200})
        self.assertEqual(layout.calculate_selection_dimensions(sel, 10)["width"], 340)
        self.assertEqual(layout.calculate_selection_dimensions(sel, 500)["width"], 10)

    def test_clamp_and_plan(self):
        sel = layout.bounds_from_xywh([0, 0, 9, 100])
        self.assertEqual(layout.clamp_adjust_amount(sel, -5), -3)
        self.assertEqual(layout.clamp_adjust_amount(layout.bounds_from_xywh([0, 0, 3, 3]), -5), 0)
        self.assertEqual(layout.clamp_adjust_amount(sel, 5), 5)
        self.assertEqual(layout.adjust_plan(30)[:3], [30, -30, -5])
        self.assertEqual(len(layout.adjust_plan(0)), 12)

    def test_small_and_fallback(self):
        self.assertTrue(layout.is_small(layout.bounds_from_xywh([0, 0, 10, 19])))
        self.assertFalse(layout.is_small(layout.bounds_from_xywh([0, 0, 10, 20])))
        b = layout.fallback_sequence(layout.bounds_from_xywh([10, 10, 100, 100]))
        self.assertEqual((b["left"], b["width"]), (10, 100))
        self.assertEqual(layout.bounds_from_x0y0x1y1([1, 2, 11, 22])["height"], 20)

    def test_centre(self):
        sel = layout.bounds_from_xywh([0, 0, 100, 100])
        text = layout.bounds_from_x0y0x1y1([10, 10, 30, 20])
        self.assertEqual(layout.centre_offset(sel, text), (30, 35))


class I18nTest(unittest.TestCase):
    def test_parse(self):
        d = i18n.parse_locale_file("# c\na=1\nb=line\\\ncont\n c = x=y\n")
        self.assertEqual(d, {"a": "1", "b": "line\ncont", "c": " x=y"})

    def test_languages(self):
        self.assertEqual(i18n.detect_language({"LANG": "es_MX.UTF-8"}), "es_SP")
        self.assertEqual(i18n.detect_language({"LANG": "C"}), "en_US")
        loc = i18n.Locale("es_SP")
        self.assertEqual(loc["errorNoSelection"], "No hay área seleccionada.")
        self.assertEqual(i18n.Locale("en_US")["nextLine"], "Next line")
        self.assertEqual(loc["unknown-key"], "unknown-key")


class StorageTest(unittest.TestCase):
    def test_roundtrip_and_corrupt(self):
        with tempfile.TemporaryDirectory() as d:
            st = Storage(os.path.join(d, "s.json"))
            self.assertEqual(st.read(), {})
            st.write({"a": 1})
            st.write({"b": 2})
            self.assertEqual(st.read(), {"a": 1, "b": 2})
            self.assertEqual(st.read("b"), 2)
            with open(st.path, "w") as f:
                f.write("{bad")
            self.assertEqual(st.read(), {})
            self.assertTrue(os.path.exists(st.path + ".corrupt"))


if __name__ == "__main__":
    unittest.main()
