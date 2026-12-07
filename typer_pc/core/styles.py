"""TypeR style model and its translation to PhotoCraft commands.

A style keeps TypeR's JSON shape exactly (so libraries can be exchanged with TypeR users):
    {"id", "name", "folder", "prefixes": [...], "prefixColor", "prefixesDisabled", "edited",
     "textProps": {"layerText": {"textStyleRange": [{"textStyle": {...}}],
                                 "paragraphStyleRange": [{"paragraphStyle": {...}}],
                                 "antiAlias", ...},
                   "typeUnit": "pixelsUnit"},
     "stroke": {"enabled", "size", "opacity", "position", "color": {"r","g","b"}}}

Defaults are getDefaultStyle / getDefaultStroke of TypeR 2.5.0 (app_src/utils.js, host.js).
Sizes in TypeR are pixels (typeUnit "pixelsUnit"); PhotoCraft wants points: pt = px / px_per_pt,
px_per_pt = document resolution / 72.
"""
import copy
import random
import string

DEFAULT_PREFIX_COLOR = "#FFF3B0"
FALLBACK_TEXT_SIZE = 20  # host.js: _hostState.fallbackTextSize || 20


def new_id(length=8):
    """Random base-36 id, as Math.random().toString(36).substr(2, 8)."""
    alphabet = string.digits + string.ascii_lowercase
    return "".join(random.choice(alphabet) for _ in range(length))


def get_default_text_props():
    return {
        "layerText": {
            "textGridding": "none",
            "orientation": "horizontal",
            "antiAlias": "antiAliasSmooth",
            "textStyleRange": [{
                "from": 0, "to": 100,
                "textStyle": {
                    "fontPostScriptName": "Tahoma",
                    "fontName": "Tahoma",
                    "fontStyleName": "Regular",
                    "fontScript": 0,
                    "fontTechnology": 1,
                    "fontAvailable": True,
                    "size": 14,
                    "impliedFontSize": 14,
                    "horizontalScale": 100,
                    "verticalScale": 100,
                    "autoLeading": True,
                    "tracking": 0,
                    "baselineShift": 0,
                    "impliedBaselineShift": 0,
                    "autoKern": "metricsKern",
                    "fontCaps": "normal",
                    "digitSet": "defaultDigits",
                    "diacXOffset": 0,
                    "markYDistFromBaseline": 100,
                    "otbaseline": "normal",
                    "ligature": False,
                    "altligature": False,
                    "connectionForms": False,
                    "contextualLigatures": False,
                    "baselineDirection": "withStream",
                    "color": {"red": 0, "green": 0, "blue": 0},
                },
            }],
            "paragraphStyleRange": [{
                "from": 0, "to": 100,
                "paragraphStyle": {
                    "burasagari": "burasagariNone",
                    "singleWordJustification": "justifyAll",
                    "justificationMethodType": "justifMethodAutomatic",
                    "textEveryLineComposer": False,
                    "alignment": "center",
                    "hangingRoman": True,
                    "hyphenate": True,
                },
            }],
        },
        "typeUnit": "pixelsUnit",
    }


def get_default_stroke():
    return {"enabled": False, "size": 0, "opacity": 100, "position": "outer",
            "color": {"r": 255, "g": 255, "b": 255}}


def new_style(name, folder=None, text_props=None, stroke=None, prefixes=None):
    return {
        "id": new_id(),
        "name": name,
        "folder": folder,
        "textProps": text_props or get_default_text_props(),
        "stroke": stroke or get_default_stroke(),
        "prefixes": list(prefixes or []),
        "prefixColor": DEFAULT_PREFIX_COLOR,
        "edited": None,
    }


def ensure_style(style):
    """host.js _ensureStyle: a deep copy with textProps and stroke present."""
    normalized = copy.deepcopy(style) if style else {}
    if not normalized.get("textProps") or not normalized["textProps"].get("layerText"):
        normalized["textProps"] = get_default_text_props()
    if "stroke" not in normalized:
        normalized["stroke"] = get_default_stroke()
    return normalized


def parse_prefixes(value):
    """saveStyle: prefixes from a string split on newlines or ';'."""
    if isinstance(value, list):
        return [p for p in value if p]
    if not isinstance(value, str):
        return []
    import re
    return [p.strip() for p in re.split(r"(?:\r?\n|;)", value) if p.strip()]


# -- accessors ----------------------------------------------------------------

def text_style(style):
    try:
        return style["textProps"]["layerText"]["textStyleRange"][0]["textStyle"]
    except (KeyError, IndexError, TypeError):
        return {}


def paragraph_style(style):
    try:
        return style["textProps"]["layerText"]["paragraphStyleRange"][0]["paragraphStyle"]
    except (KeyError, IndexError, TypeError):
        return {}


def style_size(style):
    size = text_style(style).get("size")
    return size if isinstance(size, (int, float)) else None


def scaled_style(style, text_scale):
    """hotkeys.jsx: global textScale (%) multiplies size and a non-auto leading."""
    if not style or not text_scale:
        return style
    style = copy.deepcopy(style)
    ts = text_style(style)
    if isinstance(ts.get("size"), (int, float)):
        ts["size"] *= text_scale / 100
    if isinstance(ts.get("leading"), (int, float)) and ts.get("leading"):
        ts["leading"] *= text_scale / 100
    return style


def rgb_to_hex(rgb):
    rgb = rgb or {}
    r = rgb.get("red", rgb.get("r", 0))
    g = rgb.get("green", rgb.get("g", 0))
    b = rgb.get("blue", rgb.get("b", 0))
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v or 0)))) for v in (r, g, b))


def hex_to_rgb(value):
    value = (value or "#000000").lstrip("#")
    return {"red": int(value[0:2], 16), "green": int(value[2:4], 16), "blue": int(value[4:6], 16)}


def font_label(style):
    ts = text_style(style)
    name = ts.get("fontName") or ts.get("fontPostScriptName") or "?"
    style_name = ts.get("fontStyleName")
    if (style_name and style_name.lower() not in ("regular", "book", "normal")
            and not name.lower().endswith(" " + style_name.lower())):
        name += " " + style_name
    return name


# -- translation to PhotoCraft --------------------------------------------------

_ALIGN = {
    "left": "left", "center": "center", "right": "right",
    "justifyLeft": "justify", "justifyCenter": "justifyCenter",
    "justifyRight": "justifyRight", "justifyAll": "justifyAll",
}
_KERN = {"metricsKern": "metrics", "opticalKern": "optical", "noKern": "off"}
_CAPS = {"allCaps": "all", "smallCaps": "small", "normal": "normal"}
_BASELINE = {"superScript": "superscript", "subScript": "subscript", "normal": "normal"}
_ANTIALIAS = {
    "antiAliasNone": "none", "antiAliasSharp": "sharp", "antiAliasCrisp": "crisp",
    "antiAliasStrong": "strong", "antiAliasSmooth": "smooth",
    "antiAliasPlatformLCD": "smooth", "antiAliasPlatformGray": "smooth",
}


def _px_to_pt(value, px_per_pt):
    return round(value / px_per_pt, 4)


# Styles made in TypeR's editor are in pixels, but a style copied from a Photoshop layer keeps the
# layer's descriptor unit (jamText getLayerText), usually points.
_MM_PER_PT = 25.4 / 72


def px_per_unit(style, px_per_pt=1.0):
    unit = ((style or {}).get("textProps") or {}).get("typeUnit") or "pixelsUnit"
    if unit == "pointsUnit":
        return px_per_pt
    if unit == "millimetersUnit":
        return px_per_pt / _MM_PER_PT
    return 1.0


def style_size_px(style, px_per_pt=1.0):
    """Font size of the style in document pixels, or None."""
    size = style_size(style)
    return size * px_per_unit(style, px_per_pt) if size else None


# -- fonts ----------------------------------------------------------------------

_REGULAR_FACES = ("regular", "book", "normal", "roman", "medium")


def font_full_name(family, face_style):
    """Photoshop's font.name, which TypeR stores in fontName: "Arial Bold", or "Arial" for the
    regular face. PhotoCraft only reports family + style, so the name is rebuilt from them."""
    if not face_style or face_style.lower() in _REGULAR_FACES[:3]:
        return family
    return "%s %s" % (family, face_style)


def font_family_candidates(ts):
    """Families to look up for a textStyle: fontName, then fontName without its style name,
    then fontName losing words from the end ("Anime Ace 2.0 BB Bold" -> ... -> "Anime")."""
    name = (ts.get("fontName") or "").strip()
    out = []

    def add(value):
        value = value.strip()
        if value and value not in out:
            out.append(value)
    add(name)
    style_name = (ts.get("fontStyleName") or "").strip()
    if style_name and name.lower().endswith(" " + style_name.lower()):
        add(name[:-len(style_name) - 1])
    words = name.split()
    for n in range(len(words) - 1, 0, -1):
        add(" ".join(words[:n]))
    if not out and ts.get("fontPostScriptName"):
        add(ts["fontPostScriptName"].split("-")[0])
    return out


def family_in(ts, families):
    """The first candidate family present in `families` (a set or list), or None."""
    pool = families if isinstance(families, (set, frozenset, dict)) else set(families or [])
    for candidate in font_family_candidates(ts):
        if candidate in pool:
            return candidate
    return None


def to_photocraft(style, px_per_pt=1.0, fallback_size=None):
    """Translate a TypeR style into PhotoCraft parameters.

    Returns {"character": {...}, "paragraph": {...}, "antialias": str, "stroke": {...} | None,
             "size_px": float}. Character + paragraph keys are accepted by type.setStyle; the
    character keys and "align" also by type.create.
    """
    style = ensure_style(style)
    ts = text_style(style)
    ps = paragraph_style(style)
    char = {}
    font = ts.get("fontPostScriptName") or ts.get("fontName")
    if font:
        char["font"] = font
    unit = px_per_unit(style, px_per_pt)
    size_px = ts.get("size") * unit if isinstance(ts.get("size"), (int, float)) else None
    if not size_px:
        size_px = fallback_size if fallback_size else FALLBACK_TEXT_SIZE
    char["size"] = _px_to_pt(size_px, px_per_pt)
    # editStyle.jsx stores a manual leading in "leading" and deletes it for auto leading.
    leading = ts.get("leading")
    char["leading"] = (_px_to_pt(leading * unit, px_per_pt) if isinstance(leading, (int, float)) and leading
                       else "auto")
    if isinstance(ts.get("tracking"), (int, float)):
        char["tracking"] = ts["tracking"]
    for key in ("horizontalScale", "verticalScale"):
        if isinstance(ts.get(key), (int, float)):
            char[key] = ts[key]
    if isinstance(ts.get("baselineShift"), (int, float)):
        char["baselineShift"] = _px_to_pt(ts["baselineShift"] * unit, px_per_pt)
    char["fauxBold"] = bool(ts.get("syntheticBold"))
    char["fauxItalic"] = bool(ts.get("syntheticItalic"))
    char["underline"] = bool(ts.get("underline")) and ts.get("underline") != "underlineOff"
    char["strikethrough"] = bool(ts.get("strikethrough")) and ts.get("strikethrough") != "strikethroughOff"
    char["caps"] = _CAPS.get(ts.get("fontCaps") or "normal", "normal")
    char["baseline"] = _BASELINE.get(ts.get("baseline") or "normal", "normal")
    kern = _KERN.get(ts.get("autoKern") or "metricsKern")
    if kern:
        char["kerning"] = kern
    char["ligatures"] = bool(ts.get("ligature"))
    char["discretionaryLigatures"] = bool(ts.get("altligature"))
    char["color"] = rgb_to_hex(ts.get("color") or {"red": 0, "green": 0, "blue": 0})

    para = {}
    align = _ALIGN.get(ps.get("alignment") or "left")
    if align:
        para["align"] = align
    para["hyphenate"] = bool(ps.get("hyphenate"))
    if isinstance(ps.get("autoLeadingPercentage"), (int, float)):
        para["autoLeading"] = round(ps["autoLeadingPercentage"] * 100, 2)

    stroke = None
    st = style.get("stroke") or {}
    # host.js _setLayerStroke: skipped only when size <= 0 and enabled !== true.
    if st and ((st.get("size") or 0) > 0 or st.get("enabled") is True):
        stroke = {
            "size": st.get("size") or 3,  # host.js: stroke.size || 3
            "position": "outside",       # TypeR forces an outer stroke
            "color": rgb_to_hex(st.get("color")),
            "opacity": st.get("opacity") or 100,
        }
    antialias = _ANTIALIAS.get(style["textProps"]["layerText"].get("antiAlias") or "antiAliasSmooth", "smooth")
    return {"character": char, "paragraph": para, "antialias": antialias, "stroke": stroke,
            "size_px": size_px}


# -- translation from PhotoCraft (copy the style of a text layer) -----------------------

_FROM_CAPS = {"allcaps": "allCaps", "smallcaps": "smallCaps"}
_FROM_BASELINE = {"superscript": "superScript", "subscript": "subScript"}
_FROM_KERN = {"metrics": "metricsKern", "optical": "opticalKern", "off": "noKern", "none": "noKern"}
_FROM_ALIGN = {"left": "left", "center": "center", "right": "right", "justify": "justifyLeft",
               "justifyleft": "justifyLeft", "justifycenter": "justifyCenter",
               "justifyright": "justifyRight", "justifyall": "justifyAll"}
_FROM_ANTIALIAS = {"none": "antiAliasNone", "sharp": "antiAliasSharp", "crisp": "antiAliasCrisp",
                   "strong": "antiAliasStrong", "smooth": "antiAliasSmooth"}
_FROM_STROKE_POSITION = {"outside": "outer"}


def _pc_color(color):
    """PhotoCraft {"mode": "Rgb", "c": [r, g, b, _]} (0..1) -> TypeR {"red","green","blue"}."""
    c = (color or {}).get("c") or [0, 0, 0]
    if (color or {}).get("mode", "Rgb") != "Rgb" or len(c) < 3:
        return {"red": 0, "green": 0, "blue": 0}
    return {"red": round(c[0] * 255), "green": round(c[1] * 255), "blue": round(c[2] * 255)}


def _num(value, digits=2):
    value = round(float(value), digits)
    return int(value) if value == int(value) else value


def from_photocraft(info, face_style=None, stroke_params=None):
    """getActiveLayerText of host.js for PhotoCraft: a TypeR {"textProps", "stroke"} from
    `type.info` of a text layer (first run and paragraph, as editStyle.jsx copyLayerStyle keeps)
    and the stroke effect params of the Layer Style dialog. Sizes are stored in pixels."""
    props = get_default_text_props()
    layer_text = props["layerText"]
    ts = layer_text["textStyleRange"][0]["textStyle"]
    ps = layer_text["paragraphStyleRange"][0]["paragraphStyle"]
    run = ((info.get("runs") or [{}])[0]).get("style") or {}
    para = ((info.get("paragraphs") or [{}])[0]).get("style") or {}
    px_per_pt = info.get("pxPerPt") or 1.0

    family = run.get("font_family") or ts["fontName"]
    face_style = face_style or run.get("font_style") or ("Bold" if (run.get("weight") or 400) >= 600 else "Regular")
    ts["fontName"] = font_full_name(family, face_style)
    ts["fontPostScriptName"] = run.get("postscript_name") or family
    ts["fontStyleName"] = face_style
    if isinstance(run.get("size_pt"), (int, float)):
        ts["size"] = ts["impliedFontSize"] = _num(run["size_pt"] * px_per_pt)
    if isinstance(run.get("leading_pt"), (int, float)) and run["leading_pt"]:
        ts["autoLeading"] = False
        ts["leading"] = _num(run["leading_pt"] * px_per_pt)
    else:
        ts["autoLeading"] = True
    if isinstance(para.get("auto_leading"), (int, float)) and abs(para["auto_leading"] - 1.2) > 1e-4:
        ps["autoLeadingPercentage"] = _num(para["auto_leading"], 3)
    ts["tracking"] = _num(run.get("tracking") or 0)
    ts["horizontalScale"] = _num((run.get("horizontal_scale") or 1) * 100)
    ts["verticalScale"] = _num((run.get("vertical_scale") or 1) * 100)
    ts["baselineShift"] = ts["impliedBaselineShift"] = _num((run.get("baseline_shift_pt") or 0) * px_per_pt)
    ts["autoKern"] = _FROM_KERN.get((run.get("kerning") or "metrics").lower(), "metricsKern")
    ts["fontCaps"] = _FROM_CAPS.get((run.get("caps") or "").lower(), "normal")
    baseline = _FROM_BASELINE.get((run.get("baseline") or "").lower())
    if baseline:
        ts["baseline"] = baseline
    if run.get("faux_bold"):
        ts["syntheticBold"] = True
    if run.get("faux_italic"):
        ts["syntheticItalic"] = True
    if run.get("underline"):
        ts["underline"] = "underlineOnLeftInVertical"
    if run.get("strikethrough"):
        ts["strikethrough"] = "xHeightStrikethroughOn"
    ts["ligature"] = bool(run.get("ligatures"))
    ts["altligature"] = bool(run.get("discretionary_ligatures"))
    ts["color"] = _pc_color(run.get("color"))
    ps["alignment"] = _FROM_ALIGN.get((para.get("align") or "left").lower(), "left")
    ps["hyphenate"] = bool(para.get("hyphenate"))
    layer_text["antiAlias"] = _FROM_ANTIALIAS.get((info.get("antialias") or "smooth").lower(), "antiAliasSmooth")

    stroke = None
    if stroke_params:
        rgb = hex_to_rgb(stroke_params.get("color") or "#ffffff")
        stroke = {
            "enabled": True,
            "position": _FROM_STROKE_POSITION.get(stroke_params.get("position"), "other"),
            "size": _num(stroke_params.get("size") or 0),
            "opacity": _num(stroke_params.get("opacity") if stroke_params.get("opacity") is not None else 100),
            "color": {"r": rgb["red"], "g": rgb["green"], "b": rgb["blue"]},
        }
    return {"textProps": props, "stroke": stroke}
