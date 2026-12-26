import unittest
from unittest.mock import Mock

import numpy as np

from poke_tools import BattleLure, BattleSlot, BattleTab, LureGate, SceneLure, cycle_pokemon


class PokeToolsTests(unittest.TestCase):
    def test_battle_tab_repeats_only_with_multiple_enemies(self):
        tap = Mock(return_value=True)
        clock = Mock()
        detector = BattleTab(tap, clock)
        for now, count, expected in (
            (10, 0, 0), (10, 1, 1), (11.9, 2, 1), (12, 2, 2),
            (14, None, 2), (14.1, 1, 2), (16, 1, 2), (16.1, 3, 3),
            (18.1, 3, 4), (18.2, 0, 4), (18.3, 1, 5),
        ):
            clock.return_value = now
            detector.observe(count)
            self.assertEqual(tap.call_count, expected)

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
        detector.observe(empty)
        self.assertTrue(detector.engaged)
        detector.observe(empty)
        self.assertFalse(detector.engaged)

    def test_cycles_in_order_with_two_seconds_after_each_click(self):
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.side_effect = [False, False, True]
        click = Mock(return_value=True)
        cycle_pokemon([(5, 7), (9, 11)], stop, click)
        self.assertEqual([call.args[0] for call in click.call_args_list], [(5, 7), (9, 11), (5, 7)])
        self.assertEqual([call.args[0] for call in stop.wait.call_args_list], [2.0] * 3)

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
