import unittest
from unittest.mock import Mock

import numpy as np

from loot import transfer_new_loot


class LootTransferTests(unittest.TestCase):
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
