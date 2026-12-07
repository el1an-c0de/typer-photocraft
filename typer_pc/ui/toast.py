"""Toasts whose text wraps over several lines.

Adw.Toast cuts its title to one line, and TypeR's window is narrow (~420 px): long messages, such
as why PhotoCraft cannot be reached, were unreadable. A custom title label wraps instead.
"""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango  # noqa: E402


def make_toast(text, timeout=4):
    """A toast showing all of `text` (plain text, newlines kept)."""
    toast = Adw.Toast(title=" ", timeout=timeout)
    label = Gtk.Label(label=text, wrap=True, xalign=0, max_width_chars=44, selectable=False)
    label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    label.set_tooltip_text(text)
    toast.set_custom_title(label)
    return toast


def error_toast(text):
    return make_toast(text, timeout=12)
