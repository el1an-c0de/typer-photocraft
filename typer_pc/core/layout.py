"""Paste geometry of TypeR 2.5.0 (app_src/host.js), as pure functions.

Bounds here are TypeR dicts: {"top","left","right","bottom","width","height","xMid","yMid"}.
PhotoCraft reports a selection as [x, y, w, h] and type bounds as [x0, y0, x1, y1].
"""

_DEFAULT_SELECTION_SCALE = 0.9
_MIN_TEXTBOX_WIDTH = 10
_DEFAULT_ADJUST_SEQUENCE = [-5, -5, -5, -5, -5, -5, 5, 5, 5, 5, 5, 5]
_MIN_SELECTION_AREA = 200  # host.js _checkSelection: width * height < 200 -> "smallSelection"
_MAX_MODIFY_RADIUS = 500   # PhotoCraft select.modify.* accepts radius 1..500


def bounds_from_xywh(rect):
    if not rect:
        return None
    x, y, w, h = rect
    return {"left": x, "top": y, "right": x + w, "bottom": y + h, "width": w, "height": h,
            "xMid": x + w / 2, "yMid": y + h / 2}


def bounds_from_x0y0x1y1(rect):
    if not rect:
        return None
    x0, y0, x1, y1 = rect
    return bounds_from_xywh([x0, y0, x1 - x0, y1 - y0])


def clamp_adjust_amount(bounds, amount):
    """_clampAdjustAmount: keep at least 2 px per side when contracting."""
    if not bounds or amount >= 0:
        return amount
    max_contract = int((min(bounds["width"], bounds["height"]) / 2 - 1) // 1)
    if max_contract <= 0:
        return 0
    return -min(abs(amount), max_contract)


def adjust_plan(pre_expand_amount, adjustments=None):
    """Signed radii of _getAdjustedSelectionBoundsSequence: expand then contract by the text
    size (smoothing), then the adjust sequence. Every negative amount is clamped with
    clamp_adjust_amount against the bounds before it; positive ones are not."""
    adjustments = _DEFAULT_ADJUST_SEQUENCE if adjustments is None else adjustments
    steps = []
    if pre_expand_amount and pre_expand_amount > 0:
        steps += [pre_expand_amount, -pre_expand_amount]
    return steps + list(adjustments)


def fallback_sequence(bounds, adjustments=None):
    """_getAdjustedSelectionBoundsSequenceFallback (no pre-expansion)."""
    adjustments = _DEFAULT_ADJUST_SEQUENCE if adjustments is None else adjustments
    current = bounds
    for amount in adjustments:
        current = fallback_adjust(current, clamp_adjust_amount(current, amount))
        if not current:
            break
    return current


def fallback_adjust(bounds, amount):
    """_getAdjustedSelectionBoundsFallback: rectangle grow/shrink."""
    if not bounds or amount == 0:
        return bounds
    delta = abs(amount)
    if amount < 0:
        if bounds["width"] <= delta * 2 or bounds["height"] <= delta * 2:
            return None
        return bounds_from_xywh([bounds["left"] + delta, bounds["top"] + delta,
                                 bounds["width"] - 2 * delta, bounds["height"] - 2 * delta])
    left = max(bounds["left"] - delta, 0)
    top = max(bounds["top"] - delta, 0)
    return bounds_from_xywh([left, top, bounds["right"] + delta - left, bounds["bottom"] + delta - top])


def is_small(bounds):
    return not bounds or bounds["width"] * bounds["height"] < _MIN_SELECTION_AREA


def calculate_selection_dimensions(selection, padding):
    """_calculateSelectionDimensions: text box of 90 % of the width, minus the padding."""
    if not selection:
        return {"width": 0, "height": 0}
    width = selection["width"] * _DEFAULT_SELECTION_SCALE
    if padding > 0:
        width = max(width - padding * 2, _MIN_TEXTBOX_WIDTH)
    return {"width": width, "height": selection["height"]}


def content_box_height(text_bounds, text_size_px):
    """_resizeTextBoxToContent: box height = laid-out height + text size + 2."""
    return text_bounds["height"] + text_size_px + 2


def centre_offset(selection, bounds):
    """_positionLayerWithinSelection: move that puts the layer's centre on the selection's."""
    return selection["xMid"] - bounds["xMid"], selection["yMid"] - bounds["yMid"]
