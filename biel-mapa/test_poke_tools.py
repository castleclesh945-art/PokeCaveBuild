from threading import Event
import unittest
from unittest.mock import Mock, patch

import numpy as np

from poke_tools import BattleLure, BattlePresence, BattleSlot, LureGate, SceneLure, cycle_pokemon


class PokeToolsTests(unittest.TestCase):
    def test_aim_waits_for_target_then_repeats_one_click(self):
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.side_effect = (False, False, True)
        click = Mock(side_effect=(False, True, True))
        point = (9, 11)
        cycle_pokemon((point,), stop, click, 1.5)
        self.assertEqual([call.args for call in click.call_args_list], [(point,)] * 3)
        self.assertEqual([call.args[0] for call in stop.wait.call_args_list], [.1, 1.5, 1.5])

    def test_battle_presence_keeps_a_known_target_with_a_short_health_bar(self):
        empty = np.full((40, 80), 42, dtype=np.uint8)
        full = empty.copy()
        full[10, 12:60] = 200
        low = empty.copy()
        low[10, 12:15] = 100
        background = empty.copy()
        background[10, 30:33] = 100
        capture = Mock(side_effect=[low, low, full, full, low, low, background, background, low, low])
        presence = BattlePresence(capture, empty)
        with patch("poke_tools.time.monotonic", side_effect=range(20)):
            self.assertEqual([presence.ready() for _ in range(10)],
                             [False, False, False, True, True, True, True, False, False, False])

    def test_battle_sensors_clear_when_only_background_changes(self):
        empty = np.full((40, 80), 42, dtype=np.uint8)
        background = np.full_like(empty, 120)
        occupied = background.copy()
        occupied[10, 12:60] = 200
        capture = Mock(side_effect=(occupied, occupied, background, background))
        presence = BattlePresence(capture, empty)
        with patch("poke_tools.time.monotonic", side_effect=range(8)):
            self.assertEqual([presence.ready() for _ in range(4)], [False, True, True, False])

        lure = BattleLure(empty, row_height=20, limit=1)
        for _ in range(3):
            lure.observe(occupied)
        self.assertTrue(lure.engaged)
        for _ in range(2):
            lure.observe(background)
        self.assertFalse(lure.engaged)

    def test_lure_counts_a_bar_across_two_rows_once(self):
        empty = np.full((40, 80), 42, dtype=np.uint8)
        occupied = empty.copy()
        occupied[19:21, 12:60] = 200
        lure = BattleLure(empty, row_height=20, limit=2)
        for _ in range(3):
            lure.observe(occupied)
        self.assertFalse(lure.engaged)

    def test_battle_lure_waits_for_last_enemy_after_reaching_limit(self):
        empty = np.full((100, 100), 42, dtype=np.uint8)
        detector = BattleLure(empty, row_height=20, limit=4)

        def battle(count):
            frame = empty.copy()
            for row in range(count):
                frame[row * 20 + 10, 15:72] = 180
            return frame

        for _ in range(3):
            detector.observe(battle(3))
        self.assertFalse(detector.engaged)
        for _ in range(3):
            detector.observe(battle(4))
        self.assertTrue(detector.engaged)
        detector.observe(battle(1))
        self.assertEqual(detector.frames, 3)
        detector.observe(None)
        self.assertTrue(detector.engaged)
        blank = np.zeros_like(empty)
        detector.observe(blank)
        self.assertTrue(detector.engaged)
        detector.observe(blank)
        self.assertFalse(detector.engaged)

    def test_cycles_in_order_with_eight_tenths_of_a_second_after_each_click(self):
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.side_effect = [False, False, True]
        click = Mock(return_value=True)
        cycle_pokemon([(5, 7), (9, 11)], stop, click)
        self.assertEqual([call.args[0] for call in click.call_args_list], [(5, 7), (9, 11), (5, 7)])
        self.assertEqual([call.args[0] for call in stop.wait.call_args_list], [0.8] * 3)

    def test_focus_pause_retries_same_pokemon(self):
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.side_effect = [False, True]
        click = Mock(side_effect=[False, True])
        cycle_pokemon([(5, 7), (9, 11)], stop, click)
        self.assertEqual([call.args[0] for call in click.call_args_list], [(5, 7)] * 2)

    def test_second_battle_row_targets_once_and_rearms_after_empty(self):
        empty = np.full((20, 40), 42, dtype=np.uint8)
        occupied = empty.copy()
        occupied[:, :10] = 140
        battle = BattleSlot(empty)
        self.assertEqual([battle.observe(occupied) for _ in range(3)], [False, False, True])
        battle.targeted = True
        self.assertFalse(battle.observe(occupied))
        self.assertFalse(battle.observe(empty))
        self.assertFalse(battle.observe(empty))
        self.assertFalse(battle.observe(np.zeros_like(empty)))
        self.assertEqual([battle.observe(occupied) for _ in range(3)], [False, False, True])

    def test_lure_stops_once_and_waits_for_empty_threshold_row(self):
        empty = np.full((20, 40), 42, dtype=np.uint8)
        occupied = empty.copy()
        occupied[:, :10] = 140
        stop, cancel, notice = Mock(), Mock(), Mock()
        cancel.is_set.return_value = False
        reader = Mock(side_effect=[occupied, occupied, occupied, occupied, empty, empty])
        lure = LureGate(BattleSlot(empty), reader, cancel, stop, notice)
        self.assertTrue(lure.wait_clear(walking=True))
        stop.assert_called_once_with()
        self.assertEqual(reader.call_count, 6)

    def test_loot_runs_while_lure_waits_for_battle_to_clear(self):
        empty = np.full((40, 80), 42, dtype=np.uint8)
        occupied = empty.copy()
        occupied[10, 12:60] = 200
        capture = Mock(side_effect=[occupied] * 4 + [empty] * 2)
        cancel, stop_walk, loot = Mock(), Mock(), Mock()
        cancel.is_set.return_value = False
        gate = LureGate(BattleLure(empty, 20, 1), capture, cancel, stop_walk, Mock())

        self.assertTrue(gate.wait_clear(walking=True, while_paused=loot))
        stop_walk.assert_called_once()
        self.assertEqual(loot.call_count, 3)
        self.assertEqual(capture.call_count, 6)

    def test_disabling_lure_releases_an_interrupted_route(self):
        empty = np.full((40, 80), 42, dtype=np.uint8)
        occupied = empty.copy()
        occupied[10, 12:60] = 200
        detector = BattleLure(empty, row_height=20, limit=1)
        disabled = Event()
        stop_walk = Mock(side_effect=disabled.set)
        capture = Mock(return_value=occupied)
        gate = LureGate(detector, capture, Event(), stop_walk, Mock(), disabled=disabled)

        self.assertTrue(gate.wait_clear(walking=True))
        self.assertFalse(detector.engaged)
        self.assertFalse(gate.wait_clear(walking=True))
        self.assertEqual(capture.call_count, 3)
        stop_walk.assert_called_once()

    def test_lure_counts_only_markers_inside_selected_scene(self):
        random = np.random.default_rng(58)
        template = random.integers(5, 250, (7, 13), dtype=np.uint8)
        world = random.integers(30, 70, (110, 140), dtype=np.uint8)
        world[3:10, 6:19] = template
        world[32:39, 42:55] = template
        crop = world[20:90, 20:120]
        detector = SceneLure(template, 2)
        detector.observe(crop)
        detector.observe(crop)
        self.assertEqual((detector.frames, detector.empty_frames), (0, 2))
        world[56:63, 78:91] = template
        for _ in range(3):
            detector.observe(crop)
        self.assertEqual((detector.frames, detector.empty_frames), (3, 0))
