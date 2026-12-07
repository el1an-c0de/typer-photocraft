"""Pages (chapter images) and multi-bubble helpers.

Ports TypeR 2.5.0's app_src/components/hiddenFileInput/hiddenFileInput.jsx (image list),
previewBlock.jsx / hotkeys.jsx (multi-bubble plan) and utils.js getSelectionBoundsHash.
"""
import copy
import os
import re

from . import styles as styles_mod

# hiddenFileInput.jsx accepts .psd,.png,.jpg,.jpeg; PhotoCraft also opens its own and PSB files.
ALLOWED_EXTENSIONS = (".psd", ".png", ".jpg", ".jpeg", ".psb", ".pcraft")
# Formats that keep layers: autoClosePSD saves them in place (Photoshop's SaveOptions.SAVECHANGES).
LAYERED_EXTENSIONS = (".psd", ".psb", ".pcraft")


def _natural_key(text):
    """localeCompare(..., {numeric: true, sensitivity: "base"})."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part.casefold())
            for part in re.split(r"(\d+)", text) if part]


def images_from_paths(paths):
    """hiddenFileInput.jsx onChange: [{name, baseName, path}] sorted naturally by base name."""
    images = []
    for path in paths:
        name = os.path.basename(path)
        if os.path.splitext(name)[1].lower() not in ALLOWED_EXTENSIONS:
            continue
        images.append({"name": name, "baseName": os.path.splitext(name)[0], "path": path})
    images.sort(key=lambda image: _natural_key(image["baseName"]))
    return images


def work_path(image):
    """File that holds the typeset page: the image itself when it keeps layers, otherwise a
    PSD next to it (PhotoCraft cannot write text layers to PNG/JPEG)."""
    path = image.get("path") or ""
    base, ext = os.path.splitext(path)
    if ext.lower() in LAYERED_EXTENSIONS:
        return path
    return base + ".psd"


def open_path(image):
    """What to open for a page: the PSD saved by autoClosePSD if there is one."""
    work = image.get("work")
    if work and os.path.exists(work):
        return work
    return image.get("path")


def selection_hash(selection):
    """utils.js getSelectionBoundsHash."""
    if not selection:
        return None
    return "%s_%s_%s_%s" % (_num(selection.get("xMid")), _num(selection.get("yMid")),
                            _num(selection.get("width")), _num(selection.get("height")))


def _num(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def plan_stored_selections(state):
    """previewBlock.jsx createLayer (multi-bubble branch): [(line, style)] for each stored
    selection, in capture order, stopping when the script runs out. Styles are scaled by
    textScale like the single paste."""
    lines = state["lines"] or []
    fallback = [state["currentLineIndex"]]

    def resolve_line(selection):
        index = selection.get("lineIndex")
        if isinstance(index, int) and 0 <= index < len(lines):
            line = lines[index]
            if not line["ignore"]:
                fallback[0] = max(fallback[0], index + 1)
                return line
        while fallback[0] < len(lines):
            candidate = lines[fallback[0]]
            fallback[0] += 1
            if candidate and not candidate["ignore"]:
                return candidate
        return None

    def resolve_style(line, selection):
        if line.get("style"):
            return line["style"]
        if selection.get("styleId"):
            stored = next((s for s in state["styles"] if s["id"] == selection["styleId"]), None)
            if stored:
                return stored
        return state["currentStyle"]

    plan = []
    for selection in state["storedSelections"] or []:
        line = resolve_line(selection)
        if not line:
            break
        style = resolve_style(line, selection)
        if style and state["textScale"]:
            style = styles_mod.scaled_style(style, state["textScale"])
        plan.append((line, copy.deepcopy(style) if style else None))
    return plan
