"""Import/export of style libraries in TypeR 2.5.0's JSON formats.

Ports app_src/components/modal/export.jsx (exportData), stylesBlock.jsx (exportFolder) and
settings.jsx (importSettings). Three shapes exist:

- folder:  {"name", "exportedStyles": [{name, textProps, prefixes, prefixColor, stroke}]}
- library: {"folders", "styles", "version", "exported"} (no settings keys)
- state:   a library with settings, or a whole storage file -> the reducer's "import"
"""
import datetime
import json
import time

from .state import get_folder_children, normalize_folders
from .styles import new_id

# export.jsx: settings written when "include settings" is checked
SETTINGS_KEYS = ("ignoreLinePrefixes", "ignoreTags", "defaultStyleId", "language", "autoClosePSD",
                 "autoScrollStyle", "currentFolderTagPriority")
# settings.jsx: any of these (truthy) makes a {folders, styles} file a "state" import
_STATE_MARKERS = SETTINGS_KEYS + ("textItemKind",)


def _now_ms():
    return int(time.time() * 1000)


def _js_date():
    """JSON.stringify(new Date()): 2026-12-05T17:11:00.123Z"""
    now = datetime.datetime.now(datetime.timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (now.microsecond // 1000)


def _exported_style(style):
    return {"name": style.get("name"), "textProps": style.get("textProps"), "prefixes": style.get("prefixes"),
            "prefixColor": style.get("prefixColor"), "stroke": style.get("stroke")}


# -- export ------------------------------------------------------------------------

def export_folder(state, folder_id, name=None):
    """stylesBlock.jsx exportFolder. folder_id None = the "Unsorted" pseudo-folder."""
    if folder_id:
        folder = next((f for f in state["folders"] if f["id"] == folder_id), {})
        name = folder.get("name", name or "")
        styles = [s for s in state["styles"] if s.get("folder") == folder_id]
    else:
        styles = [s for s in state["styles"] if not s.get("folder")]
    return {"name": name or "", "exportedStyles": [_exported_style(s) for s in styles]}


def export_library(state, folder_ids, with_settings, version):
    """export.jsx exportData: the chosen folders, their styles and optionally the settings."""
    selected = set(folder_ids or [])
    data = {
        "folders": [f for f in state["folders"] if f["id"] in selected],
        "styles": [s for s in state["styles"] if s.get("folder") in selected],
        "version": version,
        "exported": _js_date(),
    }
    if with_settings:
        for key in SETTINGS_KEYS:
            data[key] = state.get(key)
    return data


def folder_tree(folders, parent_id=None, depth=0):
    """[(folder, depth)] depth-first in display order (buildFolderTree + flatten)."""
    out = []
    for folder in get_folder_children(folders, parent_id):
        out.append((folder, depth))
        out.extend(folder_tree(folders, folder["id"], depth + 1))
    return out


def dumps(data):
    return json.dumps(data, ensure_ascii=False)


# -- import ------------------------------------------------------------------------

def kind_of(data):
    """"folder", "library" or "state" (settings.jsx importSettings), or None if unusable."""
    if not isinstance(data, dict):
        return None
    if data.get("exportedStyles"):
        return "folder"
    if data.get("folders") and data.get("styles") and not any(data.get(k) for k in _STATE_MARKERS):
        return "library"
    return "state"


def merge_folder(folders, styles, data):
    """Add an exported folder as a new top-level folder. Returns (folders, styles, new folder id)."""
    folder_id = new_id(6)
    folders = list(folders) + [{"id": folder_id, "name": data.get("name"), "parentId": None,
                                "order": len([f for f in folders if not f.get("parentId")])}]
    styles = list(styles)
    for style in data.get("exportedStyles") or []:
        styles.append({
            "name": style.get("name"), "folder": folder_id, "textProps": style.get("textProps"),
            "prefixes": style.get("prefixes") or [], "prefixColor": style.get("prefixColor"),
            "stroke": style.get("stroke"), "id": new_id(6), "edited": _now_ms(),
        })
    return normalize_folders(folders), styles, folder_id


def merge_library(folders, styles, data):
    """Add a {folders, styles} export with fresh ids. Returns (folders, styles, folder count)."""
    id_map = {f["id"]: new_id(6) for f in data.get("folders") or [] if f.get("id")}
    folders = list(folders)
    count = 0
    for folder in data.get("folders") or []:
        if not folder.get("id"):
            continue
        parent = id_map.get(folder.get("parentId")) if folder.get("parentId") else None
        order = folder.get("order")
        if not isinstance(order, (int, float)):
            order = len([f for f in folders if (f.get("parentId") or None) == parent])
        folders.append({"id": id_map[folder["id"]], "name": folder.get("name"), "parentId": parent, "order": order})
        count += 1
    styles = list(styles)
    for style in data.get("styles") or []:
        styles.append({
            "id": new_id(6), "name": style.get("name"),
            "folder": id_map.get(style.get("folder")) if style.get("folder") else None,
            "textProps": style.get("textProps"), "prefixes": style.get("prefixes") or [],
            "prefixColor": style.get("prefixColor"), "stroke": style.get("stroke"), "edited": _now_ms(),
        })
    return normalize_folders(folders), styles, count


# -- saved states (settings.jsx saveCurrentState / loadSelectedState) -------------------

def state_snapshot(state):
    """A named working snapshot: script, images, position and style."""
    return {
        "text": state["text"],
        "images": state["images"],
        "currentLineIndex": state["currentLineIndex"],
        "currentStyleId": state["currentStyleId"],
        "lastOpenedImagePath": state.get("lastOpenedImagePath") or None,
        "savedAt": _now_ms(),
        "version": 1,
    }
