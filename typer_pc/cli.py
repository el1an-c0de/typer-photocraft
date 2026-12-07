"""`typer-pc <action>`: trigger an action of the running TypeR window.

Meant for global desktop shortcuts (KDE: System Settings > Shortcuts > Add New > Command), since
Wayland does not let an app read the keyboard while PhotoCraft has the focus. It calls the
org.gtk.Actions interface that GApplication exports on the session bus.
"""
import os
import subprocess
import sys

from . import APP_ID

ACTIONS = ("paste", "next", "prev", "apply", "insert", "center", "size-up", "size-down", "next-page", "multi", "show")
OBJECT_PATH = "/" + APP_ID.replace(".", "/")


def command_path():
    """The command to put in a desktop shortcut: typer-pc on the PATH if it is this one."""
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "typer-pc")
    import shutil
    found = shutil.which("typer-pc")
    if found and os.path.realpath(found) == os.path.realpath(here):
        return "typer-pc"
    return here


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0] not in ACTIONS:
        sys.stderr.write("usage: typer-pc {%s}\n" % "|".join(ACTIONS))
        return 2
    action = argv[0]
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib

    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    owner = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                          "NameHasOwner", GLib.Variant("(s)", (APP_ID,)), GLib.VariantType("(b)"),
                          Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
    if not owner:
        if action == "show":
            launcher = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin",
                                    "typer-photocraft")
            subprocess.Popen([launcher], start_new_session=True, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return 0
        sys.stderr.write("TypeR is not running (start it with typer-photocraft)\n")
        return 1
    bus.call_sync(APP_ID, OBJECT_PATH, "org.gtk.Actions", "Activate",
                  GLib.Variant("(sava{sv})", (action, [], {})), None, Gio.DBusCallFlags.NONE, 2000, None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
