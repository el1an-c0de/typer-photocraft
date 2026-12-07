"""Folder editor: TypeR 2.5.0's editFolder modal (app_src/components/modal/editFolder.jsx)."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ..core import library  # noqa: E402
from ..core.state import collect_descendant_folder_ids, folder_path  # noqa: E402


class FolderDialog(Adw.Dialog):
    """Edit a folder (folder given) or create one (parent_id preselected)."""

    def __init__(self, controller, folder=None, parent_id=None):
        super().__init__()
        self.c = controller
        self.folder = folder
        state = controller.state
        t = controller.t
        self.set_title(t("editFolderTitle" if folder else "createFolderTitle"))
        self.set_content_width(400)
        self.set_content_height(620)

        header = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label=t("cancel"))
        cancel.connect("clicked", lambda *_: self.close())
        header.pack_start(cancel)
        save = Gtk.Button(label=t("save"))
        save.add_css_class("suggested-action")
        save.connect("clicked", self._on_save)
        header.pack_end(save)

        self.toasts = Adw.ToastOverlay()
        page = Adw.PreferencesPage()
        self.toasts.set_child(page)
        group = Adw.PreferencesGroup()
        self.name_row = Adw.EntryRow(title=t("editFolderNameLabel"))
        self.name_row.set_text((folder or {}).get("name") or "")
        self.name_row.connect("changed", lambda *_: self.name_row.remove_css_class("error"))
        self.name_row.connect("entry-activated", self._on_save)
        group.add(self.name_row)

        # Parent: any folder but this one and its descendants.
        excluded = set()
        if folder:
            excluded = {folder["id"]} | set(collect_descendant_folder_ids(state["folders"], folder["id"]))
        tree = [(f, d) for f, d in library.folder_tree(state["folders"]) if f["id"] not in excluded]
        self.parent_ids = [None] + [f["id"] for f, _d in tree]
        labels = [t("editFolderParentRoot")] + ["    " * d + f.get("name", "") for f, d in tree]
        self.parent_row = Adw.ComboRow(title=t("editFolderParentLabel"), model=Gtk.StringList.new(labels))
        current_parent = (folder or {}).get("parentId") if folder else parent_id
        self.parent_row.set_selected(self.parent_ids.index(current_parent) if current_parent in self.parent_ids else 0)
        group.add(self.parent_row)
        page.add(group)

        # Styles in the folder, grouped by their current folder.
        group = Adw.PreferencesGroup(title=t("editFolderStyles"))
        self.checks = {}
        if not state["styles"]:
            group.set_description(t("editFolderNoStyles"))
        sections = [(t("noFolderTitle"), [s for s in state["styles"] if not s.get("folder")])]
        sections += [(" / ".join(folder_path(state["folders"], f["id"])),
                      [s for s in state["styles"] if s.get("folder") == f["id"]])
                     for f, _d in library.folder_tree(state["folders"])]
        for title, members in sections:
            if not members:
                continue
            expander = Adw.ExpanderRow(title=GLib.markup_escape_text(title))
            expander.set_expanded(bool(folder) and any(s.get("folder") == folder["id"] for s in members))
            for style in members:
                row = Adw.ActionRow(title=GLib.markup_escape_text(style["name"]))
                check = Gtk.CheckButton(valign=Gtk.Align.CENTER)
                check.set_active(bool(folder) and style.get("folder") == folder["id"])
                row.add_prefix(check)
                row.set_activatable_widget(check)
                expander.add_row(row)
                self.checks[style["id"]] = check
            group.add(expander)
        page.add(group)

        if folder:
            group = Adw.PreferencesGroup()
            delete = Gtk.Button(label=t("delete"), halign=Gtk.Align.CENTER)
            delete.add_css_class("destructive-action")
            delete.connect("clicked", self._on_delete)
            group.add(delete)
            page.add(group)

        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.set_content(self.toasts)
        self.set_child(view)
        GLib.idle_add(lambda: (self.name_row.grab_focus(), False)[1])

    def _on_save(self, *_args):
        name = self.name_row.get_text().strip()
        if not name:
            self.name_row.add_css_class("error")
            self.toasts.add_toast(Adw.Toast(title=self.c.t("errorFolderCreation")))
            return
        parent = self.parent_ids[self.parent_row.get_selected()] if self.parent_row.get_selected() < len(
            self.parent_ids) else None
        data = {"name": name, "parentId": parent,
                "styleIds": [sid for sid, check in self.checks.items() if check.get_active()]}
        self.c.act("save_folder", data, self.folder["id"] if self.folder else None)
        self.close()

    def _on_delete(self, *_args):
        t = self.c.t
        has_children = bool(collect_descendant_folder_ids(self.c.state["folders"], self.folder["id"]))
        dialog = Adw.AlertDialog(heading=t("confirmTitle"),
                                 body=t("confirmDeleteFolderWithChildren" if has_children else "confirmDeleteFolder"))
        dialog.add_response("cancel", t("cancel"))
        dialog.add_response("permanent", t("deleteFolderAndStyles"))
        dialog.add_response("delete", t("delete"))
        dialog.set_response_appearance("permanent", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def response(_d, answer):
            if answer in ("delete", "permanent"):
                self.c.act("delete_folder", self.folder["id"], answer == "permanent")
                self.close()
        dialog.connect("response", response)
        dialog.present(self)
