"""Settings (TypeR 2.5.0's settings.jsx) and the export dialog (export.jsx).

Changes apply at once (the state is saved on every change, like the rest of the app).
"""
import json

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from .. import VERSION  # noqa: E402
from ..core import library  # noqa: E402
from ..core.i18n import LANGUAGES  # noqa: E402

JSON_FILTER_NAME = "JSON"


def _json_filters():
    flt = Gtk.FileFilter(name=JSON_FILTER_NAME)
    flt.add_pattern("*.json")
    store = Gio.ListStore.new(Gtk.FileFilter)
    store.append(flt)
    return store


def save_json_file(parent, controller, suggested_name, data, done=None):
    """Ask for a path and write `data` as TypeR writes it (compact JSON)."""
    dialog = Gtk.FileDialog(initial_name=suggested_name, filters=_json_filters())

    def finish(dlg, result):
        try:
            gfile = dlg.save_finish(result)
        except GLib.Error:
            return  # cancelled
        path = gfile.get_path()
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(library.dumps(data))
        except OSError as e:
            controller.notify("error", "%s: %s" % (controller.t("errorTitle"), e))
            return
        if done:
            done(path)
    dialog.save(parent.get_root() if hasattr(parent, "get_root") else parent, None, finish)


def _state_subtitle(data):
    """Number of pages and when it was saved."""
    import datetime
    parts = []
    saved = (data or {}).get("savedAt")
    if isinstance(saved, (int, float)):
        parts.append(datetime.datetime.fromtimestamp(saved / 1000).strftime("%Y-%m-%d %H:%M"))
    images = (data or {}).get("images") or []
    if images:
        parts.append("%d × %s" % (len(images), images[0].get("name", "")))
    return GLib.markup_escape_text(" · ".join(parts))


class SettingsDialog(Adw.PreferencesDialog):
    def __init__(self, controller):
        super().__init__()
        self.c = controller
        s = controller.state
        t = controller.t
        self.set_title(t("settingsTitle"))
        self.set_content_width(400)

        # -- General -------------------------------------------------------------------
        page = Adw.PreferencesPage(title=t("settingsTabGeneral"), icon_name="emblem-system-symbolic")
        group = Adw.PreferencesGroup()
        codes = list(LANGUAGES)
        names = [t("settingsLanguageAuto") if code == "auto" else LANGUAGES[code] for code in codes]
        row = Adw.ComboRow(title=t("settingsLanguageLabel"), model=Gtk.StringList.new(names))
        row.set_selected(codes.index(s["language"]) if s["language"] in codes else 0)
        row.connect("notify::selected", lambda r, _p: self._set_language(codes[r.get_selected()]))
        group.add(row)
        row = Adw.ComboRow(title=t("settingsTextItemKindLabel"),
                           model=Gtk.StringList.new([t("settingsTextItemKindBox"), t("settingsTextItemKindPoint")]))
        row.set_selected(1 if s["pastePointText"] else 0)
        row.connect("notify::selected", lambda r, _p: controller.act("set_option", "pastePointText", r.get_selected() == 1))
        group.add(row)
        row = Adw.SpinRow.new_with_range(0, 100, 1)
        row.set_title(t("settingsInternalPaddingLabel"))
        row.set_subtitle(t("settingsInternalPaddingHint"))
        row.set_value(s["internalPadding"] or 0)
        row.connect("notify::value", lambda r, _p: controller.act("set_internal_padding", int(r.get_value())))
        group.add(row)
        row = Adw.SpinRow.new_with_range(0, 999, 5)
        row.set_title(t("textScaleLabel"))
        row.set_subtitle(t("textScaleHint"))
        row.set_value(s["textScale"] or 0)
        row.connect("notify::value", lambda r, _p: controller.act("set_text_scale", int(r.get_value()) or None))
        group.add(row)
        row = Adw.SpinRow.new_with_range(0.01, 10, 0.1)
        row.set_digits(2)
        row.set_title(t("settingsQuickStyleSizeStepLabel"))
        row.set_value(s["styleSizeStep"] or 0.1)
        row.connect("notify::value", lambda r, _p: controller.act("set_style_size_step", r.get_value()))
        group.add(row)
        self._switch(group, "interpretMarkdown", t("settingsMarkdownLabel"), t("settingsMarkdownHint"))
        row = Adw.ComboRow(title=t("settingsDirectionLabel"),
                           model=Gtk.StringList.new([t("settingsDirectionLtr"), t("settingsDirectionRtl")]))
        row.set_selected(1 if s["direction"] == "rtl" else 0)
        row.connect("notify::selected", lambda r, _p: controller.act(
            "set_option", "direction", "rtl" if r.get_selected() == 1 else "ltr"))
        group.add(row)
        self._switch(group, "middleEast", t("settingsMiddleEastLabel"), t("middleEastHint"))
        self._switch(group, "resizeTextBoxOnCenter", t("settingsResizeTextBoxOnCenterLabel"),
                     t("settingsResizeTextBoxOnCenterHint"))
        page.add(group)

        group = Adw.PreferencesGroup(title=t("settingsTabBehavior"))
        self._switch(group, "autoClosePSD", t("settingsAutoClosePsdLabel"), t("autoClosePageHint"))
        self._switch(group, "multiBubbleMode", t("multiBubbleModeToggle"), t("multiBubbleModeHint"))
        self._switch(group, "showTips", t("settingsShowTipsLabel"), t("settingsShowTipsHint"))
        self._switch(group, "autoScrollStyle", t("settingsAutoScrollStyleLabel"), t("settingsAutoScrollStyleHint"))
        self._switch(group, "currentFolderTagPriority", t("settingsCurrentFolderTagPriorityLabel"),
                     t("settingsCurrentFolderTagPriorityHint"))
        page.add(group)

        group = Adw.PreferencesGroup()
        for key, label, descr, action in (
                ("ignoreLinePrefixes", "settingsLinePrefixesLabel", "settingsLinePrefixesDescr", "set_ignore_line_prefixes"),
                ("ignoreTags", "settingsIgnoreTagsLabel", "settingsIgnoreTagsDescr", "set_ignore_tags")):
            row = Adw.EntryRow(title=t(label), show_apply_button=True)
            row.set_text("; ".join(s[key] or []))
            row.set_tooltip_text(t(descr))
            row.connect("apply", lambda r, a=action: controller.act(a, r.get_text()))
            group.add(row)
        self.default_ids = [None] + [st["id"] for st in s["styles"]]
        row = Adw.ComboRow(title=t("settingsDefaultStyleLabel"), subtitle=t("settingsDefaultStyleDescr"),
                           model=Gtk.StringList.new([t("settingsDefaultStyleNone")] + [st["name"] for st in s["styles"]]))
        row.set_subtitle_lines(3)
        row.set_selected(self.default_ids.index(s["defaultStyleId"]) if s["defaultStyleId"] in self.default_ids else 0)
        row.connect("notify::selected", lambda r, _p: controller.act(
            "set_default_style_id", self.default_ids[r.get_selected()]))
        group.add(row)
        page.add(group)
        self.add(page)

        # -- Shortcuts -----------------------------------------------------------------
        self.add(self._shortcuts_page())

        # -- Data ----------------------------------------------------------------------
        page = Adw.PreferencesPage(title=t("settingsTabData"), icon_name="drive-harddisk-symbolic")
        # States: named snapshots of the script, pages and position (settings.jsx)
        self.states_group = Adw.PreferencesGroup(title=t("settingsStatesTitle"),
                                                 description=t("settingsStatesDescr"))
        self.state_name = Adw.EntryRow(title=t("settingsStateNamePlaceholder"), show_apply_button=True)
        self.state_name.connect("apply", self._on_save_state)
        self.state_name.connect("entry-activated", self._on_save_state)
        self.states_group.add(self.state_name)
        self._state_rows = []
        self._fill_states()
        page.add(self.states_group)
        group = Adw.PreferencesGroup(title=t("settingsGroupImportExport"))
        row = Adw.ButtonRow(title=t("settingsImport"), start_icon_name="document-open-symbolic")
        row.connect("activated", self._on_import)
        group.add(row)
        row = Adw.ButtonRow(title=t("settingsExport"), start_icon_name="document-save-symbolic")
        row.connect("activated", lambda *_: ExportDialog(controller).present(self))
        group.add(row)
        page.add(group)
        group = Adw.PreferencesGroup()
        row = Adw.ButtonRow(title=t("settingsResetStorage"))
        row.add_css_class("destructive-action")
        row.connect("activated", self._on_reset)
        group.add(row)
        page.add(group)
        self.add(page)

    # -- shortcuts -----------------------------------------------------------------------
    def _shortcuts_page(self):
        """TypeR's Shortcuts tab. Wayland lets no app read the keyboard of another window, so
        the keys are global desktop shortcuts: bound by TypeR through the portal, or made by
        hand with `typer-pc <action>` (also offered as actions of the menu entry)."""
        c, t = self.c, self.c.t
        page = Adw.PreferencesPage(title=t("settingsTabShortcuts"), icon_name="input-keyboard-symbolic")
        portal = c.portal_shortcuts
        group = Adw.PreferencesGroup(title=t("shortcutsGlobalTitle"), description=t("shortcutsGlobalDescr"))
        available = bool(portal and portal.is_available())
        switch = Adw.SwitchRow(title=t("shortcutsGlobalSwitch"), sensitive=available)
        switch.set_subtitle(t("shortcutsGlobalSwitchHint") if available else t("shortcutsPortalMissing"))
        switch.set_active(available and bool(c.option("globalShortcuts", False)))
        group.add(switch)
        configure = Adw.ButtonRow(title=t("shortcutsConfigure"), start_icon_name="preferences-desktop-keyboard-symbolic",
                                  visible=bool(portal and portal.session))
        configure.connect("activated", lambda *_: portal.configure() or self.add_toast(
            Adw.Toast(title=t("shortcutsPortalFailed"))))
        group.add(configure)
        self._bound_rows = []

        def show_bound():
            for row in self._bound_rows:
                group.remove(row)
            self._bound_rows = []
            if portal and portal.session:
                from ..shortcuts import SHORTCUTS
                for sid, key, _trigger in SHORTCUTS:
                    row = Adw.ActionRow(title=t(key), subtitle=portal.bound.get(sid) or t("shortcutsNone"))
                    row.add_css_class("property")
                    self._bound_rows.append(row)
                    group.add(row)
            if c.shortcuts_status:
                row = Adw.ActionRow(title=GLib.markup_escape_text(c.shortcuts_status))
                row.add_css_class("error")
                self._bound_rows.append(row)
                group.add(row)
            configure.set_visible(bool(portal and portal.session))
            return False

        def toggled(row, _p):
            on = row.get_active()
            c.set_port_option("globalShortcuts", on)
            if on:
                portal.start(lambda ok: GLib.idle_add(show_bound))
            else:
                portal.stop()
                GLib.idle_add(show_bound)
        switch.connect("notify::active", toggled)
        show_bound()
        page.add(group)

        # Commands for hand-made shortcuts
        group = Adw.PreferencesGroup(title=t("shortcutsManualTitle"), description=t("shortcutsManualDescr"))
        from ..cli import command_path
        from ..shortcuts import SHORTCUTS
        for sid, key, _trigger in SHORTCUTS:
            command = "%s %s" % (command_path(), sid)
            row = Adw.ActionRow(title=t(key), subtitle=GLib.markup_escape_text(command), subtitle_selectable=True)
            copy = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, tooltip_text=t("copy"))
            copy.add_css_class("flat")
            copy.connect("clicked", lambda _b, cmd=command: (self.get_clipboard().set(cmd),
                                                              self.add_toast(Adw.Toast(title=t("copied")))))
            row.add_suffix(copy)
            group.add(row)
        page.add(group)

        group = Adw.PreferencesGroup(title=t("shortcutsWindowTitle"))
        for keys, key in (("Ctrl+Shift+Enter", "createLayer"), ("Ctrl+Alt+Enter", "applyLine"),
                          ("Ctrl+Alt+C", "shortcut_center"), ("Ctrl+Enter / Ctrl+↓", "shortcut_next"),
                          ("Ctrl+↑", "shortcut_previous"), ("Ctrl+Shift++", "shortcut_increase"),
                          ("Ctrl+Shift+-", "shortcut_decrease"), ("Ctrl+Shift+PgDn", "shortcut_nextPage"),
                          ("Ctrl+Alt+M", "shortcut_toggleMultiBubble")):
            row = Adw.ActionRow(title=t(key), subtitle=keys)
            row.add_css_class("property")
            group.add(row)
        page.add(group)
        return page

    # -- saved states ------------------------------------------------------------------
    def _fill_states(self):
        t = self.c.t
        for row in self._state_rows:
            self.states_group.remove(row)
        self._state_rows = []
        states = self.c.saved_states()
        if not states:
            row = Adw.ActionRow(title=t("settingsNoStates"))
            row.add_css_class("dim-label")
            self._state_rows.append(row)
        for name, data in states.items():
            row = Adw.ActionRow(title=GLib.markup_escape_text(name), subtitle=_state_subtitle(data))
            load = Gtk.Button(icon_name="document-open-symbolic", valign=Gtk.Align.CENTER,
                              tooltip_text=t("settingsLoadSelectedState"))
            load.add_css_class("flat")
            load.connect("clicked", lambda _b, n=name: self._on_load_state(n))
            delete = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                                tooltip_text=t("settingsDeleteStates"))
            delete.add_css_class("flat")
            delete.connect("clicked", lambda _b, n=name: self._on_delete_state(n))
            row.add_suffix(load)
            row.add_suffix(delete)
            row.set_activatable_widget(load)
            self._state_rows.append(row)
        for row in self._state_rows:
            self.states_group.add(row)

    def _on_save_state(self, *_args):
        name = self.state_name.get_text().strip()
        if not name:
            self.add_toast(Adw.Toast(title=self.c.t("settingsStateNameRequired")))
            return
        if self.c.save_state(name):
            self.state_name.set_text("")
            self.add_toast(Adw.Toast(title=self.c.t("settingsStateSaved")))
            GLib.idle_add(lambda: (self._fill_states(), False)[1])

    def _on_load_state(self, name):
        t = self.c.t
        dialog = Adw.AlertDialog(heading=t("settingsLoadSelectedState"), body=name)
        dialog.add_response("cancel", t("cancel"))
        dialog.add_response("load", t("settingsLoadSelectedState"))
        dialog.set_response_appearance("load", Adw.ResponseAppearance.SUGGESTED)

        def response(_d, answer):
            if answer == "load" and self.c.load_state(name):
                self.close()
        dialog.connect("response", response)
        dialog.present(self)

    def _on_delete_state(self, name):
        t = self.c.t
        dialog = Adw.AlertDialog(heading=t("confirmTitle"), body=t("delete") + ": " + name)
        dialog.add_response("cancel", t("cancel"))
        dialog.add_response("delete", t("delete"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def response(_d, answer):
            if answer == "delete":
                self.c.delete_states([name])
                GLib.idle_add(lambda: (self._fill_states(), False)[1])
        dialog.connect("response", response)
        dialog.present(self)

    def _switch(self, group, key, title, subtitle=None):
        row = Adw.SwitchRow(title=title)
        if subtitle and subtitle != title:
            row.set_subtitle(subtitle)
        row.set_active(bool(self.c.state[key]))
        row.connect("notify::active", lambda r, _p: self.c.act("set_option", key, r.get_active()))
        group.add(row)
        return row

    def _set_language(self, code):
        if code != self.c.state["language"]:
            self.c.act("set_option", "language", code)
            self.c.set_language(code)
            self.close()

    # -- import (settings.jsx importSettings) ---------------------------------------------
    def _on_import(self, *_args):
        dialog = Gtk.FileDialog(filters=_json_filters())

        def finish(dlg, result):
            try:
                files = dlg.open_multiple_finish(result)
            except GLib.Error:
                return
            paths = [files.get_item(i).get_path() for i in range(files.get_n_items())]
            GLib.idle_add(lambda: (self.import_files(paths), False)[1])
        dialog.open_multiple(self.get_root(), None, finish)

    def import_files(self, paths):
        t = self.c.t
        folders_imported = 0
        for path in paths:
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                self.c.notify("error", t("errorImportStyles"))
                continue
            kind = library.kind_of(data)
            state = self.c.state
            if kind == "folder":
                folders, styles_, fid = library.merge_folder(state["folders"], state["styles"], data)
                self.c.act("set_library", folders, styles_, [fid])
                folders_imported += 1
            elif kind == "library":
                folders, styles_, count = library.merge_library(state["folders"], state["styles"], data)
                self.c.act("set_library", folders, styles_)
                folders_imported += count
            elif kind == "state":
                self._import_state(data)
            else:
                self.c.notify("error", t("errorImportStyles"))
        if folders_imported:
            self.c.check_style_fonts()
            self.c.notify("info", t("importFoldersSuccess" if folders_imported > 1 else "importFolderSuccess"))

    def _import_state(self, data):
        t = self.c.t
        if not self.c.state.import_needs_confirm(data):
            self.c.import_state(data, False)
            return
        dialog = Adw.AlertDialog(heading=t("confirmTitle"), body=t("settingsImportReplace"))
        dialog.add_response("replace", t("importReplaceNo"))
        dialog.add_response("keep", t("importReplaceYes"))
        dialog.set_default_response("keep")
        dialog.connect("response", lambda _d, r: self.c.import_state(data, r == "keep"))
        dialog.present(self)

    def _on_reset(self, *_args):
        t = self.c.t
        dialog = Adw.AlertDialog(heading=t("confirmTitle"), body=t("settingsResetStorageConfirm"))
        dialog.add_response("cancel", t("cancel"))
        dialog.add_response("reset", t("settingsResetStorage"))
        dialog.set_response_appearance("reset", Adw.ResponseAppearance.DESTRUCTIVE)

        def response(_d, answer):
            if answer == "reset":
                ok = self.c.reset_storage()
                self.c.notify("info" if ok else "error",
                              t("settingsResetStorageSuccess" if ok else "settingsResetStorageError"))
                self.close()
        dialog.connect("response", response)
        dialog.present(self)


class ExportDialog(Adw.Dialog):
    """export.jsx: choose folders (a folder selects its subfolders) and whether to add settings."""

    def __init__(self, controller):
        super().__init__()
        self.c = controller
        t = controller.t
        self.set_title(t("settingsExport"))
        self.set_content_width(380)
        self.set_content_height(520)
        header = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label=t("cancel"))
        cancel.connect("clicked", lambda *_: self.close())
        header.pack_start(cancel)
        save = Gtk.Button(label=t("save"))
        save.add_css_class("suggested-action")
        save.connect("clicked", self._on_save)
        header.pack_end(save)

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup()
        self.all_button = Gtk.Button(label=t("selectAll"), valign=Gtk.Align.CENTER)
        self.all_button.add_css_class("flat")
        self.all_button.connect("clicked", self._toggle_all)
        group.set_header_suffix(self.all_button)
        self.checks = {}
        self._updating = False
        for folder, depth in library.folder_tree(controller.state["folders"]):
            row = Adw.ActionRow(title=GLib.markup_escape_text(folder.get("name") or ""))
            row.set_margin_start(depth * 18)
            check = Gtk.CheckButton(valign=Gtk.Align.CENTER)
            check.connect("toggled", self._on_check, folder["id"])
            row.add_prefix(check)
            row.set_activatable_widget(check)
            group.add(row)
            self.checks[folder["id"]] = check
        if not self.checks:
            group.set_description(t("noFoldersToExport"))
        page.add(group)
        group = Adw.PreferencesGroup()
        self.settings_row = Adw.SwitchRow(title=t("exportIncludeSettings"), active=True)
        group.add(self.settings_row)
        page.add(group)
        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.set_content(page)
        self.set_child(view)

    def _on_check(self, check, folder_id):
        if self._updating:
            return
        from ..core.state import collect_descendant_folder_ids
        self._updating = True
        for child in collect_descendant_folder_ids(self.c.state["folders"], folder_id):
            self.checks[child].set_active(check.get_active())
        self._updating = False
        self._update_all_label()

    def _selected(self):
        return [fid for fid, check in self.checks.items() if check.get_active()]

    def _update_all_label(self):
        all_on = self.checks and len(self._selected()) == len(self.checks)
        self.all_button.set_label(self.c.t("deselectAll" if all_on else "selectAll"))

    def _toggle_all(self, *_args):
        value = len(self._selected()) != len(self.checks)
        self._updating = True
        for check in self.checks.values():
            check.set_active(value)
        self._updating = False
        self._update_all_label()

    def _on_save(self, *_args):
        selected = self._selected()
        with_settings = self.settings_row.get_active()
        if not selected and not with_settings:
            return
        data = library.export_library(self.c.state.s, selected, with_settings, VERSION)
        save_json_file(self, self.c, "TypeR_Export.json", data, lambda _p: self.close())
