import unittest
from unittest.mock import Mock

import numpy as np

from poke_tools import BattleSlot, LureGate, cycle_pokemon


class PokeToolsTests(unittest.TestCase):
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
        lure = LureGate(empty, reader, cancel, stop, notice)
        self.assertTrue(lure.wait_clear(walking=True))
        stop.assert_called_once_with()
        self.assertEqual(reader.call_count, 6)
