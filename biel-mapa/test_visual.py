import unittest

import cv2
import numpy as np

from visual import follow_destination, landmarks, locate
from unittest.mock import Mock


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

    def test_offscreen_destination_is_never_clamped_to_edge(self):
        point = (90, 104)
        patches = landmarks(self.crop(55, 50), self.marker)
        current = locate(self.crop(35, 57), patches, point, self.marker)
        self.assertEqual(current, (110, 97))
        frames = Mock(return_value=self.crop(35, 57))
        click = Mock()
        cancel = Mock()
        cancel.is_set.side_effect = [False, False, True, True]
        follow_destination(frames, click, cancel, patches, point, self.marker)
        click.assert_not_called()

    def test_single_click_per_target_and_arrival_before_next_target(self):
        start = self.crop(35, 40)
        middle = self.crop(53, 50)
        end = self.crop(69, 61)
        click = Mock()
        cancel = Mock()
        cancel.is_set.return_value = False
        for origin, target, frames in (
            (start, (69, 104), [start, start, start, middle, middle, middle]),
            (middle, (67, 105), [middle, middle, middle, end, end, end]),
        ):
            capture = Mock(side_effect=frames)
            follow_destination(capture, click, cancel, landmarks(origin, self.marker),
                               target, self.marker)
            self.assertEqual(capture.call_count, len(frames))
        self.assertEqual([call.args for call in click.call_args_list],
                         [((69, 104),), ((67, 105),)])

    def test_unrelated_map_never_returns_target(self):
        patches = landmarks(self.crop(0, 0), self.marker)
        self.assertIsNone(locate(self.crop(180, 150), patches, (40, 45), self.marker))


if __name__ == "__main__":
    unittest.main()
