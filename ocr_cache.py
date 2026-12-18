"""Opt-in exact-pixel cache for the fixed Stronghold_OCR_ROI pipeline."""
from collections import OrderedDict
from copy import deepcopy
from functools import wraps
from threading import local
from time import monotonic


def install(vision):
    original = vision._run_ocr
    if getattr(original, "exact_cache", False):
        return
    state = local()

    @wraps(original)
    def read(self, context, image, rect):
        if context is None or self._custom_ocr_fn is not None or image is None:
            return original(self, context, image, rect)
        x, y, w, h = rect.to_roi()
        if (w <= 0 or h <= 0 or min(x, y) < 0 or x+w > image.shape[1]
                or y+h > image.shape[0] or w*h > 65536 or image.dtype.name != "uint8"):
            return original(self, context, image, rect)
        if getattr(state, "owner", None) is not self or state.context is not context:
            state.owner, state.context, state.entries = self, context, OrderedDict()
        entries = state.entries
        key = (image.shape, x, y, w, h)
        pixels = image[y:y+h, x:x+w].tobytes()
        prev = entries.get(key)
        if prev and monotonic() - prev[0] < 20 and prev[1] == pixels:
            entries.move_to_end(key)
            self.exact_hits = getattr(self, "exact_hits", 0) + 1
            return deepcopy(prev[2])
        boxes = original(self, context, image, rect)
        entries.pop(key, None)
        if boxes:
            entries[key] = monotonic(), pixels, deepcopy(boxes)
            if len(entries) > 48:
                entries.popitem(last=False)
        return boxes

    read.exact_cache = True
    vision._run_ocr = read
