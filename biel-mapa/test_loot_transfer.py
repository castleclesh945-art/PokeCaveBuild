from threading import Event, Lock
import unittest
from unittest.mock import Mock

import numpy as np

from loot import loot_item_icon, marked_item_score, transfer_new_loot, watch_loot_bag


class LootTransferTests(unittest.TestCase):
    def test_marked_item_matches_a_shifted_icon_despite_a_changed_count(self):
        rng = np.random.default_rng(7)
        sample = rng.integers(0, 255, (22, 28), dtype=np.uint8)
        shifted = np.roll(sample, 1, axis=1)
        shifted[-2:, -8:] = 255
        self.assertGreaterEqual(marked_item_score(shifted, sample), .90)
        self.assertLess(marked_item_score(rng.integers(0, 255, sample.shape, dtype=np.uint8), sample), .90)

    def test_relocates_bags_tries_next_and_confirms_quantity(self):
        slots = ((0, 0, 12, 12), (12, 0, 12, 12), (24, 0, 12, 12))
        bag, other_bag, dialog = np.random.default_rng(52).integers(0, 255, (3, 12, 12), dtype=np.uint8)
        before = np.zeros((30, 36), dtype=np.uint8)
        before[:12, 12:24] = bag
        before[:12, 24:] = other_bag
        after = before.copy()
        after[2:10, 2:10] = 120
        prompt = after.copy()
        prompt[15:27, :12] = dialog
        read = Mock(side_effect=[after] * 10 + [prompt, prompt, before])
        drag, click, stop = Mock(return_value=True), Mock(return_value=True), Mock()
        stop.is_set.return_value = stop.wait.return_value = False
        stop.deadline = float("inf")
        config = slots, (bag, other_bag), (0, 15, 12, 12), dialog, (20, 24)

        result = transfer_new_loot(before, after, read, drag, click, stop, config)

        self.assertEqual(result, "transferência detectada")

        self.assertEqual([call.args for call in drag.call_args_list], [((6, 6), (18, 6)), ((6, 6), (30, 6))])
        click.assert_called_once_with((20, 24), False)

    def test_title_without_ok_does_not_block_a_marked_loot_transfer(self):
        slots = ((0, 0, 12, 12), (12, 0, 12, 12), (24, 0, 12, 12))
        bag, title, button, item, other = np.random.default_rng(8).integers(0, 255, (5, 12, 12), dtype=np.uint8)
        before = np.zeros((30, 36), dtype=np.uint8)
        before[:12, 24:] = bag
        before[15:27, :12] = title
        after = before.copy()
        after[:12, :12] = item
        after[:12, 12:24] = other
        completed = after.copy()
        completed[:12, :12] = 0
        prompt = after.copy()
        prompt[15:27, 12:24] = button
        config = (slots, (bag,), (0, 15, 12, 12), title, (18, 21),
                  (loot_item_icon(after, slots[0]),), ((12, 15, 12, 12), button))
        drag, click, stop = Mock(return_value=True), Mock(return_value=True), Mock()
        stop.is_set.return_value = stop.wait.return_value = False
        stop.deadline = float("inf")

        result = transfer_new_loot(before, after, Mock(side_effect=[prompt, completed]), drag, click, stop, config)

        self.assertEqual(result, "transferência detectada")
        drag.assert_called_once_with((6, 6), (30, 6))
        click.assert_called_once_with((18, 21), False)

    def test_ambiguous_sources_leave_existing_items_untouched(self):
        slots = ((0, 0, 12, 12), (12, 0, 12, 12), (24, 0, 12, 12))
        bag, title = np.random.default_rng(5).integers(0, 255, (2, 12, 12), dtype=np.uint8)
        before = np.zeros((27, 36), dtype=np.uint8)
        before[:12, 24:] = bag
        after = before.copy()
        after[2:10, 2:10] = 150
        after[2:10, 14:22] = 100
        read, drag, click, stop = Mock(), Mock(), Mock(), Mock()

        result = transfer_new_loot(before, after, read, drag, click, stop,
                                   (slots, (bag,), (0, 15, 12, 12), title, (18, 21)))

        self.assertIn("2 slots de origem", result)
        drag.assert_not_called()
        click.assert_not_called()

    def test_watcher_resets_baseline_and_only_drags_new_items(self):
        slots = ((0, 0, 12, 12), (12, 0, 12, 12), (24, 0, 12, 12))
        bag, title, first, second = np.random.default_rng(16).integers(0, 255, (4, 12, 12), dtype=np.uint8)
        reopened = np.zeros((27, 36), dtype=np.uint8)
        reopened[:12, :12] = first
        reopened[:12, 24:] = bag
        loot_added = reopened.copy()
        loot_added[:12, 12:24] = second
        read = Mock(side_effect=[None, reopened, reopened, loot_added,
                                 loot_added, reopened, reopened, reopened])
        drag, click, notify = Mock(return_value=True), Mock(), Mock()
        stopped = Event()
        stop = Mock(is_set=stopped.is_set)

        def wait(seconds):
            if seconds == .15 and read.call_count == 8:
                stopped.set()
            return stopped.is_set()

        stop.wait.side_effect = wait

        watch_loot_bag(read, drag, click, stop, (slots, (bag,), (0, 15, 12, 12), title, (18, 21)),
                       Lock(), notify)

        drag.assert_called_once_with((18, 6), (30, 6))
        click.assert_not_called()
        self.assertEqual(notify.call_count, 3)
