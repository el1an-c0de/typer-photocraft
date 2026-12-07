import sys

# Name TypeR to the desktop portal before GTK is imported: importing Gtk opens the display,
# which already talks to the settings portal, and the registry only accepts the first call.
from . import APP_ID
from .shortcuts import GlobalShortcuts

GlobalShortcuts(APP_ID, str, None).register_app()

from .app import main  # noqa: E402

sys.exit(main())
