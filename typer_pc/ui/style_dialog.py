"""Style editor: TypeR 2.5.0's editStyle modal (app_src/components/modal/editStyle.jsx).

The dialog edits a deep copy of the style. Widgets are filled from it by _load() (also after
"Copy layer style") and written back by _collect() on save, keeping every field TypeR stores
even when PhotoCraft has no use for it (diacXOffset, hangingRoman...).
"""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk, Pango  # noqa: E402

from ..core import library, styles  # noqa: E402
from .style_preview import StylePreview, font_description  # noqa: E402

_KERNS = [("metricsKern", "editStyleMetricsKern"), ("opticalKern", "editStyleOpticalKern")]
_ANTIALIAS = [("antiAliasNone", "editStyleAANone"), ("antiAliasSharp", "editStyleAASharp"),
              ("antiAliasCrisp", "editStyleAACrisp"), ("antiAliasStrong", "editStyleAAStrong"),
              ("antiAliasSmooth", "editStyleAASmooth")]
_UNITS = {"pixelsUnit": "px", "pointsUnit": "pt", "millimetersUnit": "mm"}
# (label, tooltip key, kind, key, on value, off value)
_TOGGLES = [
    ("B", "editStyleBold", "text", "syntheticBold", True, False),
    ("I", "editStyleItalic", "text", "syntheticItalic", True, False),
    ("TT", "editStyleCapital", "text", "fontCaps", "allCaps", None),
    ("Tt", "editStyleSmall", "text", "fontCaps", "smallCaps", None),
    ("x²", "editStyleSuper", "text", "baseline", "superScript", "normal"),
    ("x₂", "editStyleSub", "text", "baseline", "subScript", "normal"),
    ("U", "editStyleUnderline", "text", "underline", "underlineOnLeftInVertical", "underlineOff"),
    ("S", "editStyleStrike", "text", "strikethrough", "xHeightStrikethroughOn", "strikethroughOff"),
]
_PARAGRAPH_TOGGLES = [
    ("format-justify-left-symbolic", "editStyleAlignLeft", "alignment", "left", None),
    ("format-justify-center-symbolic", "editStyleAlignCenter", "alignment", "center", None),
    ("format-justify-right-symbolic", "editStyleAlignRight", "alignment", "right", None),
    ("¬", "editStyleHyphen", "hyphenate", True, False),
    ("„", "editStyleHanging", "hangingRoman", True, False),
]
PREFIX_PRESETS = ["#FFA6A4", "#FDD4BB", "#FFF3B0", "#CDFDD3", "#BEDADC", "#C2F2FF", "#C3C9FF", "#F6D5FF"]


def _rgba(hex_color):
    rgba = Gdk.RGBA()
    rgba.parse(hex_color)
    return rgba


def _hex(rgba):
    return "#%02X%02X%02X" % (round(rgba.red * 255), round(rgba.green * 255), round(rgba.blue * 255))


def _spin(lower, upper, step, digits=0):
    spin = Gtk.SpinButton.new_with_range(lower, upper, step)
    spin.set_digits(digits)
    spin.set_valign(Gtk.Align.CENTER)
    spin.set_width_chars(6)
    return spin


def _color_button():
    button = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False))
    button.set_valign(Gtk.Align.CENTER)
    return button


def _label_factory(markup_of=None):
    """List item factory; markup_of(item, position) gives Pango markup (e.g. the name in its own font)."""
    factory = Gtk.SignalListItemFactory()

    def setup(_f, item):
        item.set_child(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=24))

    def bind(_f, item):
        name = item.get_item().get_string()
        label = item.get_child()
        markup = markup_of(name, item.get_position()) if markup_of else None
        if markup:
            label.set_markup(markup)
        else:
            label.set_text(name)
    factory.connect("setup", setup)
    factory.connect("bind", bind)
    return factory


class StyleDialog(Adw.Dialog):
    """Edit an existing style (style given) or create one (style None; folder preselected)."""

    def __init__(self, controller, style=None, folder=None, on_saved=None):
        super().__init__()
        self.c = controller
        self.on_saved = on_saved
        self.creating = style is None
        self.style = styles.ensure_style(style or styles.new_style("", folder=folder))  # a deep copy
        if not self.style.get("stroke"):
            self.style["stroke"] = styles.get_default_stroke()
        self.faces = []
        self._loading = False
        self._preview_pending = False
        t = controller.t
        self.set_title(t("createStyleTitle" if self.creating else "editStyleTitle"))
        self.set_content_width(400)
        self.set_content_height(720)

        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        header.set_show_start_title_buttons(False)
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

        # -- name, folder, copy
        group = Adw.PreferencesGroup()
        self.name_row = Adw.EntryRow(title=t("editStyleNameLabel"))
        self.name_row.connect("changed", lambda *_: self.name_row.remove_css_class("error"))
        group.add(self.name_row)
        self.folder_ids = [None] + [f["id"] for f, _d in library.folder_tree(controller.state["folders"])]
        labels = [t("noFolderTitle")] + ["    " * d + f.get("name", "") for f, d in
                                         library.folder_tree(controller.state["folders"])]
        self.folder_row = Adw.ComboRow(title=t("editStyleFolderLabel"), model=Gtk.StringList.new(labels))
        group.add(self.folder_row)
        copy_row = Adw.ActionRow(title=t("editStyleCopyLabel"), subtitle=t("editStyleCopyDescr"))
        copy_row.set_subtitle_lines(3)
        self.copy_button = Gtk.Button(label=t("editStyleCopyButton"), valign=Gtk.Align.CENTER)
        self.copy_button.connect("clicked", self._on_copy)
        copy_row.add_suffix(self.copy_button)
        group.add(copy_row)
        page.add(group)

        # -- font
        group = Adw.PreferencesGroup()
        self.family_row = Adw.ActionRow(title=t("fontFamily"))
        self.family_list = Gtk.StringList.new(list(controller.fonts or []))
        self.family_drop = Gtk.DropDown(model=self.family_list, valign=Gtk.Align.CENTER)
        self.family_drop.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        self.family_drop.set_enable_search(True)
        self.family_drop.set_search_match_mode(Gtk.StringFilterMatchMode.SUBSTRING)
        self.family_drop.set_size_request(170, -1)
        self.family_drop.set_factory(_label_factory())
        self.family_drop.set_list_factory(_label_factory(
            lambda name, _pos: '<span font_family="%s" size="large">%s</span>' % (
                GLib.markup_escape_text(name), GLib.markup_escape_text(name))))
        self.family_drop.connect("notify::selected", self._on_family)
        self.family_row.add_suffix(self.family_drop)
        group.add(self.family_row)
        self.face_row = Adw.ActionRow(title=t("fontStyle"))
        self.face_list = Gtk.StringList()
        self.face_drop = Gtk.DropDown(model=self.face_list, valign=Gtk.Align.CENTER)
        self.face_drop.set_factory(_label_factory())
        self.face_drop.set_list_factory(_label_factory(self._face_markup))
        self.face_drop.connect("notify::selected", self._queue_preview)
        self.face_row.add_suffix(self.face_drop)
        group.add(self.face_row)

        step = controller.state.get("styleSizeStep") or 0.1
        self.size_row = Adw.ActionRow(title=t("editStyleFontSize"))
        self.size = _spin(0, 5000, step, 2)
        self.size_row.add_suffix(self.size)
        group.add(self.size_row)
        self.leading_row = Adw.ActionRow(title=t("editStyleFontLeading"), subtitle="0 = auto")
        self.leading = _spin(0, 5000, 0.1, 2)
        self.leading.connect("value-changed", lambda *_: self.autolead_row.set_visible(self.leading.get_value() == 0))
        self.leading_row.add_suffix(self.leading)
        group.add(self.leading_row)
        self.autolead_row = Adw.ActionRow(title=t("editStyleAutoleading"), subtitle="%")
        self.autolead = _spin(0, 500, 1)
        self.autolead_row.add_suffix(self.autolead)
        group.add(self.autolead_row)
        row = Adw.ActionRow(title=t("editStyleAutoKern"))
        self.kern = Gtk.DropDown.new_from_strings([t(k) for _v, k in _KERNS] + [t("editStyleManualKern")])
        self.kern.set_valign(Gtk.Align.CENTER)
        row.add_suffix(self.kern)
        group.add(row)
        row = Adw.ActionRow(title=t("editStyleTracking"))
        self.tracking = _spin(-1000, 10000, 10)
        row.add_suffix(self.tracking)
        group.add(row)
        row = Adw.ActionRow(title=t("editStyleVerticalScale"), subtitle="%")
        self.vscale = _spin(0, 1000, 1)
        row.add_suffix(self.vscale)
        group.add(row)
        row = Adw.ActionRow(title=t("editStyleHorizontalScale"), subtitle="%")
        self.hscale = _spin(0, 1000, 1)
        row.add_suffix(self.hscale)
        group.add(row)
        self.shift_row = Adw.ActionRow(title=t("editStyleBaselineShift"))
        self.shift = _spin(-1000, 1000, 0.1, 2)
        self.shift_row.add_suffix(self.shift)
        group.add(self.shift_row)
        row = Adw.ActionRow(title=t("editStyleTextColor"))
        self.color = _color_button()
        row.add_suffix(self.color)
        group.add(row)
        # Middle East (no PhotoCraft equivalent: kept in the JSON for TypeR)
        self.me_rows = []
        for key, label in (("diacXOffset", "editStyleDiacXOffset"), ("markYDistFromBaseline", "editStyleMarkYOffset")):
            row = Adw.ActionRow(title=t(label))
            spin = _spin(-1000, 1000, 1)
            row.add_suffix(spin)
            row.set_visible(bool(controller.state.get("middleEast")))
            group.add(row)
            self.me_rows.append((key, spin))
        row = Adw.ActionRow(title=t("editStyleAntiAlias"))
        self.antialias = Gtk.DropDown.new_from_strings([t(k) for _v, k in _ANTIALIAS] + [t("editStyleAAOther")])
        self.antialias.set_valign(Gtk.Align.CENTER)
        row.add_suffix(self.antialias)
        group.add(row)
        page.add(group)

        # -- character / paragraph toggles
        group = Adw.PreferencesGroup()
        box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=8, homogeneous=True,
                          column_spacing=4, row_spacing=4)
        self.toggles = []
        for label, tip, kind, key, on, off in _TOGGLES:
            button = Gtk.ToggleButton(label=label, tooltip_text=t(tip))
            button.connect("toggled", self._on_toggle, key, on)
            box.append(button)
            self.toggles.append((button, kind, key, on, off))
        for icon, tip, key, on, off in _PARAGRAPH_TOGGLES:
            button = Gtk.ToggleButton(tooltip_text=t(tip))
            if icon.endswith("-symbolic"):
                button.set_icon_name(icon)
            else:
                button.set_label(icon)
            button.connect("toggled", self._on_toggle, key, on)
            box.append(button)
            self.toggles.append((button, "paragraph", key, on, off))
        group.add(box)
        page.add(group)

        # -- prefixes, stroke
        group = Adw.PreferencesGroup(title=t("editStylePrefixesLabel"), description=t("editStylePrefixesDescr"))
        self.prefix_row = Adw.EntryRow(title="; ")
        group.add(self.prefix_row)
        row = Adw.ActionRow(title=t("editStylePrefixColorLabel"))
        self.prefix_color = _color_button()
        row.add_suffix(self.prefix_color)
        group.add(row)
        presets = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=8,
                              homogeneous=True, margin_top=4)
        for color in PREFIX_PRESETS:
            chip = Gtk.Button(tooltip_text=color)
            chip.set_child(Gtk.Label(use_markup=True, label='<span foreground="%s" size="large">●</span>' % color))
            chip.add_css_class("flat")
            chip.connect("clicked", lambda _b, c=color: self.prefix_color.set_rgba(_rgba(c)))
            presets.append(chip)
        group.add(presets)
        page.add(group)
        group = Adw.PreferencesGroup(title=t("editStyleStrokeLabel"))
        row = Adw.ActionRow(title=t("editStyleStrokeSize"), subtitle="px · 0 = off")
        self.stroke_size = _spin(0, 250, 1, 1)
        row.add_suffix(self.stroke_size)
        group.add(row)
        row = Adw.ActionRow(title=t("editStyleStrokeColor"))
        self.stroke_color = _color_button()
        row.add_suffix(self.stroke_color)
        group.add(row)
        page.add(group)

        if not self.creating:
            group = Adw.PreferencesGroup()
            delete = Gtk.Button(label=t("delete"), halign=Gtk.Align.CENTER)
            delete.add_css_class("destructive-action")
            delete.connect("clicked", self._on_delete)
            group.add(delete)
            page.add(group)

        line = controller.state.get("currentLine") or {}
        self.preview = StylePreview(line.get("text") if not line.get("ignore") else "",
                                    bool(controller.state.get("interpretMarkdown")))
        for spin in (self.size, self.leading, self.autolead, self.tracking, self.vscale, self.hscale,
                     self.shift, self.stroke_size):
            spin.connect("value-changed", self._queue_preview)
        for button in (self.color, self.stroke_color):
            button.connect("notify::rgba", self._queue_preview)
        for button, *_rest in self.toggles:
            button.connect("toggled", self._queue_preview)

        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.add_top_bar(self.preview)
        view.set_content(self.toasts)
        self.set_child(view)
        self._load()
        if self.creating:
            GLib.idle_add(lambda: (self.name_row.grab_focus(), False)[1])

    # -- load / collect ---------------------------------------------------------------
    def _load(self):
        self._loading = True
        st = self.style
        ts = styles.text_style(st)
        ps = styles.paragraph_style(st)
        layer_text = st["textProps"]["layerText"]
        unit = _UNITS.get(st["textProps"].get("typeUnit"), "px")
        self.name_row.set_text(st.get("name") or "")
        folder = st.get("folder") or None
        self.folder_row.set_selected(self.folder_ids.index(folder) if folder in self.folder_ids else 0)

        family = styles.family_in(ts, self.c.fonts or [])
        self.family_row.set_subtitle("")
        if not family:
            family = ts.get("fontName") or ""
            self.family_row.set_subtitle("⚠ %s — %s" % (family, self.c.t("warningFontNotInstalled")))
        self._select_family(family)
        self._load_faces(family, ts.get("fontPostScriptName"), ts.get("fontStyleName"))

        self.size_row.set_subtitle(unit)
        self.size.set_value(ts.get("size") or 0)
        self.leading_row.set_subtitle("%s · 0 = auto" % unit)
        self.leading.set_value(ts.get("leading") or 0 if ts.get("autoLeading") is False or ts.get("leading") else 0)
        self.autolead.set_value(round((ps.get("autoLeadingPercentage") or 1.2) * 100))
        self.autolead_row.set_visible(self.leading.get_value() == 0)
        kerns = [k for k, _l in _KERNS]
        self.kern.set_selected(kerns.index(ts.get("autoKern")) if ts.get("autoKern") in kerns
                               else len(kerns) if ts.get("autoKern") == "manual" else 0)
        self.tracking.set_value(ts.get("tracking") or 0)
        self.vscale.set_value(round(ts.get("verticalScale") or 100))
        self.hscale.set_value(round(ts.get("horizontalScale") or 100))
        self.shift_row.set_subtitle(unit)
        self.shift.set_value(ts.get("baselineShift") or 0)
        self.color.set_rgba(_rgba(styles.rgb_to_hex(ts.get("color"))))
        for key, spin in self.me_rows:
            spin.set_value(ts.get(key) if isinstance(ts.get(key), (int, float)) else
                           (100 if key == "markYDistFromBaseline" else 0))
        aas = [a for a, _l in _ANTIALIAS]
        aa = layer_text.get("antiAlias") or "antiAliasNone"
        self.antialias.set_selected(aas.index(aa) if aa in aas else len(aas))
        for button, kind, key, on, _off in self.toggles:
            source = ts if kind == "text" else ps
            button.set_active(source.get(key) == on)
        self.prefix_row.set_text("; ".join(st.get("prefixes") or []))
        self.prefix_color.set_rgba(_rgba(st.get("prefixColor") or styles.DEFAULT_PREFIX_COLOR))
        stroke = st.get("stroke") or {}
        size = stroke.get("size") or 0
        self.stroke_size.set_value(size if (stroke.get("enabled") or size > 0) else 0)
        self.stroke_color.set_rgba(_rgba(styles.rgb_to_hex(stroke.get("color") or {"r": 255, "g": 255, "b": 255})))
        self._loading = False
        self._queue_preview()

    # -- preview -----------------------------------------------------------------------
    def _queue_preview(self, *_args):
        if not self._preview_pending:
            self._preview_pending = True
            GLib.idle_add(self._update_preview)

    def _selected_face(self):
        index = self.face_drop.get_selected()
        if self.faces and index != Gtk.INVALID_LIST_POSITION and index < len(self.faces):
            return self.faces[index]
        return None

    def _face_markup(self, name, position):
        face = self.faces[position] if position < len(self.faces) else None
        if not face:
            return None
        desc = font_description(face.get("family") or self._selected_family(), face.get("style"),
                                face.get("weight"))
        return '<span font_desc="%s" size="large">%s</span>' % (
            GLib.markup_escape_text(desc.to_string()), GLib.markup_escape_text(name))

    def _update_preview(self):
        self._preview_pending = False
        ts = styles.text_style(self.style)
        face = self._selected_face()
        family = (face or {}).get("family") or self._selected_family() or ts.get("fontName") or ""
        face_style = (face or {}).get("style") or ("" if face else ts.get("fontStyleName") or "")
        toggles = {}
        for button, _kind, key, on, _off in self.toggles:
            if button.get_active():
                toggles[key] = on
        stroke = self.stroke_size.get_value()
        self.preview.update(
            family=family, face=face_style, weight=(face or {}).get("weight"),
            size=self.size.get_value() * styles.px_per_unit(self.style),
            leading=self.leading.get_value() * styles.px_per_unit(self.style),
            autolead=self.autolead.get_value(), tracking=self.tracking.get_value(),
            hscale=self.hscale.get_value(), vscale=self.vscale.get_value(),
            shift=self.shift.get_value() * styles.px_per_unit(self.style),
            color=_hex(self.color.get_rgba()), bold=bool(toggles.get("syntheticBold")),
            italic=bool(toggles.get("syntheticItalic")), caps=toggles.get("fontCaps"),
            baseline=toggles.get("baseline", "normal"), underline="underline" in toggles,
            strike="strikethrough" in toggles, align=toggles.get("alignment", "center"),
            stroke=stroke, stroke_color=_hex(self.stroke_color.get_rgba()))
        return False

    def _collect(self):
        st = self.style
        ts = styles.text_style(st)
        ps = styles.paragraph_style(st)
        layer_text = st["textProps"]["layerText"]
        family = self._selected_family()
        index = self.face_drop.get_selected()
        face = self.faces[index] if self.faces and index != Gtk.INVALID_LIST_POSITION and index < len(self.faces) else None
        if face:
            ts["fontPostScriptName"] = face.get("postscriptName") or ts.get("fontPostScriptName")
            ts["fontStyleName"] = face.get("style") or "Regular"
            ts["fontName"] = styles.font_full_name(face.get("family") or family, ts["fontStyleName"])
        elif family and family != styles.family_in(ts, self.c.fonts or []) and family in (self.c.fonts or []):
            ts.update(fontName=family, fontPostScriptName=family, fontStyleName="Regular")
        size = round(self.size.get_value(), 2)
        ts["size"] = size or None
        if size:
            ts["impliedFontSize"] = size
        leading = round(self.leading.get_value(), 2)
        ts["autoLeading"] = not leading  # changeLeading
        if leading:
            ts["leading"] = leading
        else:
            ts.pop("leading", None)
            percent = int(self.autolead.get_value())
            if percent:
                ps["autoLeadingPercentage"] = percent / 100  # changeAutoleading
        kern = self.kern.get_selected()
        if kern < len(_KERNS):
            ts["autoKern"] = _KERNS[kern][0]
        ts["tracking"] = int(self.tracking.get_value())
        ts["verticalScale"] = int(self.vscale.get_value()) or 100
        ts["horizontalScale"] = int(self.hscale.get_value()) or 100
        ts["baselineShift"] = round(self.shift.get_value(), 2)
        ts["color"] = styles.hex_to_rgb(_hex(self.color.get_rgba()))
        for key, spin in self.me_rows:
            ts[key] = int(spin.get_value())
        aa = self.antialias.get_selected()
        if aa < len(_ANTIALIAS):
            layer_text["antiAlias"] = _ANTIALIAS[aa][0]
        for button, kind, key, on, off in self.toggles:
            source = ts if kind == "text" else ps
            if button.get_active():
                source[key] = on
            elif source.get(key) == on:
                source[key] = off
        rgb = styles.hex_to_rgb(_hex(self.stroke_color.get_rgba()))
        stroke_size = round(self.stroke_size.get_value(), 1)
        stroke_size = int(stroke_size) if stroke_size == int(stroke_size) else stroke_size
        st["stroke"] = dict(st.get("stroke") or styles.get_default_stroke(), size=stroke_size,
                            enabled=stroke_size > 0, color={"r": rgb["red"], "g": rgb["green"], "b": rgb["blue"]})
        st["prefixes"] = styles.parse_prefixes(self.prefix_row.get_text())
        st["prefixColor"] = _hex(self.prefix_color.get_rgba())
        st["folder"] = self.folder_ids[self.folder_row.get_selected()] if self.folder_row.get_selected() < len(
            self.folder_ids) else None
        st["name"] = self.name_row.get_text().strip()

    def _on_toggle(self, button, key, on):
        if self._loading or not button.get_active():
            return
        # Mutually exclusive groups: caps, baseline and alignment have one value at a time.
        for other, _kind, other_key, other_on, _off in self.toggles:
            if other is not button and other_key == key and other_on != on:
                other.set_active(False)

    # -- fonts -------------------------------------------------------------------------
    def _select_family(self, family):
        fonts = self.c.fonts or []
        if family and family not in fonts:
            # Keep a missing font selectable, at the top of the list.
            if self.family_list.get_n_items() == len(fonts):
                self.family_list.splice(0, 0, [family])
            else:
                self.family_list.splice(0, 1, [family])
            index = 0
        else:
            offset = self.family_list.get_n_items() - len(fonts)
            index = fonts.index(family) + offset if family in fonts else Gtk.INVALID_LIST_POSITION
        self._loading_family = True
        self.family_drop.set_selected(index)
        self._loading_family = False

    def _selected_family(self):
        item = self.family_drop.get_selected_item()
        return item.get_string() if item else ""

    def _on_family(self, *_args):
        if getattr(self, "_loading_family", False):
            return
        self.family_row.set_subtitle("")
        self._load_faces(self._selected_family(), None, None)
        self._queue_preview()

    def _load_faces(self, family, ps_name, style_name):
        self.faces = []
        self.face_list.splice(0, self.face_list.get_n_items(), [])
        if not family or family not in (self.c.fonts or []):
            if style_name:
                self.face_list.splice(0, 0, ["[%s]" % style_name])
            return

        def got(faces):
            if family != self._selected_family():
                return  # the user picked another family meanwhile
            self.faces = faces
            self.face_list.splice(0, self.face_list.get_n_items(),
                                  [f.get("style") or f.get("postscriptName") or "?" for f in faces])
            index = None
            for i, face in enumerate(faces):
                if ps_name and face.get("postscriptName") == ps_name:
                    index = i
                    break
            # The style's own face first, then a regular one.
            for names in ((style_name or "").lower(),), ("regular", "book", "normal", "roman"):
                if index is not None:
                    break
                for i, face in enumerate(faces):
                    if (face.get("style") or "").lower() in names:
                        index = i
                        break
            if faces:
                self.face_drop.set_selected(index or 0)
            self._queue_preview()
        self.c.font_faces(family, got)

    # -- actions -----------------------------------------------------------------------
    def _on_copy(self, *_args):
        self.copy_button.set_sensitive(False)

        def done(result, error):
            self.copy_button.set_sensitive(True)
            if error is not None:
                self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(self.c.error_text(error))))
                return
            err, data = result
            if err:
                key = {"doc": "errorNoDocument", "layer": "errorNoTextLayer"}.get(err)
                self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(self.c.t(key) if key else err)))
                return
            self._collect()  # keep name, folder and prefixes typed so far
            self.style["textProps"] = data["textProps"]
            if data.get("stroke"):
                self.style["stroke"] = data["stroke"]
            self._load()
        self.c.submit(self.c.host.read_active_text_style, done)

    def _on_save(self, *_args):
        self._collect()
        if not self.style["name"]:
            self.name_row.add_css_class("error")
            self.name_row.grab_focus()
            self.toasts.add_toast(Adw.Toast(title=self.c.t("errorStyleCreation")))
            return
        self.style["edited"] = int(GLib.get_real_time() / 1000)
        self.c.save_style(self.style, None if self.creating else self.style["id"])
        if self.on_saved:
            self.on_saved(self.style)
        self.close()

    def _on_delete(self, *_args):
        dialog = Adw.AlertDialog(heading=self.c.t("delete"), body=self.c.t("confirmDeleteStyle"))
        dialog.add_response("cancel", self.c.t("cancel"))
        dialog.add_response("delete", self.c.t("delete"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def response(_d, answer):
            if answer == "delete":
                self.c.act("delete_style", self.style["id"])
                self.close()
        dialog.connect("response", response)
        dialog.present(self)
