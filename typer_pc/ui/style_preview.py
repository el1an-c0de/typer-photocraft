"""Live preview of a text style for the style editor.

TypeR has no preview in its style modal; this port adds one because a font name alone says
little. It draws the sample text with Pango/Cairo the way PhotoCraft will set it: font family and
face, colour, faux bold/italic, caps, super/subscript, underline, strikethrough, tracking, leading,
horizontal/vertical scale, baseline shift, alignment and an outside stroke. The size is scaled to
fit the preview (stroke, tracking, leading and shift keep their proportion to the size), so it
shows how the style looks, not how big it is on the page.
"""
import re

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gtk, Pango, PangoCairo  # noqa: E402

from ..core import markdown  # noqa: E402

SAMPLE_TEXT = "Aa Bb Cc 0123 ¡¿?!"
_PAD = 12
_MIN_PX, _MAX_PX = 16, 40

# Face names → CSS weights (fonts name their faces freely: "SemiBold", "Demi", "Heavy"...).
_WEIGHTS = [("thin", 100), ("hairline", 100), ("extralight", 200), ("ultralight", 200), ("light", 300),
            ("semilight", 350), ("book", 400), ("regular", 400), ("normal", 400), ("medium", 500),
            ("semibold", 600), ("demibold", 600), ("demi", 600), ("extrabold", 800), ("ultrabold", 800),
            ("bold", 700), ("black", 900), ("heavy", 900), ("ultra", 900)]


def face_weight(face_style, weight=None):
    if isinstance(weight, (int, float)) and weight > 0:
        return int(weight)
    name = re.sub(r"[\s_-]", "", (face_style or "").lower())
    for word, value in _WEIGHTS:
        if word in name:
            return value
    return 400


def face_is_italic(face_style):
    name = (face_style or "").lower()
    return "italic" in name or "oblique" in name


def font_description(family, face_style=None, weight=None, size_px=None):
    desc = Pango.FontDescription()
    if family:
        desc.set_family(family)
    desc.set_weight(Pango.Weight(face_weight(face_style, weight)))
    if face_is_italic(face_style):
        desc.set_style(Pango.Style.ITALIC)
    name = (face_style or "").lower()
    if "condensed" in name or "narrow" in name:
        desc.set_stretch(Pango.Stretch.CONDENSED)
    elif "expanded" in name or "extended" in name:
        desc.set_stretch(Pango.Stretch.EXPANDED)
    if size_px:
        desc.set_absolute_size(size_px * Pango.SCALE)
    return desc


def _luminance(rgb):
    r, g, b = rgb
    return 0.299 * r + 0.587 * g + 0.114 * b


def _parse_hex(color):
    color = (color or "#000000").lstrip("#")
    try:
        return tuple(int(color[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return 0.0, 0.0, 0.0


class StylePreview(Gtk.DrawingArea):
    """Call update(**params) whenever a field changes; see _defaults for the parameters."""

    def __init__(self, text="", markdown_enabled=True, height=130):
        super().__init__()
        self.set_content_height(height)
        self.set_hexpand(True)
        self.set_margin_start(12)
        self.set_margin_end(12)
        self.set_margin_top(6)
        self.set_margin_bottom(6)
        text = (text or "").strip()
        self.text = text if len(text) >= 3 else SAMPLE_TEXT
        self.markdown = markdown_enabled
        self.params = self._defaults()
        self.set_draw_func(self._draw)

    @staticmethod
    def _defaults():
        return dict(family="", face="", weight=None, size=12.0, leading=0.0, autolead=120, tracking=0,
                    hscale=100, vscale=100, shift=0.0, color="#000000", bold=False, italic=False, caps=None,
                    baseline="normal", underline=False, strike=False, align="center", stroke=0.0,
                    stroke_color="#FFFFFF")

    def update(self, **params):
        self.params.update(params)
        self.queue_draw()

    # -- layout --------------------------------------------------------------------------
    def _text_and_attrs(self, p, size_px):
        """Plain text plus the attributes for the whole text and for Markdown runs."""
        runs = (markdown.parse_markdown_runs(self.text)["runs"] if self.markdown
                else [{"text": self.text}])
        text = ""
        attrs = Pango.AttrList()
        for run in runs:
            chunk = run["text"].upper() if p["caps"] == "allCaps" else run["text"]
            start = len(text.encode("utf-8"))
            text += chunk
            end = len(text.encode("utf-8"))
            for flag, attr in (("bold", lambda: Pango.attr_weight_new(Pango.Weight.BOLD)),
                               ("italic", lambda: Pango.attr_style_new(Pango.Style.ITALIC))):
                if run.get(flag):
                    a = attr()
                    a.start_index, a.end_index = start, end
                    attrs.insert(a)
        if p["tracking"]:  # Photoshop tracking is in 1/1000 em
            attrs.insert(Pango.attr_letter_spacing_new(int(p["tracking"] / 1000 * size_px * Pango.SCALE)))
        if p["underline"]:
            attrs.insert(Pango.attr_underline_new(Pango.Underline.SINGLE))
        if p["strike"]:
            attrs.insert(Pango.attr_strikethrough_new(True))
        if p["baseline"] in ("superScript", "subScript"):
            sup = p["baseline"] == "superScript"
            attrs.insert(Pango.attr_baseline_shift_new(
                Pango.BaselineShift.SUPERSCRIPT if sup else Pango.BaselineShift.SUBSCRIPT))
            attrs.insert(Pango.attr_font_scale_new(
                Pango.FontScale.SUPERSCRIPT if sup else Pango.FontScale.SUBSCRIPT))
        if p["shift"]:
            attrs.insert(Pango.attr_rise_new(int(p["shift"] * self._k * Pango.SCALE)))
        return text, attrs

    def _layout(self, cr, p, size_px, width):
        weight = face_weight(p["face"], p["weight"])
        desc = font_description(p["family"], p["face"], weight, size_px)
        if p["bold"]:
            desc.set_weight(Pango.Weight(max(weight + 300, 700) if weight < 700 else 900))
        if p["italic"]:
            desc.set_style(Pango.Style.ITALIC)
        if p["caps"] == "smallCaps":
            desc.set_variant(Pango.Variant.SMALL_CAPS)
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(desc)
        layout.set_width(int(width * Pango.SCALE))
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_alignment({"left": Pango.Alignment.LEFT, "right": Pango.Alignment.RIGHT}.get(
            p["align"], Pango.Alignment.CENTER))
        # Pango's default line height is about 1.2 em, Photoshop's auto leading 120 %.
        ratio = (p["leading"] / p["size"]) if p["leading"] and p["size"] else (p["autolead"] or 120) / 100
        layout.set_line_spacing(max(0.1, ratio / 1.2))
        text, attrs = self._text_and_attrs(p, size_px)
        layout.set_text(text, -1)
        layout.set_attributes(attrs)
        return layout

    # -- drawing ---------------------------------------------------------------------------
    def _draw(self, _area, cr, width, height):
        p = self.params
        text_rgb = _parse_hex(p["color"])
        stroke_rgb = _parse_hex(p["stroke_color"])
        stroke = p["stroke"] or 0
        # A white bubble, unless that would hide the text or its stroke.
        bg = (1, 1, 1)
        if stroke and _luminance(stroke_rgb) > 0.6:
            bg = (0.55, 0.55, 0.55)
        elif not stroke and _luminance(text_rgb) > 0.6:
            bg = (0.2, 0.2, 0.2)
        radius = 16
        cr.new_sub_path()
        cr.arc(width - radius, radius, radius, -1.5708, 0)
        cr.arc(width - radius, height - radius, radius, 0, 1.5708)
        cr.arc(radius, height - radius, radius, 1.5708, 3.1416)
        cr.arc(radius, radius, radius, 3.1416, 4.7124)
        cr.close_path()
        cr.set_source_rgb(*bg)
        cr.fill_preserve()
        cr.set_source_rgba(0, 0, 0, 0.25)
        cr.set_line_width(1)
        cr.stroke()

        size = p["size"] or 12
        hs = max(p["hscale"] or 100, 1) / 100
        vs = max(p["vscale"] or 100, 1) / 100
        avail_w, avail_h = width - 2 * _PAD, height - 2 * _PAD
        if avail_w <= 10 or avail_h <= 10:
            return
        size_px = min(max(size, _MIN_PX), _MAX_PX)
        for _attempt in range(4):  # shrink until the text fits the bubble
            self._k = size_px / size
            margin = min(stroke * self._k, 8)
            layout = self._layout(cr, p, size_px, (avail_w - 2 * margin) / hs)
            _ink, logical = layout.get_pixel_extents()
            text_h = (logical.height + 2 * margin) * vs
            if text_h <= avail_h or size_px <= 6:
                break
            size_px = max(6, size_px * avail_h / text_h * 0.98)

        cr.save()
        cr.rectangle(_PAD / 2, _PAD / 2, width - _PAD, height - _PAD)
        cr.clip()
        cr.translate(_PAD + margin * hs, _PAD + (avail_h - logical.height * vs) / 2 - logical.y * vs)
        cr.scale(hs, vs)
        if stroke:
            cr.new_path()
            cr.move_to(0, 0)
            PangoCairo.layout_path(cr, layout)
            cr.set_source_rgb(*stroke_rgb)
            cr.set_line_width(2 * margin)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            cr.stroke()
        cr.move_to(0, 0)
        cr.set_source_rgb(*text_rgb)
        PangoCairo.show_layout(cr, layout)
        cr.restore()
