import unittest

from arena_shop import translate


class ShopTests(unittest.TestCase):
    def test_actions(self):
        for size in (28, 56):
            for action, expected in ((2, 3), (6, 6), (7, 5), (8, 7)):
                self.assertEqual(translate(action, [1]*size, [1]*128, slots={2: 3}), (expected, 0, 0))

    def test_refuse(self):
        for action, slots in [(5, {}), (1, {1: 2, 3: 2}), (0, {0: 5}), (True, {1: 0}), (9, {})]:
            with self.assertRaises(ValueError):
                translate(action, [1]*56, [1]*128, slots=slots)
        for src, dst in [([0]*56, [1]*128), ([1]*28, [0]*128), ([1]*27, [1]*128)]:
            with self.assertRaises(ValueError):
                translate(7, src, dst, slots={})
