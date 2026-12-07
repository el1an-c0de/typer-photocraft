"""PhotoCraft adapter: the equivalent of TypeR 2.5.0's app_src/host.js.

Each public method returns (error_code, info). error_code is "" on success, or one of TypeR's
codes ("doc", "noSelection", "smallSelection", "layer") or "error: <message>". All document
edits of one operation share a `coalesce` key, so PhotoCraft records them as one history step
(the equivalent of suspendHistory).
"""
import itertools
import logging
import os
import time

from ..core import layout, markdown, styles
from .client import ControlError, NotConnected, PhotoCraftClient, cmd

PHOTOCRAFT_APP_ID = "ai.storyteller.photocraft"
log = logging.getLogger("typer.host")

_MODIFY_LABELS = ("Expand Selection", "Contract Selection")
_TEXT_KINDS = ("type", "text")
_counter = itertools.count(1)


def _coalesce_key(kind):
    return "typer-%s-%d-%d" % (kind, int(time.time()), next(_counter))


def _int_radius(value):
    return max(1, min(layout._MAX_MODIFY_RADIUS, int(round(abs(value)))))


class PhotoCraftHost:
    def __init__(self, client=None):
        self.client = client or PhotoCraftClient()
        self._faces = {}  # family -> set of PostScript names, or None if the family is missing

    # -- status --------------------------------------------------------------------
    def check(self):
        """'' when connected, else a human-readable reason."""
        try:
            self.client.call("engine.execute", {"command": "session.inspect", "params": {}})
            return ""
        except (NotConnected, ControlError) as e:
            return str(e)

    @staticmethod
    def photocraft_running():
        """True if PhotoCraft (native or Flatpak: both are visible in /proc) is running, maybe
        without the control channel. photocraft-cli is a different process name."""
        try:
            entries = os.listdir("/proc")
        except OSError:
            return False
        for pid in entries:
            if not pid.isdigit():
                continue
            try:
                with open("/proc/%s/comm" % pid, "r") as f:
                    if f.read().strip() == "photocraft":
                        return True
            except OSError:
                continue
        return False

    def inspect(self):
        """document.inspect of the active document, or None without a document."""
        rep = self.client.batch([cmd("document.inspect")])[0]
        return rep.result if rep.ok else None

    # -- fonts -----------------------------------------------------------------------
    def font_available(self, style):
        """True if the style's font exists in PhotoCraft. PhotoCraft silently draws a missing
        font with a fallback, so TypeR must check it itself."""
        ts = styles.text_style(style)
        ps_name = ts.get("fontPostScriptName")
        candidates = styles.font_family_candidates(ts)
        if not candidates:
            return True
        for family in candidates:
            names = self._family_faces(family)
            if names is None:
                continue
            if not ps_name or ps_name in names:
                return True
        return False

    def _family_faces(self, family):
        """PostScript names of a family (cached), or None if PhotoCraft does not have it."""
        if family not in self._faces:
            rep = self.client.batch([cmd("type.fonts", family=family)])[0]
            faces = rep.result.get("faces") if rep.ok and isinstance(rep.result, dict) else None
            self._faces[family] = {f.get("postscriptName") for f in faces} if faces else None
        return self._faces[family]

    def font_families(self):
        result = self.client.run("type.fonts")
        return sorted(result.get("families") or [], key=str.casefold)

    def font_faces(self, family):
        """Faces of a family ({"postscriptName", "style", ...}), without duplicates (a font
        installed twice is listed twice)."""
        result = self.client.run("type.fonts", family=family)
        faces, seen = [], set()
        for face in result.get("faces") or []:
            key = face.get("postscriptName") or face.get("style")
            if key not in seen:
                seen.add(key)
                faces.append(face)
        return faces

    def forget_fonts(self):
        self._faces.clear()

    # -- copy style from a layer (host.js getActiveLayerText) -------------------------
    def read_active_text_style(self):
        """(error, {"textProps", "stroke"}) of the active text layer; error "doc" without a
        document, "layer" if the active layer is not a text layer."""
        replies = self.client.batch([cmd("document.inspect"), cmd("layer.list", flat=True)])
        if not replies[0].ok or not replies[1].ok:
            return "doc", {}
        listing = replies[1].result
        active = listing.get("activeLayer")
        layer = next((l for l in listing.get("layers") or [] if l.get("id") == active), None)
        if not layer or str(layer.get("kind", "")).lower() not in _TEXT_KINDS:
            return "layer", {}
        rep = self.client.batch([cmd("type.info", layer=active)])[0]
        if not rep.ok:
            return "layer", {}
        info = rep.result
        run = ((info.get("runs") or [{}])[0]).get("style") or {}
        face_style = None
        if run.get("font_family") and run.get("postscript_name"):
            for face in self.font_faces(run["font_family"]):
                if face.get("postscriptName") == run["postscript_name"]:
                    face_style = face.get("style")
                    break
        return "", styles.from_photocraft(info, face_style, self._stroke_params())

    def _stroke_params(self):
        """Stroke effect of the active layer, read from the Layer Style dialog (the only place
        PhotoCraft exposes effect parameters). Opening and cancelling it leaves no history."""
        opened = self.client.batch([("ui.dialog.open", {"kind": "layerStyle"})])[0]
        if not opened.ok:
            return None
        dialog_id = (opened.result or {}).get("dialog")
        try:
            ui = self.client.batch([("ui.inspect", {})])[0]
            dialogs = (ui.result or {}).get("dialogs") or [] if ui.ok else []
            for dialog in dialogs:
                if dialog_id is not None and dialog.get("id", dialog_id) != dialog_id:
                    continue
                for effect in (dialog.get("fields") or {}).get("effects") or []:
                    if effect.get("kind") == "stroke" and effect.get("on"):
                        return effect.get("params")
            return None
        finally:
            # A modal dialog left open blocks every later command: always close it.
            self.client.batch([("ui.dialog.cancel", {"dialog": dialog_id})])

    # -- selection -----------------------------------------------------------------
    def _adjusted_selection(self, doc, pre_expand):
        """_checkSelection({adjustSequence: _DEFAULT_ADJUST_SEQUENCE, preExpandAmount}).

        Runs TypeR's sequence of expand/contract on the real selection in one batch, reads the
        resulting bounds, then deletes those temporary history states, which also restores
        the user's selection. Returns (bounds or None, error code).
        """
        if not doc.get("hasSelection") or not doc.get("selectionBounds"):
            return None, "noSelection"
        original = layout.bounds_from_xywh(doc["selectionBounds"])
        plan = layout.adjust_plan(pre_expand)
        # Predict the bounds before each step to clamp contractions like TypeR does; the
        # prediction is verified against the real bounds below.
        predicted = original
        requests, used = [], []  # used: (plan amount, clamped amount)
        for planned in plan:
            amount = layout.clamp_adjust_amount(predicted, planned)
            if amount == 0:
                continue
            used.append((planned, amount))
            requests.append(cmd("select.modify.expand" if amount > 0 else "select.modify.contract",
                                radius=_int_radius(amount)))
            requests.append(cmd("document.inspect"))
            predicted = layout.fallback_adjust(predicted, amount) or predicted
        replies = self.client.batch(requests) if requests else []

        adjusted = original
        failed = False
        applied = 0
        for i in range(len(used)):
            mod, ins = replies[2 * i], replies[2 * i + 1]
            if not mod.ok or not ins.ok or not ins.result.get("hasSelection"):
                failed = True
                if mod.ok:
                    applied += 1
                break
            applied += 1
            planned, amount = used[i]
            if amount < 0 and layout.clamp_adjust_amount(adjusted, planned) != amount:
                # The real bounds differ from the prediction enough to change a clamp: the
                # result would not be TypeR's. Rare (tiny selections); use the fallback.
                failed = True
                break
            adjusted = layout.bounds_from_xywh(ins.result["selectionBounds"])
        self._drop_temporary_states(applied)
        if failed:
            adjusted = layout.fallback_sequence(original)
        if layout.is_small(adjusted):
            return None, "smallSelection"
        return adjusted, ""

    def _drop_temporary_states(self, count):
        if count <= 0:
            return
        doc = self.inspect()
        history = (doc or {}).get("history") or []
        tail = history[-count:]
        if len(tail) != count or any(label not in _MODIFY_LABELS for label in tail):
            log.warning("unexpected history tail %r, temporary selection steps kept", tail)
            return
        rep = self.client.batch([cmd("history.deleteState", state=len(history) - count)])[0]
        if not rep.ok:
            log.warning("could not delete temporary selection steps: %s", rep.error)

    # -- paste -----------------------------------------------------------------------
    def create_text_layer_in_selection(self, text, style, point_text=False, padding=0,
                                       direction=None, rich_runs=None):
        """host.js createTextLayerInSelection: a new text layer centred in the selection.

        `style` is already scaled by textScale; `text` is already stripped of Markdown, with
        `rich_runs` its bold/italic runs (or None).
        """
        doc = self.inspect()
        if doc is None:
            return "doc", {}
        px_per_pt = (doc.get("resolution") or 72.0) / 72.0
        style = styles.ensure_style(style)
        size_px = styles.style_size_px(style, px_per_pt) or styles.FALLBACK_TEXT_SIZE
        selection, error = self._adjusted_selection(doc, size_px)
        if error:
            return error, {}
        err, layer_id = self._create_layer_at(selection, text, style, px_per_pt, point_text, padding,
                                              direction, rich_runs, _coalesce_key("paste"))
        if err:
            return err, {}
        return "", {"layer": layer_id, "selection": selection}

    def create_text_layers_in_stored_selections(self, items, point_text=False, padding=0, direction=None):
        """host.js createTextLayersInStoredSelections: one layer per stored selection (their raw
        bounds, captured earlier), all in one history step ("TyperTools Multiple Paste").

        items: [(text, style, rich_runs, selection)] with styles already scaled.
        """
        doc = self.inspect()
        if doc is None:
            return "doc", {}
        if not items:
            return "noSelection", {}
        px_per_pt = (doc.get("resolution") or 72.0) / 72.0
        key = _coalesce_key("multi")
        layers = []
        for text, style, runs, selection in items:
            if not selection or not isinstance(selection.get("width"), (int, float)) \
                    or not isinstance(selection.get("height"), (int, float)):
                return "invalidSelection", {"layers": layers}
            if not text:
                continue
            dims = layout.calculate_selection_dimensions(selection, padding)
            if not dims["width"] or not dims["height"] or dims["width"] <= 0 or dims["height"] <= 0:
                return "invalidSelection", {"layers": layers}
            err, layer_id = self._create_layer_at(selection, text, styles.ensure_style(style), px_per_pt,
                                                  point_text, padding, direction, runs, key)
            if err:
                return "scriptError: " + err, {"layers": layers}
            layers.append(layer_id)
        return "", {"layers": layers}

    def _create_layer_at(self, selection, text, style, px_per_pt, point_text, padding, direction,
                         rich_runs, key):
        """_createAndSetLayerText + resize/point + _positionLayerWithinSelection. Returns
        (error, layer id)."""
        size_px = styles.style_size_px(style, px_per_pt) or styles.FALLBACK_TEXT_SIZE
        dims = layout.calculate_selection_dimensions(selection, padding)
        pc = styles.to_photocraft(style, px_per_pt)
        box = [selection["left"], selection["top"], dims["width"], dims["height"]]
        create = dict(pc["character"])
        create.update(x=box[0], y=box[1], text=text.replace("\r", ""), box=box,
                      align=pc["paragraph"].get("align", "center"), coalesce=key)
        requests = [cmd("type.create", **create)]
        para = {k: v for k, v in pc["paragraph"].items() if k != "align"}
        if direction:
            para["direction"] = direction
        if para:
            requests.append(cmd("type.setStyle", coalesce=key, **para))
        for start, end, bold, italic in markdown.runs_to_ranges(rich_runs):
            extra = {}
            if bold:
                extra["fauxBold"] = True
            if italic:
                extra["fauxItalic"] = True
            requests.append(cmd("type.setStyle", range=[start, end], coalesce=key, **extra))
        requests.append(cmd("type.edit", antialias=pc["antialias"], coalesce=key))
        if pc["stroke"]:
            requests.append(cmd("layer.layerStyle.stroke", coalesce=key, **pc["stroke"]))
        requests.append(cmd("type.info"))
        replies = self.client.batch(requests)
        if not replies[0].ok:
            return "error: " + str(replies[0].error), None
        layer_id = replies[0].result.get("layer")
        for rep in replies[1:-1]:
            if not rep.ok:
                log.warning("paste: a style step failed: %s", rep.error)
        info = replies[-1].result if replies[-1].ok else {}
        bounds = layout.bounds_from_x0y0x1y1(info.get("bounds") or replies[0].result.get("bounds"))

        if point_text:
            replies = self.client.batch([cmd("type.convertToPointText", layer=layer_id, coalesce=key),
                                         cmd("type.info", layer=layer_id)])
        else:
            height = layout.content_box_height(bounds, size_px)
            replies = self.client.batch([cmd("type.edit", layer=layer_id, box=[box[0], box[1], dims["width"], height],
                                             coalesce=key),
                                         cmd("type.info", layer=layer_id)])
        if replies[-1].ok:
            bounds = layout.bounds_from_x0y0x1y1(replies[-1].result["bounds"])
        dx, dy = layout.centre_offset(selection, bounds)
        rep = self.client.batch([cmd("layer.translate", layer=layer_id, dx=int(round(dx)), dy=int(round(dy)),
                                     coalesce=key)])[0]
        if not rep.ok:
            log.warning("paste: could not centre the layer: %s", rep.error)
        return "", layer_id

    # -- multi-bubble: selection capture ------------------------------------------------
    def current_selection(self):
        """host.js getCurrentSelection / getSelectionChanged: the raw selection bounds
        (_checkSelection with adjustAmount 0). Returns (error, bounds or None)."""
        doc = self.inspect()
        if doc is None:
            return "doc", None
        if not doc.get("hasSelection") or not doc.get("selectionBounds"):
            return "noSelection", None
        bounds = layout.bounds_from_xywh(doc["selectionBounds"])
        if layout.is_small(bounds):
            return "smallSelection", None
        return "", bounds

    # -- pages (host.js openFile) ---------------------------------------------------------
    def documents(self):
        rep = self.client.batch([cmd("session.inspect")])[0]
        return (rep.result.get("documents") or []) if rep.ok else []

    def open_page(self, path, close_path=None, save_to=None):
        """host.js openFile(path, autoClose).

        close_path: the page TypeR opened before (autoClosePSD). It is saved to `save_to` (a
        layered file: PhotoCraft cannot keep text in PNG/JPEG) when it has changes, then
        closed; if the save fails it stays open. A page that is already open is brought to
        the front instead of being opened twice.
        Returns (error, {"path": opened path, "saved": saved path or None, "closeError"}).
        """
        result = {"path": None, "saved": None, "closeError": None}
        docs = self.documents()
        if close_path and close_path != path:
            doc = next((d for d in docs if d.get("path") == close_path), None)
            if doc is not None:
                requests = [cmd("document.activate", document=doc["index"])]
                saved = True
                if doc.get("dirty"):
                    requests.append(("app.save", {"path": save_to or close_path}))
                replies = self.client.batch(requests)
                if len(replies) > 1:
                    if replies[1].ok:
                        result["saved"] = replies[1].result.get("path") or save_to
                    else:
                        saved = False
                        result["closeError"] = str(replies[1].error)
                if saved:
                    self.client.batch([cmd("file.close", document=doc["index"], save="discard")])
                docs = self.documents()
        doc = next((d for d in docs if d.get("path") == path), None)
        if doc is not None:
            rep = self.client.batch([cmd("document.activate", document=doc["index"])])[0]
            result["path"] = path
            return ("" if rep.ok else "open"), result
        rep = self.client.batch([("app.open", {"path": path})])[0]
        if not rep.ok:
            error = str(rep.error)
            return ("root" if "root" in error else "open: " + error), result
        result["path"] = rep.result.get("path") or path
        return "", result

    # -- layers ------------------------------------------------------------------------
    def _text_layers(self):
        """(error, selected text layer ids top-down, active id, all selected ids)."""
        rep = self.client.batch([cmd("layer.list", flat=True)])[0]
        if not rep.ok:
            return "doc", [], None, []
        layers = rep.result.get("layers") or []
        active = rep.result.get("activeLayer")
        kinds = {l["id"]: str(l.get("kind", "")).lower() for l in layers}
        if kinds.get(active) not in _TEXT_KINDS:
            return "layer", [], active, []
        selected = [l["id"] for l in layers if l.get("selected")]
        text_ids = [i for i in selected if kinds.get(i) in _TEXT_KINDS] or [active]
        return "", text_ids, active, selected

    def _restore_layer_selection(self, selected, active):
        """Select `selected` again with `active` as the active layer (an "add" makes the
        added layer active). Layer selection leaves no history step."""
        others = [i for i in selected if i != active]
        order = others + [active] if active in selected else others
        if not order:
            return
        requests = [cmd("layer.select", layer=order[0])]
        requests += [cmd("layer.select", layer=i, mode="add") for i in order[1:]]
        self.client.batch(requests)

    @staticmethod
    def _box_of(info):
        """Paragraph box [x, y, w, h] in document pixels, or None for point text."""
        shape = info.get("shape")
        box = shape.get("Box") if isinstance(shape, dict) else None
        if not box:
            return None
        t = info.get("transform") or [1, 0, 0, 1, 0, 0]
        return [box.get("x", 0) + t[4], box.get("y", 0) + t[5], box.get("width", 0), box.get("height", 0)]

    @staticmethod
    def _size_px(info):
        run = ((info.get("runs") or [{}])[0]).get("style") or {}
        return (run.get("size_pt") or styles.FALLBACK_TEXT_SIZE) * (info.get("pxPerPt") or 1.0)

    def _infos(self, ids):
        replies = self.client.batch([cmd("type.info", layer=i) for i in ids])
        return {i: r.result for i, r in zip(ids, replies) if r.ok}

    def _recentre(self, old_infos, key):
        """Move each layer so its centre is where it was (host.js: oldBounds.xMid - newBounds.xMid)."""
        ids = list(old_infos)
        new_infos = self._infos(ids)
        requests = []
        for i in ids:
            old = layout.bounds_from_x0y0x1y1(old_infos[i].get("bounds"))
            new = layout.bounds_from_x0y0x1y1((new_infos.get(i) or {}).get("bounds"))
            if not old or not new or not old["width"]:
                continue
            dx, dy = old["xMid"] - new["xMid"], old["yMid"] - new["yMid"]
            if round(dx) or round(dy):
                requests.append(cmd("layer.translate", layer=i, dx=int(round(dx)), dy=int(round(dy)), coalesce=key))
        if requests:
            self.client.batch(requests)

    # -- apply / insert text (host.js setActiveLayerText) -----------------------------------
    def set_active_layer_text(self, text, style, direction=None, rich_runs=None):
        """Apply text and/or style to every selected text layer, keeping each layer's centre.

        text + style = Apply ("insertStyledText"); text only = Insert text (the layer keeps
        the style of its first character); style only = apply the style (insertStyle).
        `style` is already scaled by textScale; `text` is already stripped of Markdown.
        """
        if not self.inspect():
            return "doc", {}
        error, ids, active, selected = self._text_layers()
        if error:
            return error, {}
        old = self._infos(ids)
        if not old:
            return "layer", {}
        key = _coalesce_key("apply")
        text = text.replace("\r", "").replace("\n", "") if text else text  # textKey.replace(/\n+/g, "")
        requests, stroke = [], None
        for i, info in old.items():
            if text:
                requests.append(cmd("type.edit", layer=i, text=text, coalesce=key))
            if style:
                pc = styles.to_photocraft(style, info.get("pxPerPt") or 1.0)
                params = dict(pc["character"], **pc["paragraph"])
                if styles.style_size(style) is None:
                    params.pop("size", None)  # keep the layer's size
                requests.append(cmd("type.setStyle", layer=i, coalesce=key, **params))
                stroke = pc["stroke"]
            if direction:
                requests.append(cmd("type.setStyle", layer=i, direction=direction, coalesce=key))
            if text:
                for start, end, bold, italic in markdown.runs_to_ranges(rich_runs):
                    extra = {}
                    if bold:
                        extra["fauxBold"] = True
                    if italic:
                        extra["fauxItalic"] = True
                    requests.append(cmd("type.setStyle", layer=i, range=[start, end], coalesce=key, **extra))
        failed = [r.error for r in self.client.batch(requests) if not r.ok]
        if failed:
            log.warning("apply: %d steps failed: %s", len(failed), failed[0])

        if stroke:
            # The stroke command works on the active layer only: activate each layer in turn.
            requests = []
            for i in old:
                requests += [cmd("layer.select", layer=i),
                             cmd("layer.layerStyle.stroke", coalesce=key, **stroke)]
            self.client.batch(requests)
            self._restore_layer_selection(selected, active)

        # Paragraph text: box height = laid-out height + text size + 2, width kept.
        boxes = {i: self._box_of(info) for i, info in old.items()}
        box_ids = [i for i, b in boxes.items() if b]
        if box_ids:
            new = self._infos(box_ids)
            requests = []
            for i in box_ids:
                bounds = layout.bounds_from_x0y0x1y1((new.get(i) or {}).get("bounds"))
                if not bounds:
                    continue
                size_px = styles.style_size_px(style, new[i].get("pxPerPt") or 1.0) if style else None
                height = layout.content_box_height(bounds, size_px or self._size_px(new[i]))
                x, y, w, _h = boxes[i]
                requests.append(cmd("type.edit", layer=i, box=[x, y, w, height], coalesce=key))
            if requests:
                self.client.batch(requests)
        self._recentre(old, key)
        return "", {"layers": list(old)}

    # -- center (host.js alignTextLayerToSelection) -------------------------------------
    def align_text_layer_to_selection(self, resize=False, padding=0):
        """Centre the active text layer in the selection (TypeR's smoothing included). Without
        a selection, a magic wand (tolerance 20, all layers) just left of the layer picks the
        bubble. The selection is removed afterwards, as TypeR does."""
        doc = self.inspect()
        if doc is None:
            return "doc", {}
        error, _ids, active, _selected = self._text_layers()
        if error:
            return error, {}
        info = self._infos([active]).get(active)
        if not info:
            return "layer", {}
        key = _coalesce_key("align")
        size_px = self._size_px(info)
        bounds = layout.bounds_from_x0y0x1y1(info.get("bounds"))
        selection, error = self._adjusted_selection(doc, size_px)
        wand = False
        if error == "noSelection" and bounds:
            x, y = max(bounds["left"] - 5, 0), max(bounds["yMid"], 0)
            before = len(doc.get("history") or [])
            self.client.batch([cmd("select.magicWand", x=int(x), y=int(y), tolerance=20, sampleAllLayers=True)])
            doc = self.inspect()
            selection, error = self._adjusted_selection(doc, size_px)
            # The wand only measures the bubble; TypeR deselects afterwards anyway, so drop its
            # history step too: the user had no selection and still has none.
            history = (self.inspect() or {}).get("history") or []
            if len(history) == before + 1 and history[before] == "Magic Wand":
                self.client.batch([cmd("history.deleteState", state=before)])
                wand = True
        if error:
            return error, {}
        box = self._box_of(info)
        if resize and box:
            dims = layout.calculate_selection_dimensions(selection, padding)
            left = selection["left"]
            top = selection["top"]
            self.client.batch([cmd("type.edit", layer=active, box=[left, top, dims["width"], dims["height"]],
                                   coalesce=key)])
            text_bounds = layout.bounds_from_x0y0x1y1(self._infos([active])[active]["bounds"])
            height = layout.content_box_height(text_bounds, size_px)
            self.client.batch([cmd("type.edit", layer=active, box=[left, top, dims["width"], height], coalesce=key)])
            bounds = layout.bounds_from_x0y0x1y1(self._infos([active])[active]["bounds"])
        dx, dy = layout.centre_offset(selection, bounds)
        requests = [] if wand else [cmd("select.deselect", coalesce=key)]
        requests.append(cmd("layer.translate", layer=active, dx=int(round(dx)), dy=int(round(dy)), coalesce=key))
        self.client.batch(requests)
        return "", {"layer": active, "selection": selection}

    # -- size ± (host.js changeActiveLayerTextSize) ---------------------------------------
    def change_active_layer_text_size(self, delta_pt):
        """Size of every selected text layer + delta (pt, like Photoshop's text unit); the leading
        is left alone (TypeR's fast path) and each layer keeps its centre."""
        if not self.inspect():
            return "doc", {}
        error, ids, _active, _selected = self._text_layers()
        if error:
            return error, {}
        if not delta_pt:
            return "", {}
        old = self._infos(ids)
        key = _coalesce_key("size")
        command = "type.increaseSize" if delta_pt > 0 else "type.decreaseSize"
        self.client.batch([cmd(command, layer=i, by=abs(delta_pt), coalesce=key) for i in old])
        self._recentre(old, key)
        return "", {"layers": list(old)}
