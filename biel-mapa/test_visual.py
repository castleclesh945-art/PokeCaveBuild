from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cv2
import numpy as np

from hunt import load_hunt, save_hunt
from visual import ArrivalDistanceError, DestinationNotVisible, follow_destination, landmarks, locate
from unittest.mock import Mock, patch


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
            waits = [call.args[0] for call in cancel.wait.call_args_list[-5:]]
            self.assertEqual(waits, [.045, .10, .10, .045, .045])
        self.assertEqual([call.args for call in click.call_args_list],
                         [((69, 104),), ((67, 105),)])

    def test_saved_hunt_replays_destinations_in_order(self):
        start = self.crop(35, 40)
        middle = self.crop(53, 50)
        end = self.crop(69, 61)
        roi = (10, 20, 105, 190)
        client_size = (640, 480)
        actions = [
            ("map", landmarks(start, self.marker), (69, 104)),
            ("input", 0, ("key", "x", True)),
            ("map", landmarks(middle, self.marker), (67, 105)),
        ]
        with TemporaryDirectory() as folder:
            file = Path(folder) / "rota.hunt"
            self.assertEqual(save_hunt(file, roi, self.marker, client_size, actions), 2)
            loaded_roi, marker, size, loaded = load_hunt(file)

        self.assertEqual((loaded_roi, marker, size), (roi, self.marker, client_size))
        self.assertEqual([point for _, _, point in loaded], [(69, 104), (67, 105)])
        click = Mock()
        cancel = Mock()
        cancel.is_set.return_value = False
        for (_, patches, point), (before, arrival) in zip(loaded, ((start, middle), (middle, end))):
            capture = Mock(side_effect=[before, before, arrival, arrival, arrival])
            follow_destination(capture, click, cancel, patches, point, marker)
        self.assertEqual([call.args for call in click.call_args_list],
                         [((69, 104),), ((67, 105),)])

    def test_accepts_stable_two_pixel_snap_after_real_movement(self):
        start = self.crop(35, 40)
        shifted = self.crop(51, 51)
        click = Mock()
        cancel = Mock()
        cancel.is_set.return_value = False
        capture = Mock(side_effect=[start, start, shifted, shifted, shifted])
        follow_destination(capture, click, cancel, landmarks(start, self.marker),
                           (69, 105), self.marker)
        click.assert_called_once_with((69, 105))
        self.assertEqual(capture.call_count, 5)

    def test_stationary_outside_arrival_radius_cannot_confirm(self):
        start = self.crop(35, 40)
        click = Mock()
        cancel = Mock()
        cancel.is_set.return_value = False
        with patch("visual.time.monotonic", side_effect=[0, 0, 1, 2, 3, 4, 5]):
            with self.assertRaisesRegex(ArrivalDistanceError, "diferença de 3 px"):
                follow_destination(lambda: start, click, cancel, landmarks(start, self.marker),
                                   (54, 94), self.marker, timeout=5)
        self.assertEqual([call.args[0] for call in click.call_args_list], [(54, 94)] * 2)

    def test_moving_cross_confirms_arrival_on_static_map(self):
        terrain = self.world[:260, :105]
        point = (51, 186)
        before, after = terrain.copy(), terrain.copy()
        cv2.drawMarker(before, self.marker, 255, markerSize=11)
        cv2.drawMarker(after, point, 255, markerSize=11)
        x, y = self.marker
        template = before[y-4:y+5, x-4:x+5].copy()
        cancel = Mock()
        cancel.is_set.return_value = False
        with TemporaryDirectory() as folder:
            path = Path(folder) / "rota.hunt"
            save_hunt(path, (0, 0, 105, 260), self.marker, (640, 480),
                      [("map", landmarks(before, self.marker), point)], template)
            _, marker, _, actions, saved_template = load_hunt(path, include_marker=True)
        _, patches, target = actions[0]
        click = Mock()
        capture = Mock(side_effect=[before, before, after, after, after])
        follow_destination(capture, click, cancel, patches, target, marker,
                           marker_image=saved_template)
        click.assert_called_once_with(point)
        self.assertEqual(capture.call_count, 5)

    def test_one_pixel_jitter_does_not_reset_arrival(self):
        start = self.crop(35, 40)
        frames = [start, start, self.crop(52, 50), self.crop(54, 50), self.crop(53, 51)]
        cancel = Mock()
        cancel.is_set.return_value = False
        click = Mock()
        follow_destination(Mock(side_effect=frames), click, cancel, landmarks(start, self.marker),
                           (69, 104), self.marker)
        click.assert_called_once_with((69, 104))

    def test_click_already_within_one_pixel_can_confirm_arrival(self):
        start = self.crop(35, 40)
        point = (52, 94)
        cancel = Mock()
        cancel.is_set.return_value = False
        click = Mock()
        capture = Mock(side_effect=[start] * 5)
        follow_destination(capture, click, cancel, landmarks(start, self.marker), point, self.marker)
        click.assert_called_once_with(point)
        self.assertEqual(capture.call_count, 5)

    def test_three_saved_destinations_over_different_terrain(self):
        terrain = np.random.default_rng(49).integers(20, 150, (210, 160), dtype=np.uint8)
        marker = (40, 80)
        points = [(77, 91), (112, 104), (64, 142)]

        def frame(position):
            result = terrain.copy()
            cv2.drawMarker(result, position, 255, markerSize=11)
            return result

        initial = frame(marker)
        template = initial[76:85, 36:45].copy()
        patches = landmarks(initial, marker)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "rota.hunt"
            save_hunt(path, (0, 0, 160, 210), marker, (640, 480),
                      [("map", patches, point) for point in points], template)
            _, marker, _, actions, template = load_hunt(path, include_marker=True)

        click = Mock()
        cancel = Mock()
        cancel.is_set.return_value = False
        before = initial
        for _, patches, point in actions:
            x, y = point
            arrivals = [frame((x+1, y)), frame((x-1, y)), frame((x, y+1))]
            capture = Mock(side_effect=[before, before, *arrivals])
            follow_destination(capture, click, cancel, patches, point, marker, marker_image=template)
            self.assertEqual(capture.call_count, 5)
            before = arrivals[-1]
        self.assertEqual([call.args[0] for call in click.call_args_list], points)

    def test_destination_at_cross_receives_its_click_before_completion(self):
        frame = self.crop(35, 40)
        click = Mock()
        cancel = Mock()
        cancel.is_set.return_value = False
        capture = Mock(side_effect=[frame] * 5)
        follow_destination(capture, click, cancel, landmarks(frame, self.marker),
                           self.marker, self.marker)
        click.assert_called_once_with(self.marker)
        self.assertEqual(capture.call_count, 5)

    def test_saved_hunt_advances_after_stationary_two_pixel_arrival(self):
        start = self.crop(35, 40)
        end = self.crop(53, 50)
        first, second = (53, 94), (69, 104)
        patches = landmarks(start, self.marker)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "rota.hunt"
            save_hunt(path, (0, 0, 105, 190), self.marker, (640, 480),
                      [("map", patches, first), ("map", patches, second)])
            _, marker, _, actions = load_hunt(path)

        cancel = Mock()
        cancel.is_set.return_value = False
        click = Mock()
        for (_, saved_patches, point), frames in zip(actions, ([start]*5, [start]*2 + [end]*3)):
            follow_destination(Mock(side_effect=frames), click, cancel, saved_patches, point, marker)
        self.assertEqual([call.args[0] for call in click.call_args_list], [first, second])

    def test_transition_arrival_waits_for_exact_minimap_alignment(self):
        start = self.crop(35, 40)
        near = self.crop(51, 50)
        exact = self.crop(53, 50)
        point = (69, 104)
        click, cancel = Mock(), Mock()
        cancel.is_set.return_value = False
        capture = Mock(side_effect=[start] * 2 + [near] * 3 + [exact] * 3)

        follow_destination(capture, click, cancel, landmarks(start, self.marker), point,
                           self.marker, arrival_radius=0)

        click.assert_called_once_with(point)
        self.assertEqual(capture.call_count, 8)

    def test_action_accepts_near_arrival_only_after_character_settles(self):
        start = self.crop(35, 40)
        near = self.crop(51, 50)
        cancel = Mock()
        cancel.is_set.return_value = False
        capture = Mock(side_effect=[start] * 2 + [near] * 4)
        with patch("visual.time.monotonic", side_effect=[0, 0, .1, .2, .3, .4, .5]):
            follow_destination(capture, Mock(), cancel, landmarks(start, self.marker),
                               (69, 104), self.marker, settle_for_action=True)

        self.assertEqual(capture.call_count, 6)

    def test_after_transition_waits_for_stable_next_destination_before_clicking(self):
        start = self.crop(35, 40)
        wrong_floor = self.crop(180, 150)
        exact = self.crop(53, 50)
        capture = Mock(side_effect=[wrong_floor] * 2 + [start] * 3 + [exact] * 3)
        cancel = Mock()
        cancel.is_set.return_value = False
        clicked_at = []

        def click(point):
            clicked_at.append((point, capture.call_count))

        follow_destination(capture, click, cancel, landmarks(start, self.marker), (69, 104),
                           self.marker, after_transition=True)

        self.assertEqual(clicked_at, [((69, 104), 5)])

    def test_can_click_fixed_destination_before_player_marker_is_recognized(self):
        recorded = self.crop(35, 40)
        start = self.crop(40, 45)
        arrived = self.crop(53, 50)
        cancel = Mock()
        cancel.is_set.return_value = False
        click = Mock()
        capture = Mock(side_effect=[start] * 2 + [arrived] * 3)
        with patch("visual.locate_marker", side_effect=[None, self.marker]):
            follow_destination(capture, click, cancel, landmarks(recorded, self.marker),
                               (69, 104), self.marker, marker_image=np.ones((9, 9), dtype=np.uint8))
        click.assert_called_once_with((64, 99))
        self.assertEqual(capture.call_count, 5)

    def test_blank_frame_pauses_without_resending_the_click(self):
        start = self.crop(35, 40)
        arrival = self.crop(53, 50)
        frames = [start, None, start, start, None, arrival, arrival, arrival]
        click, wait_notice, cancel = Mock(), Mock(), Mock()
        cancel.is_set.return_value = False
        follow_destination(Mock(side_effect=frames), click, cancel, landmarks(start, self.marker),
                           (69, 104), self.marker, on_capture_wait=wait_notice)
        click.assert_called_once_with((69, 104))
        self.assertEqual(wait_notice.call_count, 2)

    def test_retries_ignored_click_and_stops_retrying_on_movement(self):
        initial = self.crop(35, 40)
        moving = self.crop(45, 44)
        final = self.crop(53, 50)
        point = (69, 104)
        frames = [initial, initial, initial, moving, moving, final, final, final]
        click, cancel = Mock(), Mock()
        cancel.is_set.return_value = False
        with patch("visual.time.monotonic", side_effect=[0, 0, .1, 1, 1.1, 1.2, 1.3, 1.4, 1.5]):
            follow_destination(Mock(side_effect=frames), click, cancel,
                               landmarks(initial, self.marker), point, self.marker)
        self.assertEqual([call.args[0] for call in click.call_args_list], [point, point])

    def test_destination_preview_clicks_once_when_movement_is_delayed(self):
        initial = self.crop(35, 40)
        moving = self.crop(45, 44)
        final = self.crop(53, 50)
        point = (69, 104)
        frames = [initial, initial, initial, moving, moving, final, final, final]
        click, cancel = Mock(), Mock()
        cancel.is_set.return_value = False
        with patch("visual.time.monotonic", side_effect=[0, 0, .1, 1, 1.1, 1.2, 1.3, 1.4, 1.5]):
            follow_destination(Mock(side_effect=frames), click, cancel,
                               landmarks(initial, self.marker), point, self.marker, retry_click=False)
        click.assert_called_once_with(point)

    def test_no_second_click_after_movement_stalls(self):
        initial = self.crop(35, 40)
        stalled = self.crop(45, 44)
        final = self.crop(53, 50)
        point = (69, 104)
        frames = [initial, initial, stalled, stalled, stalled, final, final, final]
        click, cancel = Mock(), Mock()
        cancel.is_set.return_value = False
        with patch("visual.time.monotonic", side_effect=[0, 0, .1, .3, .6, 1.2, 1.3, 1.4, 1.5]):
            follow_destination(Mock(side_effect=frames), click, cancel,
                               landmarks(initial, self.marker), point, self.marker)
        self.assertEqual([call.args[0] for call in click.call_args_list], [point])

    def test_hunt_keeps_attack_keys_between_destinations(self):
        frame = self.crop(35, 40)
        patches = landmarks(frame, self.marker)
        keys = [("input", .12, ("key", 112, True)), ("input", .05, ("key", 112, False))]
        actions = [("map", patches, (40, 80)), *keys, ("map", patches, (70, 91))]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "ataques.hunt"
            save_hunt(path, (0, 0, 105, 190), self.marker, (640, 480), actions)
            _, _, _, loaded = load_hunt(path)
        self.assertEqual([action[0] for action in loaded], ["map", "input", "input", "map"])
        self.assertEqual(loaded[1:3], keys)

    def test_sideways_motion_does_not_trigger_a_retry(self):
        start = self.crop(35, 30)
        arrival = self.crop(35, 99)
        point = (51, 163)
        frames = [start, start] + [self.crop(x, 30) for x in (37, 39, 41, 43, 45)]
        frames += [arrival] * 3
        click, cancel = Mock(), Mock()
        cancel.is_set.return_value = False
        times = [0, 0, .1, .6, 1.1, 1.6, 2.1, 2.6, 2.7, 2.8, 2.9]
        with patch("visual.time.monotonic", side_effect=times):
            follow_destination(Mock(side_effect=frames), click, cancel,
                               landmarks(start, self.marker), point, self.marker)
        self.assertEqual([call.args[0] for call in click.call_args_list], [point])

    def test_no_retry_when_motion_cannot_be_verified_after_a_blank_frame(self):
        start, arrival = self.crop(35, 40), self.crop(53, 50)
        point = (69, 104)
        frames = [start, start, None, start, start, arrival, arrival, arrival]
        click, cancel = Mock(), Mock()
        cancel.is_set.return_value = False
        with patch("visual.time.monotonic", side_effect=range(12)):
            follow_destination(Mock(side_effect=frames), click, cancel,
                               landmarks(start, self.marker), point, self.marker)
        click.assert_called_once_with(point)

    def test_lure_resumes_the_interrupted_destination_at_its_updated_location(self):
        initial = self.crop(35, 40)
        interrupted = self.crop(45, 44)
        arrival = self.crop(53, 50)
        point = (69, 104)
        capture = Mock(side_effect=[initial, initial, interrupted, interrupted, arrival, arrival, arrival])
        cancel, click, lure = Mock(), Mock(), Mock()
        cancel.is_set.return_value = False
        lure.wait_clear.side_effect = [False, False, True, False, False, False, False]
        follow_destination(capture, click, cancel, landmarks(initial, self.marker),
                           point, self.marker, lure=lure)
        self.assertEqual([call.args[0] for call in click.call_args_list], [point, (59, 100)])
        self.assertEqual([call.args[0] for call in lure.wait_clear.call_args_list[:4]], [False, False, True, False])

    def test_route_skips_offscreen_point_and_can_click_next_visible_destination(self):
        source = self.crop(55, 50)
        current = self.crop(35, 57)
        hidden = (90, 104)
        click, cancel = Mock(), Mock()
        cancel.is_set.return_value = False
        with patch("visual.time.monotonic", side_effect=[0, 0, .5, 1]):
            with self.assertRaises(DestinationNotVisible):
                follow_destination(lambda: current, click, cancel, landmarks(source, self.marker),
                                   hidden, self.marker, scan_for_visible=True)
        click.assert_not_called()
        visible = (69, 104)
        arrived = self.crop(53, 67)
        follow_destination(Mock(side_effect=[current]*2 + [arrived]*3), click, cancel,
                           landmarks(current, self.marker), visible, self.marker, scan_for_visible=True)
        click.assert_called_once_with(visible)

    def test_route_waits_for_destination_after_one_frame_without_a_match(self):
        current = self.crop(35, 57)
        arrived = self.crop(53, 67)
        point = (69, 104)
        click, cancel = Mock(), Mock()
        cancel.is_set.return_value = False
        frames = [self.crop(180, 150), current, current, arrived, arrived, arrived]
        follow_destination(Mock(side_effect=frames), click, cancel,
                           landmarks(current, self.marker), point, self.marker, scan_for_visible=True)
        click.assert_called_once_with(point)

    def test_stall_reuses_the_last_frame_for_recovery_after_at_most_two_clicks(self):
        frame = self.crop(35, 40)
        point = (76, 104)
        click, cancel = Mock(), Mock()
        cancel.is_set.return_value = False
        with patch("visual.time.monotonic", side_effect=[0, 0, .1, .95, 1.1, 1.9]):
            with self.assertRaises(DestinationNotVisible) as error:
                follow_destination(lambda: frame, click, cancel, landmarks(frame, self.marker),
                                   point, self.marker, scan_for_visible=True)
        self.assertIs(error.exception.frame, frame)
        self.assertEqual([call.args[0] for call in click.call_args_list], [point, point])

    def test_reissues_same_destination_if_target_click_interrupts_movement(self):
        frame = self.crop(35, 40)
        point = (76, 104)
        click, cancel = Mock(), Mock()
        cancel.is_set.return_value = False
        with patch("visual.time.monotonic", side_effect=[0, 0, .1, .3, .45, .65, 1]):
            with self.assertRaises(ArrivalDistanceError):
                follow_destination(lambda: frame, click, cancel, landmarks(frame, self.marker),
                                   point, self.marker, timeout=1, scan_for_visible=True,
                                   retry_click=False, aim_click_at=lambda: .25)
        self.assertEqual([call.args for call in click.call_args_list], [(point,), (point,)])

    def test_optional_stall_recovery_reclicks_same_destination_every_five_seconds(self):
        frame = self.crop(35, 40)
        point = (76, 104)
        click, cancel = Mock(), Mock()
        cancel.is_set.return_value = False
        with patch("visual.time.monotonic", side_effect=[0, 0, .1, 1.1, 5.0, 5.1, 10.1, 15]):
            with self.assertRaises(ArrivalDistanceError):
                follow_destination(lambda: frame, click, cancel, landmarks(frame, self.marker),
                                   point, self.marker, timeout=15, scan_for_visible=True,
                                   resume_when_still=True)
        self.assertEqual([call.args for call in click.call_args_list], [(point,)] * 3)

    def test_hunt_round_trip_preserves_destination_action_and_rope_click(self):
        patches = landmarks(self.crop(35, 40), self.marker)
        first = ("map", patches, (76, 104))
        second = ("map", patches, (65, 103))
        events = ((0, ("key", 113, True)), (.04, ("key", 113, False)),
                  (.1, ("click", (120, 90), "left", True)),
                  (.05, ("click", (120, 90), "left", False)))
        transition = ("transition", 0, events)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "rope.hunt"
            save_hunt(path, (0, 0, 105, 190), self.marker, (640, 480), [first, transition, second])
            _, _, _, loaded = load_hunt(path)
        self.assertEqual([entry[0] for entry in loaded], ["map", "transition", "map"])
        self.assertEqual(loaded[1], transition)

    def test_unrelated_map_never_returns_target(self):
        patches = landmarks(self.crop(0, 0), self.marker)
        self.assertIsNone(locate(self.crop(180, 150), patches, (40, 45), self.marker))


if __name__ == "__main__":
    unittest.main()
