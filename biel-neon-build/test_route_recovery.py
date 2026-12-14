"""Pure unit tests for checkpoint occurrence and map connectivity."""
import unittest
from navigation import TileMap
from route_recovery import nearest_checkpoint, confirmed_transition


def route(*positions):
    return [{"type": "stand", "position": list(point), "wait": 0} for point in positions]


class RecoveryTests(unittest.TestCase):
    def test_repeated_coordinate_follows_recording_progress(self):
        graph = TileMap()
        graph.observe((0, 0), (1, 0))
        actions = route((0, 0), (1, 0), (0, 0), (1, 0))
        self.assertEqual(nearest_checkpoint(graph, (0, 0), actions, 2)[0], 2)
        self.assertEqual(nearest_checkpoint(graph, (0, 0), actions, 3)[0], 2)
        self.assertEqual(nearest_checkpoint(graph, (1, 0), actions, 3)[0], 3)

    def test_nearest_accessible_not_euclidean(self):
        graph = TileMap()
        graph.observe((0, 0), (1, 0))
        graph.observe((1, 0), (2, 0))
        graph.observe((0, 0), (0, 1))
        graph.observe((0, 1), (0, 2))
        actions = route((2, 0), (0, 2))
        self.assertEqual(nearest_checkpoint(graph, (0, 1), actions, 0), (1, [(0, 1), (0, 2)]))

    def test_pending_is_not_confirmed(self):
        graph = TileMap()
        graph.edges[(0, 0)] = set()
        graph.suggest((0, 0), (1, 0))
        self.assertIsNone(nearest_checkpoint(graph, (0, 0), route((1, 0)), 0))

    def test_blocked_edge_excluded(self):
        graph = TileMap()
        graph.observe((0, 0), (1, 0))
        graph.block((0, 0), (1, 0), seconds=60)
        self.assertIsNone(nearest_checkpoint(graph, (0, 0), route((1, 0)), 0))

    def test_motion_count_only_single_confirmed_tile(self):
        self.assertTrue(confirmed_transition((0, 0), (1, 1)))
        self.assertFalse(confirmed_transition((0, 0), (2, 0)))
        self.assertFalse(confirmed_transition((0, 0), (0, 0)))
        self.assertFalse(confirmed_transition(None, (1, 0)))


if __name__ == "__main__":
    unittest.main()
