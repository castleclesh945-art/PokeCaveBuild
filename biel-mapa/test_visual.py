import unittest

import cv2
import numpy as np

from visual import landmarks, locate, visible_click


class VisualTest(unittest.TestCase):
    def setUp(self):
        random = np.random.default_rng(792)
        self.world = random.integers(0, 256, (350, 300), dtype=np.uint8)
        self.world = cv2.GaussianBlur(self.world, (3, 3), 0)
        self.marker = (51, 94)

    def crop(self, x, y):
        image = self.world[y:y+190, x:x+105].copy()
        cv2.drawMarker(image, self.marker, 255, markerSize=11)
        return image

    def test_target_follows_scrolling(self):
        point = (80, 100)
        patches = landmarks(self.crop(35, 40), self.marker)
        self.assertEqual(locate(self.crop(51, 62), patches, point, self.marker), (64, 78))

    def test_approach_offscreen_point(self):
        point = (90, 104)
        patches = landmarks(self.crop(55, 50), self.marker)
        current = locate(self.crop(35, 57), patches, point, self.marker)
        self.assertEqual(current, (110, 97))
        self.assertEqual(visible_click(current, self.marker, (190, 105)), (101, 97))

    def test_unrelated_map_never_returns_target(self):
        patches = landmarks(self.crop(0, 0), self.marker)
        self.assertIsNone(locate(self.crop(180, 150), patches, (40, 45), self.marker))


if __name__ == "__main__":
    unittest.main()
