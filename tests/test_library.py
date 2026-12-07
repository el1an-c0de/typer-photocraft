"""Library import/export (TypeR 2.5.0 JSON formats) and folder/style reducer actions."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from typer_pc.core import library, styles  # noqa: E402
from typer_pc.core.state import TyperState  # noqa: E402


def make_state():
    st = TyperState()
    a = st.save_folder({"name": "Serie"})
    b = st.save_folder({"name": "Gritos", "parentId": a})
    st.save_style(dict(styles.new_style("Normal", folder=a, prefixes=["N:"]), id="s1", edited=100))
    st.save_style(dict(styles.new_style("Grito", folder=b, prefixes=["G:"]), id="s2", edited=100))
    st.save_style(dict(styles.new_style("Suelto"), id="s3", edited=100))
    return st, a, b


class ExportTest(unittest.TestCase):
    def test_export_folder_shape(self):
        st, a, _b = make_state()
        data = library.export_folder(st.s, a)
        self.assertEqual(data["name"], "Serie")
        self.assertEqual([s["name"] for s in data["exportedStyles"]], ["Normal"])
        self.assertEqual(set(data["exportedStyles"][0]), {"name", "textProps", "prefixes", "prefixColor", "stroke"})
        self.assertEqual(library.kind_of(json.loads(library.dumps(data))), "folder")

    def test_export_unsorted(self):
        st, _a, _b = make_state()
        self.assertEqual([s["name"] for s in library.export_folder(st.s, None, "Unsorted")["exportedStyles"]],
                         ["Suelto"])

    def test_export_library_and_settings(self):
        st, a, b = make_state()
        data = library.export_library(st.s, [a, b], False, "0.1.0")
        self.assertEqual(library.kind_of(data), "library")
        self.assertEqual({s["id"] for s in data["styles"]}, {"s1", "s2"})
        self.assertRegex(data["exported"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")
        st.set_ignore_line_prefixes("##;REM")
        data = library.export_library(st.s, [a], True, "0.1.0")
        self.assertEqual(data["ignoreLinePrefixes"], ["##", "REM"])
        self.assertEqual(library.kind_of(data), "state")

    def test_folder_tree_order(self):
        st, a, b = make_state()
        c = st.save_folder({"name": "Otra"})
        self.assertEqual([(f["name"], d) for f, d in library.folder_tree(st.s["folders"])],
                         [("Serie", 0), ("Gritos", 1), ("Otra", 0)])


class ImportTest(unittest.TestCase):
    def test_import_folder_creates_new_ids(self):
        st, a, _b = make_state()
        data = library.export_folder(st.s, a)
        folders, styles_, fid = library.merge_folder(st.s["folders"], st.s["styles"], data)
        st.set_library(folders, styles_, [fid])
        imported = [s for s in st.s["styles"] if s.get("folder") == fid]
        self.assertEqual([s["name"] for s in imported], ["Normal"])
        self.assertNotEqual(imported[0]["id"], "s1")
        self.assertEqual(len(st.s["folders"]), 3)
        self.assertIn(fid, st.s["openFolders"])

    def test_import_library_keeps_tree(self):
        st, a, b = make_state()
        data = json.loads(library.dumps(library.export_library(st.s, [a, b], False, "x")))
        fresh = TyperState()
        folders, styles_, count = library.merge_library(fresh.s["folders"], fresh.s["styles"], data)
        fresh.set_library(folders, styles_)
        self.assertEqual(count, 2)
        by_name = {f["name"]: f for f in fresh.s["folders"]}
        self.assertEqual(by_name["Gritos"]["parentId"], by_name["Serie"]["id"])
        grito = next(s for s in fresh.s["styles"] if s["name"] == "Grito")
        self.assertEqual(grito["folder"], by_name["Gritos"]["id"])

    def test_state_import_merge_by_edit_date(self):
        st, _a, _b = make_state()
        data = {"styles": [dict(st.s["styles"][0], name="Nuevo", edited=200)], "ignoreTags": ["[x]"],
                "unknownField": 1}
        self.assertTrue(st.import_needs_confirm(data))  # local styles missing from the import
        st.import_data(data, keep=True)
        names = sorted(s["name"] for s in st.s["styles"])
        self.assertIn("Nuevo", names)
        self.assertEqual(len(names), 3)
        self.assertEqual(st.s["ignoreTags"], ["[x]"])
        self.assertNotIn("unknownField", st.s)

    def test_state_import_replace(self):
        st, _a, _b = make_state()
        st.import_data({"styles": [dict(styles.new_style("Solo"), id="z", edited=1)]}, keep=False)
        self.assertEqual([s["name"] for s in st.s["styles"]], ["Solo"])

    def test_kind_of(self):
        self.assertEqual(library.kind_of({"name": "x", "exportedStyles": [{}]}), "folder")
        self.assertEqual(library.kind_of({"folders": [{}], "styles": [{}]}), "library")
        self.assertEqual(library.kind_of({"folders": [{}], "styles": [{}], "language": "es_SP"}), "state")
        self.assertEqual(library.kind_of({"text": "hola"}), "state")
        self.assertIsNone(library.kind_of([1]))


class FolderActionsTest(unittest.TestCase):
    def test_duplicate_folder_recursive(self):
        st, a, _b = make_state()
        new = st.duplicate_folder(a)
        names = sorted(f["name"] for f in st.s["folders"])
        self.assertEqual(names, ["Gritos", "Gritos copy", "Serie", "Serie copy"])
        copies = [s["name"] for s in st.s["styles"] if s["name"].endswith(" copy")]
        self.assertEqual(sorted(copies), ["Grito copy", "Normal copy"])
        self.assertIn(new, st.s["openFolders"])

    def test_move_folder_and_style(self):
        st, a, _b = make_state()
        c = st.save_folder({"name": "Otra"})
        st.move_folder(c, -1)
        self.assertEqual([f["name"] for f, _d in library.folder_tree(st.s["folders"]) if _d == 0], ["Otra", "Serie"])
        st.save_style(dict(styles.new_style("Suelto 2"), id="s4"))
        st.move_style("s4", -1)
        unsorted = [s["id"] for s in st.s["styles"] if not s.get("folder")]
        self.assertEqual(unsorted, ["s4", "s3"])

    def test_points_unit(self):
        style = styles.new_style("pt")
        style["textProps"]["typeUnit"] = "pointsUnit"
        styles.text_style(style)["size"] = 12
        pc = styles.to_photocraft(style, px_per_pt=300 / 72)
        self.assertEqual(pc["character"]["size"], 12)
        self.assertAlmostEqual(styles.style_size_px(style, 300 / 72), 50)

    def test_font_candidates(self):
        ts = {"fontName": "Anime Ace 2.0 BB Bold", "fontStyleName": "Bold", "fontPostScriptName": "AnimeAce2.0BB-Bold"}
        self.assertEqual(styles.font_family_candidates(ts)[:2], ["Anime Ace 2.0 BB Bold", "Anime Ace 2.0 BB"])
        self.assertEqual(styles.family_in(ts, ["Anime Ace 2.0 BB", "Arial"]), "Anime Ace 2.0 BB")
        self.assertEqual(styles.font_full_name("Arial", "Regular"), "Arial")
        self.assertEqual(styles.font_full_name("Arial", "Bold"), "Arial Bold")


if __name__ == "__main__":
    unittest.main()


class FromPhotoCraftTest(unittest.TestCase):
    def test_copy_layer_style(self):
        path = os.path.join(os.path.dirname(__file__), "fixtures", "type_info_sample.json")
        with open(path, encoding="utf-8") as f:
            info = json.load(f)  # type.info of a real PhotoCraft 0.23.1 text layer
        stroke = {"color": "#ffffff", "opacity": 80.0, "position": "outside", "size": 4.0}
        data = styles.from_photocraft(info, "Bold", stroke)
        ts = styles.text_style(data)
        self.assertEqual((ts["fontName"], ts["fontPostScriptName"], ts["size"], ts["leading"]),
                         ("DejaVu Sans Bold", "DejaVuSans-Bold", 30, 40))
        self.assertEqual(data["stroke"], {"enabled": True, "position": "outer", "size": 4, "opacity": 80,
                                          "color": {"r": 255, "g": 255, "b": 255}})
        pc = styles.to_photocraft(data, info["pxPerPt"])
        run = info["runs"][0]["style"]
        self.assertEqual(pc["character"]["size"], run["size_pt"])
        self.assertEqual(pc["character"]["leading"], run["leading_pt"])
        self.assertEqual(pc["character"]["caps"], "all")
        self.assertEqual(pc["character"]["kerning"], "optical")
        self.assertEqual(pc["character"]["color"], "#C81E1E")
        self.assertEqual(pc["paragraph"]["align"], "center")
        self.assertEqual(pc["stroke"]["size"], 4)
