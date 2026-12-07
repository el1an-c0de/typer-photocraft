"""GTK application. Its actions (app.paste, app.next, ...) are exported on D-Bus by GApplication,
which is how `typer-pc <action>` (bound to global desktop shortcuts) reaches the running app.
With the "global shortcuts" option the app also binds them itself through the desktop portal
(typer_pc.shortcuts)."""
import logging
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib  # noqa: E402

from . import APP_ID  # noqa: E402
from .controller import Controller  # noqa: E402
from .shortcuts import GlobalShortcuts  # noqa: E402

# action name -> controller method; the names are the ones `typer-pc` accepts
ACTIONS = {
    "paste": "paste",
    "next": "next_line",
    "prev": "prev_line",
    "apply": "apply",
    "insert": "insert_text",
    "center": "center",
    "size-up": ("change_size", 1),
    "size-down": ("change_size", -1),
    "next-page": "next_page",
    "multi": "toggle_multi_bubble",
}
POLL_MS = 200  # previewBlock.jsx checks the selection every 200 ms in multi-bubble mode
RECONNECT_SECONDS = 5


class TyperApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.controller = None
        self.window = None
        self.shortcuts = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.controller = Controller(schedule=GLib.idle_add)
        for name, method in ACTIONS.items():
            action = Gio.SimpleAction.new(name, None)
            name_, *args = method if isinstance(method, tuple) else (method,)
            action.connect("activate", lambda _a, _p, m=name_, a=tuple(args): getattr(self.controller, m)(*a))
            self.add_action(action)
        show = Gio.SimpleAction.new("show", None)
        show.connect("activate", lambda *_: self.activate())
        self.add_action(show)
        # In-window keys (TypeR: Ctrl+Enter = next line). Global keys go through typer-pc.
        self.set_accels_for_action("app.paste", ["<Control><Shift>Return"])
        self.set_accels_for_action("app.next", ["<Control>Return", "<Control>Down"])
        self.set_accels_for_action("app.prev", ["<Control>Up"])
        self.set_accels_for_action("app.apply", ["<Control><Alt>Return"])
        self.set_accels_for_action("app.next-page", ["<Shift><Control>Page_Down"])
        self.set_accels_for_action("app.multi", ["<Control><Alt>m"])
        self.set_accels_for_action("app.center", ["<Control><Alt>c"])
        self.set_accels_for_action("app.size-up", ["<Control><Shift>plus", "<Control><Shift>KP_Add"])
        self.set_accels_for_action("app.size-down", ["<Control><Shift>minus", "<Control><Shift>KP_Subtract"])
        self.shortcuts = GlobalShortcuts(APP_ID, self.controller.t, self._on_global_shortcut,
                                         self._on_shortcuts_status)
        self.controller.portal_shortcuts = self.shortcuts
        if self.controller.option("globalShortcuts", False):
            GLib.idle_add(lambda: (self.shortcuts.start(), False)[1])
        self.controller.listeners.append(self._on_controller)
        self.controller.check_connection()
        GLib.timeout_add_seconds(RECONNECT_SECONDS, self._retry)
        GLib.timeout_add(POLL_MS, self._poll)

    def _on_controller(self, kind):
        if kind == "language" and self.window is not None:
            # TypeR reloads the panel after a language change: rebuild the window.
            old, self.window = self.window, None
            self.activate()
            old.destroy()

    def _on_global_shortcut(self, action_id):
        if self.lookup_action(action_id):
            self.activate_action(action_id, None)

    def _on_shortcuts_status(self, text):
        self.controller.shortcuts_status = text
        self.controller.changed()

    def do_shutdown(self):
        if self.shortcuts:
            self.shortcuts.stop()
        Adw.Application.do_shutdown(self)

    def _poll(self):
        self.controller.poll_selection()
        return True

    def _retry(self):
        if self.controller.connected is False:
            self.controller.check_connection()
        return True

    def do_activate(self):
        if self.window is None:
            from .ui.window import MainWindow
            self.window = MainWindow(self, self.controller)
        self.window.present()


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    GlobalShortcuts(APP_ID, str, None).register_app()  # no-op if __main__ already did it
    return TyperApp().run(argv if argv is not None else sys.argv)
