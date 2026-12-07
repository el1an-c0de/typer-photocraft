"""Application controller: state + storage + PhotoCraft host, without any GTK code.

It plays the part of TypeR 2.5.0's previewBlock.jsx / hotkeys.jsx handlers. Host calls run on a
single worker thread (PhotoCraft answers once per frame, ~40 ms per round trip, so the UI must
not wait for them); results come back through `schedule`, which the GTK app sets to
GLib.idle_add so that state changes always happen on the UI thread.
"""
import copy
import logging
import queue
import threading

from .core import library, markdown, pages, styles
from .core.i18n import Locale
from .core.state import TyperState
from .core.storage import Storage
from .host.adapter import PhotoCraftHost
from .host.client import ControlError, NotConnected

log = logging.getLogger("typer.controller")

# host error code -> locale key. utils.js shows errorNoSelection for any other paste error and
# errorNoTextLayer for any other apply/align/size error ("fallback" below).
_ERROR_KEYS = {
    "smallSelection": "errorSmallSelection",
    "noSelection": "errorNoSelection",
    "doc": "errorNoDocument",
    "layer": "errorNoTextLayer",
    "invalidSelection": "errorNoSelection",
    "root": "errorPageOutsideRoot",
}


class Controller:
    def __init__(self, host=None, storage=None, schedule=None):
        self.storage = storage or Storage()
        self.host = host or PhotoCraftHost()
        self.schedule = schedule or (lambda fn, *a: fn(*a))
        self.state = TyperState(self.storage.read(), on_store=self._store)
        self.locale = Locale(self.state["language"])
        self.listeners = []       # fn(kind) with kind in "state", "status", "message", "busy"
        self.connected = None     # None = unknown, True, False
        self.status_text = ""
        self.message = None       # (level, text) of the last notice for the user
        self.busy = False
        self.fonts = None         # sorted family names, once loaded
        self.missing_fonts = set()  # style ids whose font is not installed
        self._last_opened_path = None   # textBlock.jsx lastOpenedPath (a ref: not persisted)
        self._typer_opened = None       # host.js lastOpenedDocId: the page autoClosePSD may close
        self._last_bounds_key = None    # host.js selectionMonitor.lastBoundsKey
        self._polling = False
        self._no_channel_told = False
        self.portal_shortcuts = None    # typer_pc.shortcuts.GlobalShortcuts, set by the app
        self.shortcuts_status = ""
        self._jobs = queue.Queue()
        threading.Thread(target=self._worker, name="typer-host", daemon=True).start()

    # -- plumbing ------------------------------------------------------------------
    def _store(self, data):
        try:
            self.storage.write(data)
        except OSError as e:
            log.error("could not save the state: %s", e)

    def _emit(self, kind):
        for fn in list(self.listeners):
            try:
                fn(kind)
            except Exception:  # a broken listener must not break the others
                log.exception("listener failed")

    def notify(self, level, text):
        self.message = (level, text)
        self._emit("message")

    def t(self, key):
        return self.locale[key]

    def _worker(self):
        while True:
            fn, done = self._jobs.get()
            try:
                result, error = fn(), None
            except (NotConnected, ControlError) as e:
                result, error = None, e
            except Exception as e:  # keep the worker alive whatever happens
                log.exception("host job failed")
                result, error = None, e
            self.schedule(self._finish_job, done, result, error)

    def _finish_job(self, done, result, error):
        if isinstance(error, NotConnected):
            self._set_connected(False, self.t("errorPhotoCraftNoChannel") if error.no_channel else str(error))
        elif error is None:
            self._set_connected(True, "")
        if done:
            done(result, error)
        return False  # one-shot for GLib.idle_add

    def submit(self, fn, done=None):
        self._jobs.put((fn, done))

    def _set_connected(self, value, text):
        if value != self.connected or text != self.status_text:
            self.connected, self.status_text = value, text
            self._emit("status")
            if value and self.fonts is None:
                self.load_fonts()
            if value:
                self.sync_page()

    def _set_busy(self, value):
        self.busy = value
        self._emit("busy")

    # -- connection & fonts ------------------------------------------------------------
    def check_connection(self):
        def job():
            reason = self.host.check()
            if reason:
                running = getattr(self.host, "photocraft_running", lambda: False)()
                raise NotConnected(reason, no_channel=running)

        def done(_result, error):
            # PhotoCraft open without the control channel: say what to do, once per state.
            no_channel = bool(getattr(error, "no_channel", False))
            if no_channel and not self._no_channel_told:
                self.notify("error", self.t("errorPhotoCraftNoChannel"))
            self._no_channel_told = no_channel
        self.submit(job, done)

    def load_fonts(self):
        def job():
            return self.host.font_families()

        def done(families, error):
            if error is None:
                self.fonts = families
                self.check_style_fonts()
                self._emit("fonts")
        self.submit(job, done)

    def check_style_fonts(self):
        """Mark the styles whose font PhotoCraft does not have (TypeR's ⚠)."""
        snapshot = copy.deepcopy(self.state["styles"])

        def job():
            self.host.forget_fonts()
            return {s["id"] for s in snapshot if not self.host.font_available(s)}

        def done(missing, error):
            if error is None:
                self.missing_fonts = missing
                self._emit("state")
        self.submit(job, done)

    def font_faces(self, family, callback):
        """callback(list of {"postscriptName", "style", ...}) on the UI thread."""
        def job():
            return self.host.font_faces(family)
        self.submit(job, lambda faces, error: callback(faces or []))

    # -- state actions (UI thread) -------------------------------------------------------
    def changed(self):
        self._emit("state")

    def act(self, name, *args, **kwargs):
        """Run a TyperState action and tell the listeners."""
        result = getattr(self.state, name)(*args, **kwargs)
        self._emit("state")
        if name == "set_option" and args and args[0] == "multiBubbleMode" and not args[1]:
            self._last_bounds_key = None  # stopSelectionMonitoring
        self.sync_page()
        return result

    def next_line(self):
        self.act("next_line")

    def prev_line(self):
        self.act("prev_line")

    def save_style(self, data, style_id=None):
        self.act("save_style", data, style_id)
        self.check_style_fonts()

    def set_language(self, code):
        self.locale.load(code)
        self._emit("language")

    def import_state(self, data, keep):
        """The reducer's "import" (settings, saved state or full storage file)."""
        self.state.import_data(data, keep)
        if "language" in data:
            self.locale.load(self.state["language"])
            self._emit("language")
        self._emit("state")
        self.check_style_fonts()

    # -- settings of this port that TypeR does not have (kept apart from its storeFields) ---
    def option(self, key, default=None):
        value = (self.storage.read("photocraft") or {}).get(key)
        return default if value is None else value

    def set_port_option(self, key, value):
        data = dict(self.storage.read("photocraft") or {})
        data[key] = value
        self.storage.write({"photocraft": data})

    # -- saved states (settings.jsx "States") ------------------------------------------------
    def saved_states(self):
        states = self.storage.read("states")
        return states if isinstance(states, dict) else {}

    def save_state(self, name):
        """saveCurrentState. Returns False when the name is empty."""
        name = (name or "").strip()
        if not name:
            self.notify("error", self.t("settingsStateNameRequired"))
            return False
        states = self.saved_states()
        states[name] = library.state_snapshot(self.state)
        self.storage.write({"states": states})
        return True

    def load_state(self, name):
        """loadSelectedState: the reducer's import, then open the snapshot's image."""
        data = self.saved_states().get((name or "").strip())
        if not data:
            self.notify("error", self.t("settingsNoStateSelected"))
            return False
        self.state.import_data(data)
        self._emit("state")
        self._last_opened_path = None  # openFile(data.lastOpenedImagePath, ...)
        self.sync_page()
        self.notify("info", self.t("settingsStateLoaded"))
        return True

    def delete_states(self, names):
        states = self.saved_states()
        for name in names:
            states.pop(name, None)
        self.storage.write({"states": states})

    def reset_storage(self):
        """settingsResetStorage: delete the storage file and start from the defaults."""
        if not self.storage.delete():
            return False
        self.state = TyperState(None, on_store=self._store)
        self.locale.load(self.state["language"])
        self.missing_fonts = set()
        self._emit("language")
        self._emit("state")
        return True

    def _scaled(self, style):
        """hotkeys.jsx: the style is scaled by textScale (size, and leading unless auto)."""
        if style and self.state["textScale"]:
            return styles.scaled_style(style, self.state["textScale"])
        return style

    # -- operations on PhotoCraft --------------------------------------------------------
    def _host_op(self, job, on_ok=None, fallback="errorNoTextLayer"):
        """Run `job` (returns (error_code, info, *extra)) on the worker; report errors like
        TypeR's alerts and call on_ok(result) on success. Repeats are ignored while busy
        (checkRepeatTime)."""
        if self.busy:
            return
        line_index = self.state["currentLineIndex"]

        def done(result, error):
            self._set_busy(False)
            if error is not None:
                self.notify("error", self.error_text(error))
                return
            if result[0]:
                key = _ERROR_KEYS.get(result[0], fallback)
                self.notify("error", self.t(key) if key else result[0])
                return
            self.message = None
            if on_ok:
                on_ok(result, line_index)
        self._set_busy(True)
        self.submit(job, done)

    def _advance(self, line_index):
        """nextLine(add) after a successful paste/apply, unless the user changed line meanwhile."""
        if self.state["currentLineIndex"] == line_index:
            self.act("next_line", add=True)
        else:
            self._emit("state")

    def _line_payload(self, line=None):
        line = line or self.state["currentLine"] or {"text": ""}
        text = line.get("text") or ""
        rich_text, runs = markdown.build_rich_text_payload(text, self.state["interpretMarkdown"])
        return text, rich_text, runs

    def _direction(self):
        return self.state["direction"] if self.state["direction"] == "rtl" else None

    def _current_style_scaled(self):
        style = self._scaled(self.state["currentStyle"])
        return copy.deepcopy(style) if style else None

    def _multi_ready(self):
        return bool(self.state["multiBubbleMode"] and self.state["storedSelections"])

    # previewBlock.jsx createLayer
    def paste(self):
        if self._multi_ready():
            self.paste_stored()
            return
        text, rich_text, runs = self._line_payload()
        if not text:
            self.notify("error", self.t("errorNoText"))
            return
        style = self._current_style_scaled() or {
            "textProps": styles.get_default_text_props(), "stroke": styles.get_default_stroke()}
        point_text = bool(self.state["pastePointText"])
        padding = self.state["internalPadding"] or 0
        direction = self._direction()

        def job():
            font_ok = self.host.font_available(style)
            err, info = self.host.create_text_layer_in_selection(
                rich_text, style, point_text=point_text, padding=padding, direction=direction, rich_runs=runs)
            return err, info, font_ok

        def ok(result, line_index):
            if not result[2]:
                self.notify("warning", self.t("warningMissingFont") % styles.font_label(style))
            self._advance(line_index)
        self._host_op(job, ok, fallback=None)

    # previewBlock.jsx insertStyledText / hotkeys "apply": current line + style on the layers
    def apply(self):
        if self._multi_ready():  # insertStyledText uses createLayer in multi-bubble mode
            self.paste_stored()
            return
        text, rich_text, runs = self._line_payload()
        style = self._current_style_scaled()
        if not text and not style:
            self.notify("error", self.t("errorNoTextNoStyle"))
            return
        direction = self._direction()
        self._host_op(lambda: self.host.set_active_layer_text(rich_text, style, direction, runs),
                      lambda _r, i: self._advance(i))

    # hotkeys "insertText" / textBlock.jsx line arrow: only the text, the layer keeps its style
    def insert_text(self, line_index=None):
        line = None
        if line_index is not None:
            line = next((l for l in self.state["lines"] if l["rawIndex"] == line_index), None)
        text, rich_text, runs = self._line_payload(line)
        if not text:
            self.notify("error", self.t("errorNoTextNoStyle"))
            return
        direction = self._direction()
        if line_index is not None:
            # textBlock.jsx moves on at once, whatever the result
            self.submit(lambda: self.host.set_active_layer_text(rich_text, None, direction, runs),
                        lambda result, error: self._report(result, error))
            self.act("next_line", add=True)
            return
        self._host_op(lambda: self.host.set_active_layer_text(rich_text, None, direction, runs),
                      lambda _r, i: self._advance(i))

    def _report(self, result, error):
        if error is not None:
            self.notify("error", self.error_text(error))
        elif result and result[0]:
            self.notify("error", self.t(_ERROR_KEYS.get(result[0], "errorNoTextLayer")))

    # stylesBlock.jsx insertStyle: a style on the layers, text kept (not scaled by textScale);
    # keep_size = Ctrl+click: the layer keeps its size
    def apply_style(self, style_id, keep_size=False):
        style = next((s for s in self.state["styles"] if s["id"] == style_id), None)
        if not style:
            return
        style = copy.deepcopy(style)
        if keep_size:
            styles.text_style(style).pop("size", None)
        direction = self._direction()
        self._host_op(lambda: self.host.set_active_layer_text(None, style, direction))

    # -- multi-bubble ------------------------------------------------------------------
    def paste_stored(self):
        """createLayer, multi-bubble branch: one line per stored selection, one history step.
        The lines were already advanced while capturing; success clears the selections."""
        plan = pages.plan_stored_selections(self.state)
        if not plan:
            self.notify("error", self.t("errorNoText"))
            return
        items = []
        for (line, style), selection in zip(plan, self.state["storedSelections"]):
            _text, rich_text, runs = self._line_payload(line)
            items.append((rich_text, style or {"textProps": styles.get_default_text_props(),
                                               "stroke": styles.get_default_stroke()},
                          runs, dict(selection)))
        point_text = bool(self.state["pastePointText"])
        padding = self.state["internalPadding"] or 0
        direction = self._direction()
        self._host_op(lambda: self.host.create_text_layers_in_stored_selections(
            items, point_text=point_text, padding=padding, direction=direction),
            lambda _r, _i: self.act("clear_selections"), fallback="errorNoSelection")

    def _add_selection_and_advance(self, bounds):
        self.state.add_selection(bounds, self.state["currentLineIndex"])
        if self.state["multiBubbleMode"]:
            self.act("next_line", add=True)
        else:
            self._emit("state")

    def capture_selection(self):
        """previewBlock.jsx addCurrentSelection (the + button)."""
        def done(result, error):
            if error is None and result and not result[0]:
                self._last_bounds_key = _bounds_key(result[1])
                self._add_selection_and_advance(result[1])
            elif error is None and result:
                self.notify("error", self.t(_ERROR_KEYS.get(result[0], "errorNoSelection")))
        self.submit(self.host.current_selection, done)

    def poll_selection(self):
        """checkForSelectionChange, called every 200 ms by the app while multi-bubble mode is on.
        A new selection (not already stored) is stored and the next line becomes current."""
        if not self.state["multiBubbleMode"] or self.busy or self._polling or not self.connected:
            return

        def done(result, error):
            self._polling = False
            if error is not None or not result or result[0] or self.busy:
                return
            bounds = result[1]
            key = _bounds_key(bounds)
            if key == self._last_bounds_key:
                return
            self._last_bounds_key = key
            stored = {pages.selection_hash(s) for s in self.state["storedSelections"]}
            if self.state["multiBubbleMode"] and pages.selection_hash(bounds) not in stored:
                self._add_selection_and_advance(bounds)
        self._polling = True
        self.submit(self.host.current_selection, done)

    def remove_last_selection(self):
        n = len(self.state["storedSelections"])
        if n:
            self.act("remove_selection", n - 1)

    def toggle_multi_bubble(self):
        self.act("set_option", "multiBubbleMode", not self.state["multiBubbleMode"])

    # -- pages ------------------------------------------------------------------------
    def next_page(self):
        self.act("next_page")

    def set_images(self, paths):
        """hiddenFileInput.jsx: the chapter's images (an empty list unlinks them)."""
        self.act("set_images", pages.images_from_paths(paths))

    def sync_page(self):
        """textBlock.jsx effect: open the image of the current line's page when it changes."""
        image = self.state.page_image_for_line()
        if not image or self.connected is False:
            return
        path = pages.open_path(image)
        if not path or path == self._last_opened_path:
            return
        self._last_opened_path = path
        self.act_quiet_last_opened(image.get("path"))
        auto_close = bool(self.state["autoClosePSD"])
        close_path = self._typer_opened if auto_close else None
        close_image = None
        if close_path:
            close_image = next((i for i in self.state["images"]
                                if close_path in (i.get("path"), i.get("work"))), None)
        save_to = pages.work_path(close_image) if close_image else close_path

        def job():
            return self.host.open_page(path, close_path=close_path, save_to=save_to)

        def done(result, error):
            if error is not None:
                self.notify("error", self.error_text(error))
                return
            err, info = result
            if info.get("saved") and close_image and info["saved"] != close_image.get("path"):
                self.state.set_image_work(close_image["path"], info["saved"])
                self._emit("state")
            if info.get("closeError"):
                self.notify("warning", self.t("warningPageNotSaved") % info["closeError"])
            if err:
                key = _ERROR_KEYS.get(err)
                self.notify("error", (self.t(key) % path) if key else self.t("errorOpenPage") % err)
                return
            self._typer_opened = info.get("path") if auto_close else None
        self.submit(job, done)

    def act_quiet_last_opened(self, path):
        """setLastOpenedImagePath without re-running sync_page."""
        self.state.set_option("lastOpenedImagePath", path)

    # previewBlock.jsx Align button / hotkeys "center"
    def center(self):
        resize = bool(self.state["resizeTextBoxOnCenter"])
        padding = self.state["internalPadding"] or 0
        self._host_op(lambda: self.host.align_text_layer_to_selection(resize, padding))

    # previewBlock.jsx -/+ buttons / hotkeys "increase"/"decrease"
    def change_size(self, direction):
        step = self.state["textSizeIncrement"] or 1
        self._host_op(lambda: self.host.change_active_layer_text_size(direction * step))

    def error_text(self, error):
        if isinstance(error, NotConnected):
            if getattr(error, "no_channel", False):
                return self.t("errorPhotoCraftNoChannel")
            return self.t("errorNotConnected") + "\n" + str(error)
        return "%s: %s" % (self.t("errorTitle"), error)


def _bounds_key(bounds):
    """host.js _selectionBoundsKey (= utils.js getSelectionBoundsHash)."""
    return pages.selection_hash(bounds)
