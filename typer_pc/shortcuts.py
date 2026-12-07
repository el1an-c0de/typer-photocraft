"""Global shortcuts through the XDG desktop portal (org.freedesktop.portal.GlobalShortcuts).

TypeR 2.5.0 polls the keyboard every 50 ms from ExtendScript; on Wayland no app may read the
keyboard while another window has the focus. The GlobalShortcuts portal is the supported way:
the app lists its shortcuts with a preferred key, the desktop (KDE) asks the user to accept or
change them once, and sends `Activated` when one is pressed, whatever window has the focus.

An app that is not a Flatpak must first tell the portal who it is
(org.freedesktop.host.portal.Registry.Register) with the id of an installed .desktop file;
tools/install.sh installs io.github.typer.PhotoCraft.desktop for that.
"""
import logging
import os
import random
import string

from gi.repository import Gio, GLib

log = logging.getLogger("typer.shortcuts")

BUS_NAME = "org.freedesktop.portal.Desktop"
OBJECT_PATH = "/org/freedesktop/portal/desktop"
IFACE = "org.freedesktop.portal.GlobalShortcuts"
REQUEST_IFACE = "org.freedesktop.portal.Request"

# (id = app action, locale key of its label, preferred trigger in the XDG shortcuts format).
# TypeR's defaults use modifier-only combinations (Win+Ctrl), which desktops do not accept:
# each gets a key.
SHORTCUTS = (
    ("paste", "createLayer", "LOGO+CTRL+v"),
    ("apply", "applyLine", "LOGO+SHIFT+v"),
    ("insert", "shortcut_insertText", "LOGO+ALT+v"),
    ("center", "shortcut_center", "LOGO+ALT+c"),
    ("next", "shortcut_next", "LOGO+CTRL+n"),
    ("prev", "shortcut_previous", "LOGO+CTRL+b"),
    ("size-up", "shortcut_increase", "LOGO+CTRL+plus"),
    ("size-down", "shortcut_decrease", "LOGO+CTRL+minus"),
    ("next-page", "shortcut_nextPage", "LOGO+CTRL+Page_Down"),
    ("multi", "shortcut_toggleMultiBubble", "CTRL+ALT+m"),
)


_registered = False  # once per process


def _token():
    return "typer_" + "".join(random.choice(string.ascii_lowercase) for _ in range(10))


class GlobalShortcuts:
    """Owns one portal session. on_activated(action_id) runs on the GLib main loop."""

    def __init__(self, app_id, t, on_activated, on_status=None):
        self.app_id = app_id
        self.t = t
        self.on_activated = on_activated
        self.on_status = on_status or (lambda text: None)
        self.bus = None
        self.session = None
        self.bound = {}      # id -> trigger description given by the desktop
        self.available = None
        self._subs = []

    # -- plumbing ------------------------------------------------------------------
    def _connect(self):
        if self.bus is None:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        return self.bus

    def _request(self, method, args, signature, token, done):
        """Call a portal method that answers with a Request; done(code, results)."""
        bus = self._connect()
        sender = bus.get_unique_name()[1:].replace(".", "_")
        path = "%s/request/%s/%s" % (OBJECT_PATH, sender, token)
        holder = {}

        def response(_conn, _sender, _path, _iface, _signal, params):
            bus.signal_unsubscribe(holder["id"])
            code, results = params.unpack()
            done(code, results)
        holder["id"] = bus.signal_subscribe(BUS_NAME, REQUEST_IFACE, "Response", path, None,
                                            Gio.DBusSignalFlags.NO_MATCH_RULE, response)

        def finished(conn, result):
            try:
                conn.call_finish(result)
            except GLib.Error as e:
                bus.signal_unsubscribe(holder["id"])
                log.warning("portal %s failed: %s", method, e.message)
                self.on_status(e.message)
                done(2, {})
        bus.call(BUS_NAME, OBJECT_PATH, IFACE, method, GLib.Variant(signature, args), None,
                 Gio.DBusCallFlags.NONE, -1, None, finished)

    # -- public ------------------------------------------------------------------------
    def is_available(self):
        """True if the desktop offers the GlobalShortcuts portal."""
        if self.available is None:
            try:
                bus = self._connect()
                reply = bus.call_sync(BUS_NAME, OBJECT_PATH, "org.freedesktop.DBus.Properties", "Get",
                                      GLib.Variant("(ss)", (IFACE, "version")), None,
                                      Gio.DBusCallFlags.NONE, 2000, None)
                self.available = reply.unpack()[0] >= 1
            except GLib.Error as e:
                log.info("no GlobalShortcuts portal: %s", e.message)
                self.available = False
        return self.available

    def register_app(self):
        """Host apps must name themselves before their first portal call (portal >= 1.19)."""
        global _registered
        if "FLATPAK_ID" in os.environ or _registered:
            return
        _registered = True
        try:
            self._connect().call_sync(BUS_NAME, OBJECT_PATH, "org.freedesktop.host.portal.Registry", "Register",
                                      GLib.Variant("(sa{sv})", (self.app_id, {})), None,
                                      Gio.DBusCallFlags.NONE, 2000, None)
        except GLib.Error as e:
            # Older portals have no registry; a second Register in the same process also fails.
            log.info("portal registry: %s", e.message)

    def start(self, done=None):
        """Create the session and bind TypeR's shortcuts. The first time, the desktop shows its
        own dialog to accept or change them. done(ok) when finished."""
        if not self.is_available():
            if done:
                done(False)
            return
        self.register_app()
        self._subscribe()

        def created(code, results):
            if code != 0 or "session_handle" not in results:
                self.on_status(self.t("shortcutsPortalFailed"))
                if done:
                    done(False)
                return
            self.session = results["session_handle"]
            self._bind(done)
        self._create(created)

    def _create(self, created):
        token = _token()
        self._request("CreateSession", ({"handle_token": GLib.Variant("s", token),
                                         "session_handle_token": GLib.Variant("s", _token())},),
                      "(a{sv})", token, created)

    def _bind(self, done):
        shortcuts = [(sid, {"description": GLib.Variant("s", self.t(key)),
                            "preferred_trigger": GLib.Variant("s", trigger)})
                     for sid, key, trigger in SHORTCUTS]
        token = _token()

        def bound(code, results):
            if code == 0:
                self.bound = {sid: (props.get("trigger_description") or "")
                              for sid, props in results.get("shortcuts", [])}
                self.on_status("")
            else:
                self.on_status(self.t("shortcutsPortalCancelled"))
            if done:
                done(code == 0)
        self._request("BindShortcuts", (self.session, shortcuts, "", {"handle_token": GLib.Variant("s", token)}),
                      "(oa(sa{sv})sa{sv})", token, bound)

    def configure(self):
        """Open the desktop's own settings for TypeR's shortcuts (portal version 2)."""
        if not self.session:
            return False
        try:
            self._connect().call_sync(BUS_NAME, OBJECT_PATH, IFACE, "ConfigureShortcuts",
                                      GLib.Variant("(osa{sv})", (self.session, "", {})), None,
                                      Gio.DBusCallFlags.NONE, 5000, None)
            return True
        except GLib.Error as e:
            log.warning("ConfigureShortcuts: %s", e.message)
            return False

    def stop(self):
        if self.session:
            try:
                self._connect().call_sync(BUS_NAME, self.session, "org.freedesktop.portal.Session", "Close",
                                          None, None, Gio.DBusCallFlags.NONE, 2000, None)
            except GLib.Error:
                pass
        for sub in self._subs:
            self.bus.signal_unsubscribe(sub)
        self._subs = []
        self.session = None
        self.bound = {}

    def _subscribe(self):
        if self._subs:
            return
        bus = self._connect()

        def activated(_conn, _sender, _path, _iface, _signal, params):
            session, shortcut_id, _timestamp, _options = params.unpack()
            if session == self.session:
                self.on_activated(shortcut_id)
        self._subs.append(bus.signal_subscribe(BUS_NAME, IFACE, "Activated", OBJECT_PATH, None,
                                               Gio.DBusSignalFlags.NONE, activated))

        def changed(_conn, _sender, _path, _iface, _signal, params):
            session, shortcuts = params.unpack()
            if session == self.session:
                self.bound = {sid: (props.get("trigger_description") or "") for sid, props in shortcuts}
                self.on_status("")
        self._subs.append(bus.signal_subscribe(BUS_NAME, IFACE, "ShortcutsChanged", OBJECT_PATH, None,
                                               Gio.DBusSignalFlags.NONE, changed))
