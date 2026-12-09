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

    def test_route_entry_uses_the_nearest_confirmed_connection(self):
        m = TileMap()
        route = [(0, 0), (1, 0), (2, 0), (1, 0)]
        m.observe((0, 0), (1, 0))
        m.observe((1, 0), (2, 0))
        m.observe((2, 1), (2, 0))
        m.suggest((2, 1), (1, 1))
        m.observe((1, 1), (1, 0))
        self.assertEqual(m.route_entry((2, 1), route), 2)
        self.assertEqual(m.route_entry((1, 0), route), 1)
        m.block((2, 1), (2, 0))
        self.assertEqual(m.route_entry((2, 1), route), 1)
        m.block((2, 1), (1, 1))
        self.assertIsNone(m.route_entry((2, 1), route))

    def test_attempted_frontier_excluded(self):
        m=TileMap()
        first,_=m.exploration_step((0,0),(3,0),set())
        second,_=m.exploration_step((0,0),(3,0),{((0,0),first)})
        self.assertNotEqual(first,second)

if __name__=='__main__':
    unittest.main()
