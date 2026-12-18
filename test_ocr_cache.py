import unittest
from unittest.mock import patch
import numpy as np
from ocr_cache import install


class CacheTest(unittest.TestCase):
    def test_pixels_context_expiry(self):
        class Vision:
            calls = 0
            _custom_ocr_fn = None
            def _run_ocr(self, ctx, image, rect):
                self.calls += 1
                return [int(image[1, 1, 0])]

        class Region:
            def to_roi(self):
                return (1, 1, 2, 2)

        install(Vision)
        v, ctx, rect = Vision(), object(), Region()
        frame = np.zeros((5, 5, 3), dtype=np.uint8)
        v._run_ocr(ctx, frame, rect).clear()
        self.assertEqual(v._run_ocr(ctx, frame.copy(), rect), [0])
        self.assertEqual(v.calls, 1)
        frame[1, 1, 0] = 1
        self.assertEqual(v._run_ocr(ctx, frame, rect), [1])
        with patch("ocr_cache.monotonic", return_value=1e15):
            v._run_ocr(ctx, frame, rect)
        v._run_ocr(object(), frame, rect)
        self.assertEqual(v.calls, 4)
