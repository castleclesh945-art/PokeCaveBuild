import unittest
from navigation import TileMap

class NavigationTests(unittest.TestCase):
    def test_exact_stand(self):
        m=TileMap()
        m.observe((0,0),(1,0))
        m.add_stand((1,0))
        self.assertFalse(m.arrived((0,0),0))
        self.assertTrue(m.arrived((1,0),0))

    def test_diagonal_and_invalid_jump(self):
        m=TileMap()
        self.assertTrue(m.observe((0,0),(1,1)))
        self.assertFalse(m.observe((1,1),(3,1)))
        self.assertEqual(m.path((0,0),(1,1)),[(0,0),(1,1)])

    def test_lower_detour(self):
        m=TileMap()
        for a,b in [((0,0),(1,0)),((1,0),(2,0)),((0,0),(1,-1)),((1,-1),(2,0)),((0,0),(1,1)),((1,1),(2,0))]:
            m.observe(a,b)
        m.block((0,0),(1,0))
        m.block((0,0),(1,-1))
        self.assertEqual(m.path((0,0),(2,0)),[(0,0),(1,1),(2,0)])

    def test_prefers_walked_detour_over_unconfirmed_shortcut(self):
        m = TileMap()
        start, end = (0, 0), (2, 0)
        shortcut = (1, 0)
        detour = [start, (0, 1), (1, 2), (2, 1), end]
        for a, b in zip(detour, detour[1:]):
            m.observe(a, b)
        m.suggest(start, shortcut)
        m.suggest(shortcut, end)
        self.assertEqual(m.path(start, end), detour)
        m.block(start, detour[1])
        self.assertEqual(m.path(start, end), [start, shortcut, end])
        m.observe(start, detour[1])
        self.assertEqual(m.path(start, end), detour)

    def test_exploration_does_not_invent_edges(self):
        m=TileMap()
        m.block((0,0),(1,0))
        m.block((0,0),(1,-1))
        m.block((0,0),(0,-1))
        step,probe=m.exploration_step((0,0),(3,0),set())
        self.assertEqual(step,(1,1))
        self.assertTrue(probe)
        self.assertIsNone(m.path((0,0),step))
        m.observe((0,0),step)
        self.assertEqual(m.path((0,0),step),[(0,0),step])

    def test_attempted_frontier_excluded(self):
        m=TileMap()
        first,_=m.exploration_step((0,0),(3,0),set())
        second,_=m.exploration_step((0,0),(3,0),{((0,0),first)})
        self.assertNotEqual(first,second)

if __name__=='__main__':
    unittest.main()
