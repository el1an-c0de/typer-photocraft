"""Application state and script parsing.

Port of the reducer in TypeR 2.5.0, app_src/context.jsx. Every mutating method ends with
_finish(), which reproduces the code that runs after the reducer's switch: folder
normalization, style ordering, prefix matching, line parsing, current line/style repair and
persistence of STORE_FIELDS.
"""
import copy
import re
import time

from .styles import new_id, parse_prefixes

STORE_FIELDS = [
    "notFirstTime", "text", "styles", "folders", "textScale", "textSizeIncrement",
    "currentLineIndex", "currentStyleId", "pastePointText", "ignoreLinePrefixes", "ignoreTags",
    "defaultStyleId", "autoClosePSD", "checkUpdates", "autoScrollStyle", "currentFolderTagPriority",
    "resizeTextBoxOnCenter", "images", "shortcut", "language", "theme", "direction", "middleEast",
    "lastOpenedImagePath", "storedSelections", "multiBubbleMode", "showTips", "showQuickStyleSize",
    "internalPadding", "interpretMarkdown", "styleSizeStep",
]

# Photoshop-era defaults, kept for import/export compatibility. In PhotoCraft the shortcuts are
# global desktop shortcuts that run `typer-pc <action>` (see README).
DEFAULT_SHORTCUT = {
    "add": ["WIN", "CTRL"],
    "center": ["WIN", "ALT"],
    "apply": ["WIN", "SHIFT"],
    "next": ["CTRL", "ENTER"],
    "previous": ["CTRL", "TAB"],
    "increase": ["CTRL", "SHIFT", "PLUS"],
    "decrease": ["CTRL", "SHIFT", "MINUS"],
    "insertText": ["WIN", "V"],
    "nextPage": ["SHIFT", "X"],
    "toggleMultiBubble": ["CTRL", "ALT", "M"],
}

PAGE_RE = re.compile(r"Page [0-9]+", re.IGNORECASE)
PAGE_NUM_RE = re.compile(r"Page ([0-9]+)", re.IGNORECASE)


def initial_state(stored=None):
    stored = stored or {}
    state = {
        "notFirstTime": False,
        "initiated": False,
        "text": "",
        "lines": [],
        "styles": [],
        "folders": [],
        "openFolders": [],
        "textScale": None,
        "textSizeIncrement": 1,
        "currentLine": None,
        "currentLineIndex": 0,
        "currentStyle": None,
        "currentStyleId": None,
        "pastePointText": False,
        "ignoreLinePrefixes": ["##"],
        "ignoreTags": [],
        "defaultStyleId": None,
        "autoClosePSD": False,
        "checkUpdates": False,  # no updater in this port
        "autoScrollStyle": stored.get("autoScrollStyle") is not False,
        "currentFolderTagPriority": stored.get("currentFolderTagPriority") is not False,
        "resizeTextBoxOnCenter": False,
        "showTips": stored.get("showTips") is not False,
        "showQuickStyleSize": stored.get("showQuickStyleSize") is not False,
        "images": [],
        "language": "auto",
        "theme": "default",
        "direction": "ltr",
        "middleEast": False,
        "lastOpenedImagePath": None,
        "storedSelections": [],
        "multiBubbleMode": False,
        "internalPadding": 10,
        "interpretMarkdown": stored.get("interpretMarkdown") is True,
        "styleSizeStep": 0.1,
    }
    for key, value in stored.items():
        state[key] = copy.deepcopy(value)
    state["theme"] = "default"
    state["shortcut"] = dict(DEFAULT_SHORTCUT, **(stored.get("shortcut") or {}))
    return state


# -- folders --------------------------------------------------------------------

def _order(folder):
    return folder.get("order") if isinstance(folder.get("order"), (int, float)) else 0


def normalize_folders(folders):
    normalized = []
    for folder in folders or []:
        f = dict(folder)
        if f.get("parentId") in (None, ""):
            f["parentId"] = None
        f["order"] = _order(f)
        normalized.append(f)
    ids = {f["id"] for f in normalized}
    for f in normalized:
        if f["parentId"] == f["id"] or (f["parentId"] and f["parentId"] not in ids):
            f["parentId"] = None
    groups = {}
    for f in normalized:
        groups.setdefault(f["parentId"] or "__root__", []).append(f)
    for siblings in groups.values():
        siblings.sort(key=_order)  # stable, like Array.prototype.sort
        for i, f in enumerate(siblings):
            f["order"] = i
    return normalized


def collect_descendant_folder_ids(folders, folder_id):
    ids = []
    if not folder_id:
        return ids
    queue = [folder_id]
    while queue:
        current = queue.pop(0)
        for child in folders or []:
            if (child.get("parentId") or None) == current:
                ids.append(child["id"])
                queue.append(child["id"])
    return ids


def get_folder_children(folders, parent_id=None):
    parent_id = parent_id or None
    return sorted([f for f in folders or [] if (f.get("parentId") or None) == parent_id], key=_order)


def folder_path(folders, folder_id):
    """Names from the root folder to folder_id."""
    by_id = {f["id"]: f for f in folders or []}
    names = []
    seen = set()
    while folder_id and folder_id in by_id and folder_id not in seen:
        seen.add(folder_id)
        names.append(by_id[folder_id].get("name", ""))
        folder_id = by_id[folder_id].get("parentId")
    return list(reversed(names))


class TyperState:
    """Holds the state dict (`self.s`) and the reducer actions."""

    def __init__(self, stored=None, on_store=None):
        self.on_store = on_store
        self.s = initial_state(stored)
        self._finish(self.s)

    # convenient read access
    def __getitem__(self, key):
        return self.s[key]

    def get(self, key, default=None):
        return self.s.get(key, default)

    # -- reducer core ----------------------------------------------------------
    def _new(self):
        return dict(self.s)

    def _finish(self, new, then_scroll=False, then_select_style=False):
        old = self.s
        for style in new["styles"]:
            if style.get("folder") and not any(f["id"] == style["folder"] for f in new["folders"]):
                style["folder"] = None
        if new["folders"] is not old.get("folders") or not new.get("initiated"):
            new["folders"] = normalize_folders(new["folders"])
        if new.get("openFolders"):
            valid = {f["id"] for f in new["folders"]}
            new["openFolders"] = [i for i in new["openFolders"] if i == "unsorted" or i in valid]
        if new.get("defaultStyleId") and not any(s["id"] == new["defaultStyleId"] for s in new["styles"]):
            new["defaultStyleId"] = None

        # Order styles: unsorted first, then folders depth-first.
        source = list(new["styles"])
        ordered = [s for s in source if not s.get("folder")]

        def append_folder_styles(parent_id):
            for folder in get_folder_children(new["folders"], parent_id):
                ordered.extend(s for s in source if s.get("folder") == folder["id"])
                append_folder_styles(folder["id"])

        append_folder_styles(None)
        new["styles"] = ordered

        new["lines"] = build_lines(new, old.get("currentStyle"))

        new["currentLine"] = new["lines"][new["currentLineIndex"]] if 0 <= (new.get("currentLineIndex") or 0) < len(new["lines"]) else None
        if not new["currentLine"] or new["currentLine"]["ignore"]:
            new_index = 0
            for line in new["lines"]:
                if not line["ignore"]:
                    new_index = line["rawIndex"]
                    break
            new["currentLine"] = new["lines"][new_index] if new_index < len(new["lines"]) else None
            new["currentLineIndex"] = new_index
        if then_select_style and new["currentLine"]:
            if new["currentLine"]["style"]:
                new["currentStyleId"] = new["currentLine"]["style"]["id"]
            elif new.get("defaultStyleId"):
                new["currentStyleId"] = new["defaultStyleId"]

        new["currentStyle"] = next((s for s in new["styles"] if s["id"] == new.get("currentStyleId")), None)
        if not new["currentStyle"]:
            new["currentStyle"] = new["styles"][0] if new["styles"] else None
            new["currentStyleId"] = new["currentStyle"]["id"] if new["currentStyle"] else None

        if not new.get("initiated"):
            folder = new["currentStyle"].get("folder") if new["currentStyle"] else None
            new["openFolders"] = [folder] if folder else ["unsorted"]
        if new["currentStyle"] and new["currentStyleId"] != old.get("currentStyleId"):
            folder = new["currentStyle"].get("folder") or "unsorted"
            if folder not in new["openFolders"]:
                new["openFolders"] = new["openFolders"] + [folder]
        new["initiated"] = True
        new["_scroll"] = then_scroll
        self.s = new
        self.store()

    def stored_data(self):
        return {k: copy.deepcopy(self.s[k]) for k in STORE_FIELDS if k in self.s}

    def store(self):
        if self.on_store:
            self.on_store(self.stored_data())

    # -- actions (same names as the reducer's action types) ----------------------
    def set_text(self, text):
        new = self._new()
        new["text"] = text
        self._finish(new)

    def set_current_line_index(self, index):
        new = self._new()
        new["currentLineIndex"] = index
        self._finish(new, then_select_style=True)

    def prev_line(self):
        new = self._new()
        if self.s["text"]:
            for i in range(self.s["currentLineIndex"] - 1, -1, -1):
                if not self.s["lines"][i]["ignore"]:
                    new["currentLineIndex"] = self.s["lines"][i]["rawIndex"]
                    break
        self._finish(new, True, True)

    def next_line(self, add=False):
        """add=True is the call after a paste: it does not leave the last line of a page."""
        new = self._new()
        if not self.s["text"] or (add and self.s["currentLine"] and self.s["currentLine"].get("last")):
            self._finish(new)
            return False
        for i in range(self.s["currentLineIndex"] + 1, len(self.s["lines"])):
            if not self.s["lines"][i]["ignore"]:
                new["currentLineIndex"] = self.s["lines"][i]["rawIndex"]
                break
        self._finish(new, True, True)
        return True

    def next_page(self):
        new = self._new()
        found = False
        if self.s["text"]:
            lines = self.s["lines"]
            for i in range(self.s["currentLineIndex"] + 1, len(lines)):
                if PAGE_RE.search(lines[i]["rawText"]):
                    for j in range(i + 1, len(lines)):
                        if not lines[j]["ignore"]:
                            new["currentLineIndex"] = lines[j]["rawIndex"]
                            found = True
                            break
                    break
        self._finish(new, found, found)
        return found

    def set_current_style_id(self, style_id):
        new = self._new()
        new["currentStyleId"] = style_id
        self._finish(new)

    def set_text_scale(self, scale):
        new = self._new()
        try:
            scale = int(scale) or None
        except (TypeError, ValueError):
            scale = None
        if scale:
            scale = max(1, min(999, scale))
        new["textScale"] = scale
        self._finish(new)

    def set_text_size_increment(self, increment):
        new = self._new()
        if increment in ("", None):
            new["textSizeIncrement"] = ""
        else:
            try:
                increment = int(increment) or 1
            except (TypeError, ValueError):
                increment = 1
            new["textSizeIncrement"] = max(1, min(99, increment))
        self._finish(new)

    def save_style(self, data, style_id=None):
        data = dict(data)
        data["prefixes"] = parse_prefixes(data.get("prefixes"))
        styles = list(self.s["styles"])
        edit_id = style_id or data.get("id")
        style = next((s for s in styles if s["id"] == edit_id), None)
        if style:
            style.update(data)
        else:
            if not data.get("id"):
                data["id"] = new_id()
            styles.append(data)
        new = self._new()
        new["styles"] = styles
        self._finish(new)

    def toggle_style_prefixes(self, style_id):
        styles = list(self.s["styles"])
        for s in styles:
            if s["id"] == style_id:
                s["prefixesDisabled"] = not s.get("prefixesDisabled")
        new = self._new()
        new["styles"] = styles
        self._finish(new)

    def delete_style(self, style_id):
        new = self._new()
        new["styles"] = [s for s in self.s["styles"] if s["id"] != style_id]
        self._finish(new)

    def duplicate_style(self, style=None):
        src = style or self.s["currentStyle"]
        new = self._new()
        if src:
            dup = copy.deepcopy(src)
            dup["id"] = new_id()
            dup["name"] = src["name"] + " copy"
            new["styles"] = self.s["styles"] + [dup]
            new["currentStyleId"] = dup["id"]
        self._finish(new)

    def set_default_style_id(self, style_id):
        new = self._new()
        new["defaultStyleId"] = style_id or None
        self._finish(new)

    def _list_option(self, value):
        if not value:
            return []
        if isinstance(value, list):
            return value
        return [p.strip() for p in re.split(r"(?:\r?\n|;)", value) if p.strip()]

    def set_ignore_line_prefixes(self, value):
        new = self._new()
        new["ignoreLinePrefixes"] = self._list_option(value)
        self._finish(new)

    def set_ignore_tags(self, value):
        new = self._new()
        new["ignoreTags"] = self._list_option(value)
        self._finish(new)

    def set_internal_padding(self, value):
        new = self._new()
        try:
            padding = 0 if value in ("", None) else int(value)
        except (TypeError, ValueError):
            padding = 0
        new["internalPadding"] = max(0, min(100, padding))
        self._finish(new)

    def set_style_size_step(self, value):
        new = self._new()
        try:
            step = float(value)
        except (TypeError, ValueError):
            step = 0.1
        new["styleSizeStep"] = step if step > 0 else 0.1
        self._finish(new)

    def set_option(self, key, value):
        """Boolean / plain options: pastePointText, autoClosePSD, autoScrollStyle,
        currentFolderTagPriority, resizeTextBoxOnCenter, direction, middleEast, showTips,
        showQuickStyleSize, interpretMarkdown, language, lastOpenedImagePath."""
        new = self._new()
        if key == "direction":
            value = value or "ltr"
        elif key == "language":
            value = value or "auto"
        elif key == "lastOpenedImagePath":
            value = value or None
        elif key == "interpretMarkdown":
            value = value is not False
        else:
            value = bool(value)
        new[key] = value
        if key == "multiBubbleMode" and not value:
            new["storedSelections"] = []
        self._finish(new)

    def set_images(self, images):
        new = self._new()
        new["images"] = list(images)
        self._finish(new)

    def set_image_work(self, path, work):
        """Remember the layered file autoClosePSD saved for the page image `path`."""
        new = self._new()
        new["images"] = [dict(image, work=work) if image.get("path") == path else image
                         for image in self.s["images"]]
        self._finish(new)

    # -- multi-bubble (context.jsx addSelection / clearSelections / removeSelection) ---------
    def add_selection(self, selection, line_index=None):
        new = self._new()
        if selection:
            entry = dict(selection, styleId=self.s["currentStyleId"], capturedAt=int(time.time() * 1000))
            if isinstance(line_index, int):
                entry["lineIndex"] = line_index
            new["storedSelections"] = list(self.s["storedSelections"]) + [entry]
        self._finish(new)

    def clear_selections(self):
        new = self._new()
        new["storedSelections"] = []
        self._finish(new)

    def remove_selection(self, index):
        new = self._new()
        if 0 <= index < len(self.s["storedSelections"]):
            new["storedSelections"] = [s for i, s in enumerate(self.s["storedSelections"]) if i != index]
        self._finish(new)

    # -- folders ----------------------------------------------------------------
    def save_folder(self, data, folder_id=None):
        data = dict(data)
        edit_id = folder_id or data.get("id") or new_id()
        style_ids = data.pop("styleIds", None)
        styles = list(self.s["styles"])
        if style_ids is not None:
            for s in styles:
                if s.get("folder") == edit_id and s["id"] not in style_ids:
                    s["folder"] = None
            for sid in style_ids:
                for s in styles:
                    if s["id"] == sid:
                        s["folder"] = edit_id
        folders = [dict(f) for f in self.s["folders"]]
        data["id"] = edit_id
        data["parentId"] = data.get("parentId") or None
        if data["parentId"] and not any(f["id"] == data["parentId"] for f in folders):
            data["parentId"] = None
        siblings = [f for f in folders if (f.get("parentId") or None) == data["parentId"] and f["id"] != edit_id]
        folder = next((f for f in folders if f["id"] == edit_id), None)
        order = data.get("order") if isinstance(data.get("order"), (int, float)) else len(siblings)
        if folder:
            folder.update(data)
            folder["order"] = order
        else:
            folders.append(dict(data, order=order))
        new = self._new()
        new["styles"] = styles
        new["folders"] = normalize_folders(folders)
        existed = any(f["id"] == edit_id for f in self.s["folders"])
        if not existed:
            to_open = [data["parentId"], edit_id] if data["parentId"] else [edit_id]
            new["openFolders"] = list(dict.fromkeys(self.s["openFolders"] + to_open))
        self._finish(new)
        return edit_id

    def delete_folder(self, folder_id, permanent=False):
        if not folder_id:
            return
        remove = [folder_id] + collect_descendant_folder_ids(self.s["folders"], folder_id)
        new = self._new()
        new["folders"] = normalize_folders([dict(f) for f in self.s["folders"] if f["id"] not in remove])
        if permanent:
            new["styles"] = [s for s in self.s["styles"] if s.get("folder") not in remove]
        else:
            new["styles"] = [dict(s, folder=None) if s.get("folder") in remove else s for s in self.s["styles"]]
        new["openFolders"] = [i for i in self.s["openFolders"] if i == "unsorted" or i not in remove]
        self._finish(new)

    def toggle_folder(self, folder_id):
        folder_id = folder_id or "unsorted"
        opened = list(self.s["openFolders"])
        if folder_id in opened:
            opened.remove(folder_id)
        else:
            opened.append(folder_id)
        new = self._new()
        new["openFolders"] = opened
        self._finish(new)

    def duplicate_folder(self, folder_id):
        """duplicateFolder: copy a folder, its subfolders and their styles (" copy" names)."""
        original = next((f for f in self.s["folders"] if f["id"] == folder_id), None)
        if not original:
            return None
        folders = [dict(f) for f in self.s["folders"]]
        styles = [dict(st) for st in self.s["styles"]]
        created = []

        def clone(folder, parent_id):
            siblings = len([f for f in folders if (f.get("parentId") or None) == (parent_id or None)])
            new_folder = dict(folder, id=new_id(), name=folder.get("name", "") + " copy",
                              parentId=parent_id or None, order=siblings)
            new_folder.pop("children", None)
            folders.append(new_folder)
            created.append(new_folder["id"])
            for st in self.s["styles"]:
                if st.get("folder") == folder["id"]:
                    styles.append(dict(copy.deepcopy(st), id=new_id(), name=st["name"] + " copy",
                                       folder=new_folder["id"]))
            for child in self.s["folders"]:
                if (child.get("parentId") or None) == folder["id"]:
                    clone(child, new_folder["id"])
        clone(original, original.get("parentId"))
        new = self._new()
        new["folders"] = normalize_folders(folders)
        new["styles"] = styles
        new["openFolders"] = list(dict.fromkeys(self.s["openFolders"] + created))
        self._finish(new)
        return created[0]

    def reorder_folders(self, parent_id, order):
        """reorderFolders: `order` = ids of the children of parent_id in their new order."""
        parent_id = parent_id or None
        positions = {fid: i for i, fid in enumerate(order or [])}
        folders = []
        for f in self.s["folders"]:
            f = dict(f)
            if (f.get("parentId") or None) == parent_id and f["id"] in positions:
                f["order"] = positions[f["id"]]
            folders.append(f)
        new = self._new()
        new["folders"] = normalize_folders(folders)
        self._finish(new)

    def move_folder(self, folder_id, delta):
        """Move a folder up (-1) or down (+1) among its siblings (the panel's drag and drop)."""
        folder = next((f for f in self.s["folders"] if f["id"] == folder_id), None)
        if not folder:
            return
        siblings = [f["id"] for f in get_folder_children(self.s["folders"], folder.get("parentId"))]
        i = siblings.index(folder_id)
        j = max(0, min(len(siblings) - 1, i + delta))
        if i != j:
            siblings.insert(j, siblings.pop(i))
            self.reorder_folders(folder.get("parentId"), siblings)

    def set_styles(self, styles):
        new = self._new()
        new["styles"] = list(styles or [])
        self._finish(new)

    def move_style(self, style_id, delta):
        """Move a style up/down inside its folder (sortFolderStyles of stylesBlock.jsx)."""
        style = next((st for st in self.s["styles"] if st["id"] == style_id), None)
        if not style:
            return
        folder = style.get("folder") or None
        same = [st for st in self.s["styles"] if (st.get("folder") or None) == folder]
        i = same.index(style)
        j = max(0, min(len(same) - 1, i + delta))
        if i == j:
            return
        same.insert(j, same.pop(i))
        others = [st for st in self.s["styles"] if (st.get("folder") or None) != folder]
        self.set_styles(others + same)

    def set_library(self, folders, styles, open_ids=()):
        """Replace folders and styles at once (folder/library imports)."""
        new = self._new()
        new["folders"] = normalize_folders(folders)
        new["styles"] = list(styles)
        new["openFolders"] = list(dict.fromkeys(list(self.s["openFolders"]) + list(open_ids)))
        self._finish(new)

    def import_needs_confirm(self, data):
        """True when importing `data` would drop local styles that are missing from it or newer
        (the reducer then asks settingsImportReplace)."""
        imported = {st.get("id"): st for st in data.get("styles") or []}
        if "styles" not in data:
            return False
        for style in self.s["styles"]:
            other = imported.get(style["id"])
            if (other is None or (style.get("edited") and not other.get("edited"))
                    or (style.get("edited") and other.get("edited") and style["edited"] > other["edited"])):
                return True
        return False

    def import_data(self, data, keep=False):
        """The reducer's "import": copy known fields; styles are merged by id and edit date.
        keep = answer to settingsImportReplace (keep local styles missing from the import or
        edited later)."""
        known = initial_state()
        new = self._new()
        for field, value in data.items():
            if field not in known:
                continue
            if field == "styles" and self.s["styles"]:
                result = []
                imported = {st.get("id"): st for st in value or []}
                for style in self.s["styles"]:
                    other = imported.get(style["id"])
                    if (other is None or (style.get("edited") and not other.get("edited"))
                            or (style.get("edited") and other.get("edited") and style["edited"] > other["edited"])):
                        if keep:
                            result.append(style)
                for style in value or []:
                    if not keep:
                        result.append(style)
                    else:
                        old = next((st for st in self.s["styles"] if st["id"] == style.get("id")), None)
                        if not (old and old.get("edited")) or (style.get("edited") and style["edited"] >= old["edited"]):
                            result.append(style)
                new["styles"] = copy.deepcopy(result)
            else:
                new[field] = copy.deepcopy(value)
        if "shortcut" in data:
            new["shortcut"] = dict(DEFAULT_SHORTCUT, **(data.get("shortcut") or {}))
        new["initiated"] = False  # like the panel reload after an import
        self._finish(new)

    # -- helpers for the host ------------------------------------------------------
    def page_image_for_line(self, line_index=None):
        """Image of the page that contains the line (textBlock.jsx page tracking)."""
        images = self.s.get("images") or []
        if not images:
            return None
        if line_index is None:
            line_index = self.s["currentLineIndex"]
        page_index = 0
        current_page = 0
        for line in self.s["lines"]:
            m = PAGE_NUM_RE.search(line["rawText"])
            if m and 0 < int(m.group(1)) <= len(images):
                current_page = int(m.group(1)) - 1
            if line["rawIndex"] == line_index:
                page_index = current_page
                break
        return images[page_index] if page_index < len(images) else None


def build_lines(state, current_style):
    """Parse the script into lines (the tail of context.jsx's reducer)."""
    style_prefixes, folder_prefixes, folder_only, unsorted = [], [], [], []
    current_folder = current_style.get("folder") if current_style else None
    for style in state["styles"]:
        if style.get("prefixesDisabled"):
            continue
        folder = style.get("folder") or None
        for prefix in style.get("prefixes") or []:
            data = (prefix, style, folder)
            style_prefixes.append(data)
            (folder_only if folder else unsorted).append(data)
            if folder == current_folder:
                folder_prefixes.append(data)

    def first_match(entries, raw):
        return next((e for e in entries if raw.startswith(e[0])), None)

    lines = []
    counter = 0
    last = []
    previous_style = None
    raw_lines = state["text"].split("\n") if state.get("text") else []
    ignore_prefixes = state.get("ignoreLinePrefixes") or []
    ignore_tags = state.get("ignoreTags") or []
    for raw_index, raw in enumerate(raw_lines):
        ignore_prefix = next((p for p in ignore_prefixes if raw.startswith(p)), "")
        if state.get("currentFolderTagPriority") is not False:
            match = first_match(folder_prefixes, raw)
        else:
            match = first_match(unsorted, raw) or first_match(folder_only, raw)
        match = match or first_match(style_prefixes, raw)
        style_prefix = ""
        style = None
        if raw.startswith("//"):
            style_prefix = "//:" if raw.startswith("//:") else "//"
            style = previous_style
        elif match:
            style_prefix = match[0]
            style = match[1]
        # String.replace with a string pattern replaces the first occurrence only.
        text = raw.replace(ignore_prefix, "", 1) if ignore_prefix else raw
        text = text.replace(style_prefix, "", 1) if style_prefix else text
        for tag in ignore_tags:
            if tag:
                text = "".join(text.split(tag))
        text = text.strip()
        is_page = bool(PAGE_RE.search(raw))
        ignore = bool(ignore_prefix) or not text or is_page
        if is_page and state.get("images"):
            last.append(counter)
        index = 0 if ignore else counter + 1
        if not ignore:
            counter += 1
        line = {"rawText": raw, "rawIndex": raw_index, "ignorePrefix": ignore_prefix,
                "stylePrefix": style_prefix, "style": style, "ignore": ignore, "index": index,
                "text": text, "last": False}
        if not ignore and style:
            previous_style = style
        lines.append(line)
    for idx in last:
        found = next((l for l in lines if l["index"] == idx), None)
        if found:
            found["last"] = True
    return lines
