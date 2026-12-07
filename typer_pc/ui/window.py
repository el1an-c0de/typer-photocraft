"""Main window: TypeR 2.5.0's three blocks (preview, text, styles), compact.

Widgets are never rebuilt inside their own signal handlers: every refresh is deferred with
GLib.idle_add, and lists are only rebuilt when what they show has changed.
"""
import copy
import re

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from .. import APP_TITLE  # noqa: E402
from ..core import library, markdown, pages, styles  # noqa: E402
from ..core.state import PAGE_NUM_RE, PAGE_RE, get_folder_children  # noqa: E402
from .folder_dialog import FolderDialog  # noqa: E402
from .settings_dialog import SettingsDialog, save_json_file  # noqa: E402
from .style_dialog import StyleDialog  # noqa: E402

CSS = """
.typer-current { font-size: 1.25em; padding: 6px 8px; border-radius: 8px; background: alpha(currentColor, .06); }
.typer-lineno { font-feature-settings: "tnum"; min-width: 2.2em; opacity: .55; }
.typer-ignored { opacity: .4; }
.typer-page { font-weight: bold; }
.typer-swatch { border-radius: 99px; min-width: 12px; min-height: 12px; border: 1px solid alpha(currentColor, .3); }
.typer-folder { font-weight: bold; opacity: .8; }
.typer-small { min-height: 24px; min-width: 24px; padding: 0 2px; }
.typer-status-ok { color: @success_color; }
.typer-status-unknown { opacity: .4; }
.typer-status-bad { color: @error_color; }
"""


def _escape(text):
    return GLib.markup_escape_text(text or "")


def _no_keys(text):
    """TypeR's tooltips end with its Photoshop shortcut, e.g. "(Win + Alt)": not ours."""
    return re.sub(r"\s*\([^()]*\)\s*$", "", text or "")


def line_markup(text, allow_markdown):
    """Pango markup of a script line, with Markdown bold/italic shown."""
    if not allow_markdown:
        return _escape(text)
    parsed = markdown.parse_markdown_runs(text)
    out = []
    for run in parsed["runs"]:
        chunk = _escape(run["text"])
        if run.get("bold"):
            chunk = "<b>%s</b>" % chunk
        if run.get("italic"):
            chunk = "<i>%s</i>" % chunk
        out.append(chunk)
    return "".join(out)


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app, controller):
        super().__init__(application=app, title=APP_TITLE)
        self.c = controller
        t = controller.t
        self.set_default_size(420, 760)
        self._refresh_pending = False
        self._lines_key = None
        self._followed_line = None
        self._scroll_target = (None, None)
        self._scroll_frames = 0
        self._scroll_tick = 0
        self._styles_key = None
        self._syncing = False

        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(self.get_display(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        # -- header
        header = Adw.HeaderBar()
        self.status_icon = Gtk.Label(label="●")
        self.status_button = Gtk.Button(child=self.status_icon)
        self.status_button.add_css_class("flat")
        self.status_button.connect("clicked", lambda *_: self.c.check_connection())
        header.pack_start(self.status_button)
        # footer.jsx: "Open PSD directory" / "Desync PSDs" and the multi-bubble switch
        self.pages_button = Gtk.MenuButton(icon_name="folder-pictures-symbolic")
        self.pages_button.set_create_popup_func(self._pages_menu)
        header.pack_start(self.pages_button)
        self.multi_button = Gtk.ToggleButton(label=t("multiBubbleModeShort"),
                                             tooltip_text=t("multiBubbleModeToggle") + "\n" + t("multiBubbleModeHint"))
        self.multi_button.connect("toggled", self._on_multi_toggled)
        header.pack_start(self.multi_button)
        settings = Gtk.Button(icon_name="emblem-system-symbolic", tooltip_text=t("footerSettings"))
        settings.connect("clicked", lambda *_: SettingsDialog(self.c).present(self))
        header.pack_end(settings)

        self.toasts = Adw.ToastOverlay()
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for side in ("start", "end", "top", "bottom"):
            getattr(body, "set_margin_" + side)(8)
        self.toasts.set_child(body)

        # -- preview block
        # previewBlock.jsx selection controls: "N selections" and − (click: last, hold 1 s: all)
        self.selections_bar = Gtk.Box(spacing=6, visible=False)
        self.selections_label = Gtk.Label(xalign=0, hexpand=True)
        self.selections_bar.append(self.selections_label)
        capture = Gtk.Button(icon_name="list-add-symbolic", tooltip_text=t("captureSelection"))
        capture.add_css_class("flat")
        capture.connect("clicked", lambda *_: self.c.capture_selection())
        self.selections_bar.append(capture)
        clear = Gtk.Button(icon_name="list-remove-symbolic",
                           tooltip_text=t("clearSelections") + "\n" + t("multiBubbleClearAllTip"))
        clear.add_css_class("flat")
        clear.connect("clicked", lambda *_: self._on_clear_clicked())
        hold = Gtk.GestureLongPress(delay_factor=2.0)  # ~1 s, like handleClearMouseDown
        hold.connect("pressed", lambda *_: self._on_clear_held())
        clear.add_controller(hold)
        self._clear_held = False
        self.selections_bar.append(clear)
        body.append(self.selections_bar)
        self._clear_tip_shown = False
        self.info = Gtk.Label(xalign=0)
        self.info.add_css_class("dim-label")
        self.info.add_css_class("caption")
        body.append(self.info)
        self.current = Gtk.Label(xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
        self.current.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.current.add_css_class("typer-current")
        self.current.set_selectable(False)
        body.append(self.current)
        buttons = Gtk.Box(spacing=6, homogeneous=False)
        self.prev_button = Gtk.Button(icon_name="go-up-symbolic", tooltip_text=t("prevLine"))
        self.prev_button.connect("clicked", lambda *_: self.c.prev_line())
        self.paste_button = Gtk.Button(label=t("createLayer"), tooltip_text=t("pasteTooltip"), hexpand=True)
        self.paste_button.add_css_class("suggested-action")
        self.paste_button.connect("clicked", lambda *_: self.c.paste())
        self.next_button = Gtk.Button(icon_name="go-down-symbolic", tooltip_text=t("nextLine"))
        self.next_button.connect("clicked", lambda *_: self.c.next_line())
        self.next_page_button = Gtk.Button(icon_name="go-bottom-symbolic", tooltip_text=t("shortcut_nextPage"))
        self.next_page_button.connect("clicked", lambda *_: self.c.next_page())
        for b in (self.prev_button, self.paste_button, self.next_button, self.next_page_button):
            buttons.append(b)
        body.append(buttons)
        # Apply / Align / size of the selected text layers (previewBlock.jsx)
        tools = Gtk.Box(spacing=6)
        self.apply_button = Gtk.Button(hexpand=True, tooltip_text=_no_keys(t("insertStyledText")),
                                       child=Adw.ButtonContent(icon_name="format-text-bold-symbolic",
                                                               label=t("applyLine")))
        self.apply_button.connect("clicked", lambda *_: self.c.apply())
        self.align_button = Gtk.Button(hexpand=True, tooltip_text=_no_keys(t("alignLayerDescr")),
                                       child=Adw.ButtonContent(icon_name="zoom-fit-best-symbolic",
                                                               label=t("alignLayer")))
        self.align_button.connect("clicked", lambda *_: self.c.center())
        size_box = Gtk.Box()
        size_box.add_css_class("linked")
        minus = Gtk.Button(icon_name="list-remove-symbolic", tooltip_text=t("layerTextSizeMinus"))
        minus.connect("clicked", lambda *_: self.c.change_size(-1))
        # previewBlock.jsx: number input 1..99 between the buttons (pt per click)
        self.increment = Gtk.Entry(width_chars=2, max_width_chars=2, max_length=2, xalign=0.5,
                                   input_purpose=Gtk.InputPurpose.DIGITS,
                                   text=str(controller.state["textSizeIncrement"] or 1))
        self.increment.set_tooltip_text(t("textSizeIncrementLabel"))
        self.increment.connect("changed", self._on_increment_changed)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda *_: self.increment.set_text(str(self.c.state["textSizeIncrement"] or 1)))
        self.increment.add_controller(focus)
        plus = Gtk.Button(icon_name="list-add-symbolic", tooltip_text=t("layerTextSizePlus"))
        plus.connect("clicked", lambda *_: self.c.change_size(1))
        for b in (minus, self.increment, plus):
            size_box.append(b)
        for b in (self.apply_button, self.align_button, size_box):
            tools.append(b)
        body.append(tools)

        paned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL, vexpand=True, wide_handle=True)
        paned.set_start_child(self._build_text_block())
        paned.set_end_child(self._build_styles_block())
        paned.set_position(330)
        body.append(paned)

        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.set_content(self.toasts)
        self.set_content(view)

        controller.listeners.append(self._on_controller)
        self.connect("destroy", lambda *_: self._on_controller in controller.listeners
                     and controller.listeners.remove(self._on_controller))
        self.refresh()
        self._on_status()

    def _on_increment_changed(self, entry):
        digits = "".join(ch for ch in entry.get_text() if ch.isdigit())
        if digits != entry.get_text():
            entry.set_text(digits)  # re-emits "changed"
            return
        if digits:  # handleIncrementChange; empty is allowed while typing (handleIncrementBlur)
            self.c.act("set_text_size_increment", int(digits))

    # -- text block ------------------------------------------------------------------
    def _build_text_block(self):
        t = self.c.t
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        bar = Gtk.Box(spacing=6)
        title = Gtk.Label(label=t("textBlockTitle"), xalign=0, hexpand=True)
        title.add_css_class("heading")
        bar.append(title)
        self.edit_toggle = Gtk.ToggleButton(icon_name="document-edit-symbolic", tooltip_text=t("editScript"))
        self.edit_toggle.connect("toggled", self._on_edit_toggled)
        bar.append(self.edit_toggle)
        box.append(bar)

        self.text_stack = Gtk.Stack(vexpand=True)
        self.lines_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.lines_box.add_css_class("navigation-sidebar")
        self.lines_box.connect("row-activated", self._on_line_activated)
        self.lines_box.set_placeholder(Gtk.Label(label=t("pasteTextHint"), wrap=True, margin_top=24))
        self.lines_scroll = Gtk.ScrolledWindow(child=self.lines_box)
        self.text_stack.add_named(self.lines_scroll, "lines")
        self.text_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, monospace=False)
        for side in ("left", "right", "top", "bottom"):
            getattr(self.text_view, "set_%s_margin" % side)(6)
        self.text_view.add_css_class("card")
        self.text_stack.add_named(Gtk.ScrolledWindow(child=self.text_view), "edit")
        box.append(self.text_stack)
        return box

    def _on_edit_toggled(self, button):
        if button.get_active():
            self.text_view.get_buffer().set_text(self.c.state["text"] or "")
            self.text_stack.set_visible_child_name("edit")
            self.text_view.grab_focus()
        else:
            buf = self.text_view.get_buffer()
            text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
            self.text_stack.set_visible_child_name("lines")
            if text != (self.c.state["text"] or ""):
                self.c.act("set_text", text)

    def _rebuild_lines(self):
        state = self.c.state
        t = self.c.t
        allow_md = state["interpretMarkdown"]
        child = self.lines_box.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            if isinstance(child, Gtk.ListBoxRow):
                self.lines_box.remove(child)
            child = nxt
        self._line_rows = {}
        page_images = {}
        images = state["images"] or []
        for line in state["lines"]:
            m = PAGE_NUM_RE.search(line["rawText"]) if line["ignore"] else None
            if m and 0 < int(m.group(1)) <= len(images):
                page_images[line["rawIndex"]] = images[int(m.group(1)) - 1]
        for line in state["lines"]:
            raw = line["rawText"]
            if not raw.strip():
                continue  # TypeR shows empty lines as gaps; a list does not need them
            row = Gtk.ListBoxRow()
            row.line_index = line["rawIndex"]
            row.set_activatable(not line["ignore"])
            hbox = Gtk.Box(spacing=6)
            num = Gtk.Label(label=str(line["index"]) if line["index"] else "", xalign=1)
            image = page_images.get(line["rawIndex"])
            num.add_css_class("typer-lineno")
            hbox.append(num)
            if line["stylePrefix"] and line["style"]:
                tag = Gtk.Label()
                color = line["style"].get("prefixColor") or styles.DEFAULT_PREFIX_COLOR
                tag.set_markup('<span background="%s" foreground="#222222"> %s </span>'
                               % (color, _escape(line["stylePrefix"])))
                hbox.append(tag)
            label = Gtk.Label(xalign=0, wrap=True, hexpand=True)
            label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            if line["ignore"]:
                label.set_text(raw)
                label.add_css_class("typer-page" if PAGE_RE.search(raw) and not line["ignorePrefix"]
                                    else "typer-ignored")
            else:
                label.set_markup(line_markup(line["text"], allow_md))
            hbox.append(label)
            if image:  # textBlock.jsx getTextLineNum: a page line shows its image name
                name = Gtk.Label(label=image["name"], xalign=1, ellipsize=Pango.EllipsizeMode.MIDDLE,
                                 max_width_chars=18, tooltip_text=image.get("path"))
                name.add_css_class("dim-label")
                name.add_css_class("caption")
                hbox.append(name)
            if not line["ignore"]:
                # textBlock.jsx: arrow that pastes this line's text into the selected layers
                hbox.append(self._flat_button("edit-paste-symbolic", tooltip=_no_keys(t("insertText")),
                                              callback=lambda i=line["rawIndex"]: self.c.insert_text(i)))
            row.set_child(hbox)
            self.lines_box.append(row)
            self._line_rows[line["rawIndex"]] = row

    def _on_line_activated(self, _box, row):
        index = getattr(row, "line_index", None)
        if index is not None and index != self.c.state["currentLineIndex"]:
            GLib.idle_add(lambda: (self.c.act("set_current_line_index", index), False)[1])

    # -- styles block -------------------------------------------------------------------
    def _build_styles_block(self):
        t = self.c.t
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        bar = Gtk.Box(spacing=6)
        title = Gtk.Label(label=t("stylesBlockTitle"), xalign=0, hexpand=True)
        title.add_css_class("heading")
        bar.append(title)
        add_folder = Gtk.Button(icon_name="folder-new-symbolic", tooltip_text=t("addFolder"))
        add_folder.connect("clicked", lambda *_: FolderDialog(self.c).present(self))
        bar.append(add_folder)
        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text=t("addStyle"))
        add.connect("clicked", lambda *_: StyleDialog(self.c).present(self))
        bar.append(add)
        box.append(bar)
        self.styles_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.styles_box.add_css_class("navigation-sidebar")
        self.styles_box.connect("row-activated", self._on_style_activated)
        self.styles_box.set_placeholder(Gtk.Label(label=t("addStylesHint"), wrap=True, margin_top=24))
        self.styles_scroll = Gtk.ScrolledWindow(child=self.styles_box, vexpand=True)
        box.append(self.styles_scroll)
        return box

    @staticmethod
    def _flat_button(icon=None, label=None, tooltip=None, callback=None):
        button = Gtk.Button(tooltip_text=tooltip, valign=Gtk.Align.CENTER)
        if icon:
            button.set_icon_name(icon)
        else:
            button.set_label(label)
        button.add_css_class("flat")
        button.add_css_class("typer-small")
        if callback:
            button.connect("clicked", lambda *_: GLib.idle_add(lambda: (callback(), False)[1]))
        return button

    def _menu(self, entries):
        """A ⋯ menu button; entries = [(label, callback) or None for a separator]."""
        menu = Gtk.MenuButton(icon_name="view-more-symbolic", valign=Gtk.Align.CENTER)
        menu.add_css_class("flat")
        menu.add_css_class("typer-small")
        menu.set_popover(self._popover(entries))
        return menu

    @staticmethod
    def _popover(entries):
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for entry in entries:
            if entry is None:
                box.append(Gtk.Separator())
                continue
            label, fn = entry
            b = Gtk.Button(label=label)
            b.add_css_class("flat")
            b.get_child().set_xalign(0)

            def clicked(_b, fn=fn):
                pop.popdown()
                GLib.idle_add(lambda: (fn(), False)[1])
            b.connect("clicked", clicked)
            box.append(b)
        pop.set_child(box)
        return pop

    def _clear(self, listbox):
        child = listbox.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            if isinstance(child, Gtk.ListBoxRow):
                listbox.remove(child)
            child = nxt

    def _rebuild_styles(self):
        state = self.c.state
        t = self.c.t
        self._clear(self.styles_box)
        self._style_rows = {}
        open_folders = state["openFolders"] or []

        def add_folder_row(folder, depth):
            folder_id = folder["id"] if folder else "unsorted"
            row = Gtk.ListBoxRow(selectable=False)
            row.folder_id = folder_id
            opened = folder_id in open_folders
            hbox = Gtk.Box(spacing=4, margin_start=depth * 14)
            hbox.append(Gtk.Image.new_from_icon_name("pan-down-symbolic" if opened else "pan-end-symbolic"))
            label = Gtk.Label(label=folder.get("name", "") if folder else t("noFolderTitle"), xalign=0, hexpand=True,
                              ellipsize=Pango.EllipsizeMode.END)
            label.add_css_class("typer-folder")
            hbox.append(label)
            if folder:
                fid = folder["id"]
                hbox.append(self._flat_button("document-edit-symbolic", tooltip=t("editFolder"),
                                              callback=lambda: FolderDialog(self.c, self._folder(fid)).present(self)))
                hbox.append(self._menu([
                    (t("addSubfolder"), lambda: FolderDialog(self.c, parent_id=fid).present(self)),
                    (t("addStyle"), lambda: StyleDialog(self.c, folder=fid).present(self)),
                    (t("duplicateFolder"), lambda: self.c.act("duplicate_folder", fid)),
                    (t("exportFolder"), lambda: self._export_folder(fid)),
                    None,
                    (t("moveUp"), lambda: self.c.act("move_folder", fid, -1)),
                    (t("moveDown"), lambda: self.c.act("move_folder", fid, 1)),
                ]))
            else:
                hbox.append(self._menu([(t("exportFolder"), lambda: self._export_folder(None))]))
            row.set_child(hbox)
            self.styles_box.append(row)
            return opened

        def add_style_row(style, depth):
            row = Gtk.ListBoxRow()
            row.style_id = sid = style["id"]
            hbox = Gtk.Box(spacing=6, margin_start=depth * 14 + 4)
            ts = styles.text_style(style)
            marker = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            swatch = Gtk.Label(use_markup=True, label='<span foreground="%s">●</span>' % styles.rgb_to_hex(ts.get("color")))
            swatch.set_tooltip_text("%s: %s" % (t("styleTextColor"), styles.rgb_to_hex(ts.get("color"))))
            marker.append(swatch)
            hbox.append(marker)
            if style.get("prefixes"):
                disabled = style.get("prefixesDisabled")
                eye = self._flat_button("view-conceal-symbolic" if disabled else "view-reveal-symbolic",
                                        tooltip=t("enablePrefixes" if disabled else "disablePrefixes"),
                                        callback=lambda: self.c.act("toggle_style_prefixes", sid))
                hbox.append(eye)
            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
            name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
            mark = " ★" if sid == state.get("defaultStyleId") else ""
            name.set_markup('<span font_family="%s">%s</span>%s' % (
                _escape(styles.family_in(ts, self.c.fonts or []) or "Tahoma"), _escape(style["name"]), mark))
            vbox.append(name)
            size = styles.style_size(style)
            detail = styles.font_label(style)
            if style.get("prefixes"):
                prefix_color = style.get("prefixColor") or styles.DEFAULT_PREFIX_COLOR
                tags = '<span background="%s" foreground="#222222"> %s </span>' % (
                    prefix_color, _escape("; ".join(style["prefixes"])))
                if style.get("prefixesDisabled"):
                    tags = "<s>%s</s>" % tags
            else:
                tags = ""
            missing = sid in self.c.missing_fonts
            sub = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, use_markup=True,
                            label=("⚠ " if missing else "") + _escape(detail) + ("  " + tags if tags else ""))
            sub.add_css_class("caption")
            sub.add_css_class("dim-label")
            if missing:
                sub.set_tooltip_text(t("warningFontNotInstalled"))
            vbox.append(sub)
            hbox.append(vbox)
            if state.get("showQuickStyleSize"):
                quick = Gtk.Box(valign=Gtk.Align.CENTER)
                quick.add_css_class("linked")
                quick.append(self._flat_button("list-remove-symbolic", tooltip=t("shortcut_decrease"),
                                               callback=lambda: self._quick_size(sid, -1)))
                unit = {"pointsUnit": "pt", "millimetersUnit": "mm"}.get(style["textProps"].get("typeUnit"), "")
                value = Gtk.Label(label=("%g%s" % (size, unit)) if size else "?", width_chars=4)
                value.add_css_class("caption")
                value.set_tooltip_text(t("editStyleFontSize"))
                quick.append(value)
                quick.append(self._flat_button("list-add-symbolic", tooltip=t("shortcut_increase"),
                                               callback=lambda: self._quick_size(sid, 1)))
                hbox.append(quick)
            hbox.append(self._flat_button("document-edit-symbolic", tooltip=t("editStyle"),
                                          callback=lambda: self._edit_style(sid)))
            hbox.append(self._menu([
                (t("insertStyle"), lambda: self.c.apply_style(sid)),
                (t("insertStyleKeepSize"), lambda: self.c.apply_style(sid, keep_size=True)),
                None,
                (t("duplicateStyle"), lambda: self.c.act("duplicate_style", self._style(sid))),
                (t("unsetDefaultStyle") if sid == state.get("defaultStyleId") else t("setDefaultStyle"),
                 lambda: self.c.act("set_default_style_id",
                                    None if self.c.state.get("defaultStyleId") == sid else sid)),
                None,
                (t("moveUp"), lambda: self.c.act("move_style", sid, -1)),
                (t("moveDown"), lambda: self.c.act("move_style", sid, 1)),
                None,
                (t("delete"), lambda: self._confirm_delete(sid)),
            ]))
            row.set_child(hbox)
            self.styles_box.append(row)
            self._style_rows[sid] = row

        unsorted = [s for s in state["styles"] if not s.get("folder")]
        if state["folders"]:
            if unsorted and add_folder_row(None, 0):
                for s in unsorted:
                    add_style_row(s, 1)
        else:
            for s in unsorted:
                add_style_row(s, 0)

        def walk(parent_id, depth):
            for folder in get_folder_children(state["folders"], parent_id):
                if add_folder_row(folder, depth):
                    for s in state["styles"]:
                        if s.get("folder") == folder["id"]:
                            add_style_row(s, depth + 1)
                    walk(folder["id"], depth + 1)
        walk(None, 0)

    def _folder(self, folder_id):
        return next((f for f in self.c.state["folders"] if f["id"] == folder_id), None)

    def _style(self, style_id):
        return next((s for s in self.c.state["styles"] if s["id"] == style_id), None)

    def _edit_style(self, style_id):
        style = self._style(style_id)
        if style:
            StyleDialog(self.c, style).present(self)

    def _quick_size(self, style_id, delta):
        """stylesBlock.jsx nudgeQuickSize: size ± styleSizeStep (minimum 1)."""
        style = copy.deepcopy(self._style(style_id))
        if not style:
            return
        ts = styles.text_style(style)
        step = self.c.state.get("styleSizeStep") or 0.1
        size = max(1, round((ts.get("size") or 1) + delta * step, 4))
        ts["size"] = size
        if ts.get("impliedFontSize") is not None:
            ts["impliedFontSize"] = size
        style["edited"] = int(GLib.get_real_time() / 1000)
        self.c.act("save_style", style, style_id)

    def _export_folder(self, folder_id):
        data = library.export_folder(self.c.state.s, folder_id, self.c.t("noFolderTitle"))
        save_json_file(self, self.c, (data["name"] or "styles") + ".json", data)

    def _confirm_delete(self, style_id):
        style = self._style(style_id)
        if not style:
            return
        dialog = Adw.AlertDialog(heading=style["name"], body=self.c.t("confirmDeleteStyle"))
        dialog.add_response("cancel", self.c.t("cancel"))
        dialog.add_response("delete", self.c.t("delete"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", lambda _d, r: r == "delete" and self.c.act("delete_style", style_id))
        dialog.present(self)

    def _on_style_activated(self, _box, row):
        folder_id = getattr(row, "folder_id", None)
        if folder_id:
            GLib.idle_add(lambda: (self.c.act("toggle_folder", folder_id), False)[1])
            return
        style_id = getattr(row, "style_id", None)
        if style_id and style_id != self.c.state["currentStyleId"]:
            GLib.idle_add(lambda: (self.c.act("set_current_style_id", style_id), False)[1])

    # -- pages & multi-bubble ------------------------------------------------------------
    def _pages_menu(self, button):
        """footer.jsx openRepository: choose the chapter images, or unlink them (Desync)."""
        entries = [(self.c.t("footerOpenRepo"), self._choose_images)]
        if self.c.state["images"]:
            entries.append((self.c.t("footerDesyncRepo"), lambda: self.c.set_images([])))
        button.set_popover(self._popover(entries))

    def _choose_images(self):
        filters = Gio.ListStore.new(Gtk.FileFilter)
        flt = Gtk.FileFilter(name=self.c.t("footerOpenRepo"))
        for ext in pages.ALLOWED_EXTENSIONS:
            flt.add_suffix(ext[1:])
        filters.append(flt)
        dialog = Gtk.FileDialog(title=self.c.t("footerOpenRepo"), filters=filters)

        def finish(dlg, result):
            try:
                files = dlg.open_multiple_finish(result)
            except GLib.Error:
                return  # cancelled
            paths = [files.get_item(i).get_path() for i in range(files.get_n_items())]
            self.c.set_images([p for p in paths if p])
        dialog.open_multiple(self, None, finish)

    def _on_multi_toggled(self, button):
        if not self._syncing and button.get_active() != bool(self.c.state["multiBubbleMode"]):
            self.c.toggle_multi_bubble()

    def _on_clear_clicked(self):
        if self._clear_held:  # the long press already cleared everything
            self._clear_held = False
            return
        self.c.remove_last_selection()

    def _on_clear_held(self):
        self._clear_held = True
        self.c.act("clear_selections")

    # -- refresh -------------------------------------------------------------------------
    def _on_controller(self, kind):
        if kind in ("state", "fonts"):
            self.refresh()
        elif kind == "status":
            self._on_status()
        elif kind == "busy":
            for b in (self.paste_button, self.apply_button, self.align_button):
                b.set_sensitive(not self.c.busy)
        elif kind == "message" and self.c.message:
            level, text = self.c.message
            toast = Adw.Toast(title=_escape(text).replace("\n", " — "))
            toast.set_timeout(6 if level == "error" else 4)
            self.toasts.add_toast(toast)

    def _on_status(self):
        c = self.c
        ok = c.connected
        for cls in ("typer-status-ok", "typer-status-bad", "typer-status-unknown"):
            self.status_icon.remove_css_class(cls)
        self.status_icon.add_css_class("typer-status-unknown" if ok is None else
                                       "typer-status-ok" if ok else "typer-status-bad")
        self.status_button.set_tooltip_text(c.t("statusConnected") if ok else
                                            c.t("statusDisconnected") + ("\n" + c.status_text if c.status_text else ""))

    def refresh(self):
        if not self._refresh_pending:
            self._refresh_pending = True
            GLib.idle_add(self._do_refresh)

    def _do_refresh(self):
        self._refresh_pending = False
        state = self.c.state
        t = self.c.t
        # Key on what the rows show, not on the current style: pasting selects the next line's
        # style, and rebuilding the whole list then sent the view back to line 1.
        lines_key = (state["interpretMarkdown"], tuple(
            (l["rawIndex"], l["rawText"], l["text"], l["index"], l["ignore"], l.get("ignorePrefix"),
             l["stylePrefix"], (l["style"] or {}).get("id"), (l["style"] or {}).get("prefixColor"))
            for l in state["lines"]), tuple(i.get("path") for i in state["images"] or []))
        keep_value = None
        if lines_key != self._lines_key:
            if self._lines_key is not None:
                keep_value = self.lines_scroll.get_vadjustment().get_value()
            self._lines_key = lines_key
            self._rebuild_lines()
        styles_key = (repr(state["styles"]), repr(state["folders"]), tuple(state["openFolders"] or []),
                      state.get("defaultStyleId"), tuple(sorted(self.c.missing_fonts)),
                      state.get("showQuickStyleSize"), self.c.fonts is not None)
        if styles_key != self._styles_key:
            self._styles_key = styles_key
            self._rebuild_styles()

        line = state["currentLine"]
        style = state["currentStyle"]
        row = self._line_rows.get(state["currentLineIndex"]) if line else None
        if row is not self.lines_box.get_selected_row():
            if row:
                self.lines_box.select_row(row)
            else:
                self.lines_box.unselect_all()
        follow = row is not None and (state.get("_scroll") or state["currentLineIndex"] != self._followed_line)
        self._followed_line = state["currentLineIndex"]
        if follow or keep_value is not None:
            self._follow_line(row if follow else None, keep_value)
        srow = self._style_rows.get(state["currentStyleId"]) if style else None
        if srow is not self.styles_box.get_selected_row():
            if srow:
                self.styles_box.select_row(srow)
                if state.get("autoScrollStyle"):
                    GLib.idle_add(self._scroll_to, self.styles_scroll, srow)
            else:
                self.styles_box.unselect_all()

        has_images = bool(state["images"])
        self.pages_button.set_tooltip_text("%s: %d" % (t("pagesTitle"), len(state["images"])) if has_images
                                           else t("footerOpenRepo"))
        if has_images:
            self.pages_button.add_css_class("accent")
        else:
            self.pages_button.remove_css_class("accent")
        self._syncing = True
        self.multi_button.set_active(bool(state["multiBubbleMode"]))
        self._syncing = False
        stored = state["storedSelections"] or []
        self.selections_bar.set_visible(bool(state["multiBubbleMode"]))
        self.selections_label.set_text("%d %s" % (len(stored), t("selectionsCount" if len(stored) != 1
                                                                  else "selectionCount")))
        if state["multiBubbleMode"] and len(stored) > 10 and not self._clear_tip_shown \
                and state.get("showTips") is not False:
            self._clear_tip_shown = True
            self.toasts.add_toast(Adw.Toast(title=t("multiBubbleClearAllTip"), timeout=6))
        if not state["multiBubbleMode"] or not stored:
            self._clear_tip_shown = False

        if line and line.get("text"):
            markup = line_markup(line["text"], state["interpretMarkdown"])
            if style:
                ts = styles.text_style(style)
                markup = '<span font_family="%s" foreground="%s">%s</span>' % (
                    _escape(ts.get("fontName") or ""), styles.rgb_to_hex(ts.get("color")), markup)
            self.current.set_markup(markup)
        else:
            self.current.set_text(t("noLineHint"))
        parts = ["%s %s" % (t("previewLine"), line["index"]) if line and line.get("index") else t("previewLine") + " —",
                 "%s: %s" % (t("previewStyle"), style["name"] if style else "—")]
        if state["textScale"]:
            parts.append("%s: %s%%" % (t("previewTextScale"), state["textScale"]))
        self.info.set_text(" · ".join(parts))
        return False

    def _follow_line(self, row, keep_value):
        """Keep the script view where it was after a rebuild and bring the current line into view.
        Rows added in this frame have no size yet, so it is applied on the next few frames."""
        self._scroll_target = (row, keep_value)
        self._scroll_frames = 3
        if not self._scroll_tick:
            self._scroll_tick = self.lines_scroll.add_tick_callback(self._on_scroll_tick)

    def _on_scroll_tick(self, _widget, _clock):
        row, keep_value = self._scroll_target
        adj = self.lines_scroll.get_vadjustment()
        if keep_value is not None:
            adj.set_value(min(keep_value, max(0, adj.get_upper() - adj.get_page_size())))
        if row is not None and row.get_parent() is self.lines_box:
            self._scroll_to(self.lines_scroll, row)
        self._scroll_frames -= 1
        if self._scroll_frames > 0:
            return GLib.SOURCE_CONTINUE
        self._scroll_tick = 0
        return GLib.SOURCE_REMOVE

    @staticmethod
    def _scroll_to(scroll, row):
        # Bounds in the list's own coordinates: the Viewport around it moves with the scroll.
        ok, rect = row.compute_bounds(row.get_parent())
        if ok:
            adj = scroll.get_vadjustment()
            top, bottom = rect.get_y(), rect.get_y() + rect.get_height()
            if top < adj.get_value() or bottom > adj.get_value() + adj.get_page_size():
                adj.set_value(max(0, top - adj.get_page_size() / 3))
        return False
