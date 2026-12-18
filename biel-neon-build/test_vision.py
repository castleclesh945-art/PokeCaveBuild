import unittest
from unittest.mock import patch
import numpy as np
import cv2
from sqm_vision import estimate_scene_shift, estimate_feature_shift, estimate_grid_shift, same_stationary_scene
from sqm_vision import estimate_consensus_shift, estimate_calibration, fixed_minimap_cell, measure_minimap_shift, match_nearby_sqm
from lure_vision import count_matches

class VisionTests(unittest.TestCase):
    def setUp(self):
        self.rng=np.random.default_rng(42)
        self.scene=self.rng.integers(0,256,(256,256),dtype=np.uint8)

    def test_consensus_real_frames(self):
        import time
        world=self.rng.integers(0,256,(800,1000),dtype=np.uint8)
        a=world[100:540,100:650].copy()
        timings=[]
        for dx,dy in [(1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,-1)]:
            b=world[100+dy*55:540+dy*55,100+dx*55:650+dx*55].copy()
            start=time.perf_counter()
            result=estimate_consensus_shift(a,b,54.7)
            timings.append((time.perf_counter()-start)*1000)
            self.assertIsNotNone(result,msg=f"Consensus missing for {(dx,dy)}")
            np.testing.assert_allclose(result[0],(-dx*55,-dy*55),atol=3)
        print(f"SQM consensus latency: median={np.median(timings):.1f}ms max={max(timings):.1f}ms")

    def test_automatic_calibration_validates_scroll_direction(self):
        world = self.rng.integers(0, 256, (400, 500), dtype=np.uint8)
        before = world[50:350, 50:450]
        after = world[50:350, 100:500]
        scale, _ = estimate_calibration(before, after, 50, (-1, 0))
        self.assertAlmostEqual(scale, 50, delta=1)
        with self.assertRaisesRegex(RuntimeError, "direção"):
            estimate_calibration(before, after, 50, (1, 0))

    def test_fixed_minimap_destination_survives_camera_scroll(self):
        self.assertEqual(fixed_minimap_cell((10, 20), (38, 184), (400, 90), (2, 3), (30, 190)), (14, 18))
        self.assertEqual(fixed_minimap_cell((12, 21), (34, 181), (400, 90), (2, 3), (30, 190)), (14, 18))
        before = self.scene[:100, :100]
        after = self.scene[:100, 2:102]
        self.assertAlmostEqual(measure_minimap_shift(before, after, 0, -1), 2, delta=.25)

    def test_relocalizes_after_camera_moves_from_saved_view(self):
        world = self.rng.integers(0, 256, (600, 720), dtype=np.uint8)
        saved = world[100:400, 100:460]
        moved = world[125:425, 150:510]
        self.assertEqual(match_nearby_sqm(saved, moved, 25)[1], (2, 1))
        unrelated = self.rng.integers(0, 256, saved.shape, dtype=np.uint8)
        self.assertIsNone(match_nearby_sqm(saved, unrelated, 25))

    def test_calibration_scales(self):
        world=self.rng.integers(0,256,(800,1000),dtype=np.uint8)
        a=world[100:540,100:650].copy()
        for scale in (16,32,48,55,64):
            for dx,dy in ((scale,0),(0,-scale)):
                with self.subTest(scale=scale,dx=dx,dy=dy):
                    b=world[100+dy:540+dy,100+dx:650+dx].copy()
                    dist,_=estimate_calibration(a,b)
                    self.assertAlmostEqual(dist,scale,delta=2)

    def test_calibration_rejects_stationary(self):
        with self.assertRaises(RuntimeError):
            estimate_calibration(self.scene,self.scene.copy())

    def test_calibration_rejects_diagonal(self):
        world=self.rng.integers(0,256,(800,1000),dtype=np.uint8)
        with self.assertRaises(RuntimeError):
            estimate_calibration(world[100:540,100:650].copy(),world[155:595,155:705].copy())

    def test_consensus_mixed_route(self):
        world=self.rng.integers(0,256,(1000,1200),dtype=np.uint8)
        x,y=330,330
        anchor=world[y:y+440,x:x+550].copy()
        detected=np.zeros(2,dtype=int)
        for dx,dy in [(1,0),(0,0),(1,1),(0,0),(-1,0),(0,-1),(-1,0),(0,0)]:
            x+=dx*55
            y+=dy*55
            frame=world[y:y+440,x:x+550].copy()
            frame[180:220,230:270]=self.rng.integers(0,256,(40,40),dtype=np.uint8)
            result=estimate_consensus_shift(anchor,frame,54.7)
            self.assertIsNotNone(result)
            delta=np.rint(-np.asarray(result[0])/54.7).astype(int)
            np.testing.assert_array_equal(delta,(dx,dy))
            detected+=delta
            np.testing.assert_array_equal(detected,((x-330)//55,(y-330)//55))
            if dx or dy:anchor=frame
        np.testing.assert_array_equal(detected,(0,0))

    def test_snapshots_keep_anchor_until_complete_step(self):
        from sqm_vision import SQMTracker
        world = self.rng.integers(0, 256, (800, 1000), dtype=np.uint8)
        tracker = SQMTracker.__new__(SQMTracker)
        tracker.roi = [0, 0, 550, 440]
        tracker.px_tile = 54.7

        def scene(offset):
            return world[100:540, 100+offset:650+offset].copy()

        tracker.anchor((0, 0), scene(0))
        self.assertTrue(tracker.confirm_stationary(scene(0)))
        self.assertIsNone(tracker.displacement(tracker.last, scene(20)))
        self.assertIsNone(tracker.displacement(tracker.last, scene(35)))
        self.assertEqual(tracker.displacement(tracker.last, scene(55)), (1, 0))
        self.assertEqual(tracker.pos, [0, 0])
        tracker.anchor((1, 0), scene(55))
        self.assertTrue(tracker.confirm_stationary(scene(55)))
        self.assertFalse(tracker.confirm_stationary(scene(0)))
        self.assertEqual(tracker.displacement(tracker.last, scene(55)), (0, 0))

    def test_recording_keeps_up_with_consecutive_cardinal_steps(self):
        from sqm_vision import SQMTracker
        tracker = SQMTracker.__new__(SQMTracker)
        tracker.px_tile = 32
        world = self.rng.integers(0, 256, (320, 640), dtype=np.uint8)
        scenes = [world[:, x:x + 320].copy() for x in range(0, 193, 32)]
        with patch.object(tracker, 'displacement', side_effect=AssertionError('slow fallback')):
            for before, after in zip(scenes, scenes[1:]):
                self.assertEqual(tracker.recording_displacement(before, after), (1, 0))
            self.assertEqual(tracker.recording_displacement(scenes[0], scenes[0]), (0, 0))
        self.assertEqual(tracker.recording_displacement(scenes[0], scenes[2]), (2, 0))

    def test_route_records_and_replays_skipped_cardinal_frames(self):
        from threading import Event
        from types import SimpleNamespace
        from unittest.mock import Mock
        from navigation import TileMap
        from pokecave import App
        from sqm_vision import SQMTracker
        app = App.__new__(App)
        app.route = []
        app.tilemap = TileMap()
        app.render = Mock()
        app.remember_tile = Mock()
        app.auto_save = SimpleNamespace(get=lambda: True)
        app.interval = SimpleNamespace(get=lambda: 5)
        app.append_waypoint((0, 0))
        app.record_step((0, 0), (3, 0), self.scene)
        app.record_step((3, 0), (3, 1), self.scene)
        app.append_waypoint((3, 1))
        self.assertEqual([a['position'] for a in app.route], [[0, 0], [3, 0], [3, 1]])
        self.assertEqual(app.tilemap.edges[(0, 0)], set())
        self.assertEqual(app.tilemap.path((0, 0), (3, 1)), [(0, 0), (1, 0), (2, 0), (3, 0), (3, 1)])
        app.tracker = SQMTracker.__new__(SQMTracker)
        app.tracker.roi = [0, 0, 256, 256]
        app.tracker.px_tile = 32
        app.tracker.anchor((0, 0), self.scene)
        app.tracker.crop = Mock(return_value=self.scene)
        app.target = SimpleNamespace(isActive=True)
        app.window_ready = lambda: True
        app.stop_event, app.pause_event, app.lure_hold = Event(), Event(), Event()
        app.pause_event.set()
        app.lure_hold.set()
        app.run_delay, app.run_repeat, app.run_correct = 0, False, True
        app.status = Mock()
        app.root = SimpleNamespace(after=lambda delay, callback: callback())
        app.send_step = Mock()
        app.verify_move = Mock(side_effect=[((1, 0), self.scene)] * 3 + [((0, 1), self.scene)])
        app.play()
        self.assertEqual([call.args[0] for call in app.send_step.call_args_list], ['right', 'right', 'right', 'down'])
        self.assertEqual(app.tracker.pos, [3, 1])
        self.assertIn((1, 0), app.tilemap.edges[(0, 0)])
        self.assertEqual(app.tilemap.export()['pending'], [])

    def test_play_detours_around_failed_step_and_rejoins_original_stand(self):
        from threading import Event
        from types import SimpleNamespace
        from unittest.mock import Mock
        from navigation import TileMap
        from pokecave import App

        app = App.__new__(App)
        origin, blocked, stand = (0, 0), (1, 0), (2, 0)
        detour = [origin, (0, 1), (1, 1), (2, 1), stand]
        app.tilemap = TileMap()
        for a, b in zip(detour, detour[1:]):
            app.tilemap.observe(a, b)
        app.tilemap.observe(origin, blocked)
        app.tilemap.observe(blocked, stand)
        app.route = [{'type': 'stand', 'position': stand, 'wait': 0}]
        app.tracker = SimpleNamespace(pos=origin, crop=lambda: self.scene,
                                      confirm_stationary=lambda scene: True)
        app.tracker.anchor = lambda position, scene: setattr(app.tracker, 'pos', position)
        app.remember_tile = Mock()
        app.target = SimpleNamespace(isActive=True)
        app.window_ready = lambda: True
        app.stop_event, app.pause_event, app.lure_hold = Event(), Event(), Event()
        app.pause_event.set()
        app.lure_hold.set()
        app.run_delay, app.run_repeat, app.run_correct = 0, False, False
        app.status = Mock()
        app.root = SimpleNamespace(after=lambda delay, callback: callback())
        app.send_step = Mock()
        observations = [(0, 0), (0, 1), (1, 0), (1, 0), (0, -1)]
        app.verify_move = Mock(side_effect=[(delta, self.scene) for delta in observations])

        app.play()

        self.assertEqual([call.args[0] for call in app.send_step.call_args_list],
                         ['right', 'down', 'right', 'right', 'up'])
        self.assertEqual(app.tracker.pos, stand)
        app.status.set.assert_called_with('Destino alcançado: ' + str(stand))
        self.assertEqual(app.route[0]['position'], stand)
        self.assertIn(blocked, app.tilemap.edges[origin])

        # Repeated drift between the same two SQMs must end the run even
        # though every movement has valid visual feedback.
        app.tracker.pos = origin
        app.status.reset_mock()
        app.send_step.reset_mock()
        app.verify_move.side_effect = [(delta, self.scene) for delta in
                                       [(0, 1), (0, -1)] * 4 + [(0, 1)]]
        app.play()
        self.assertEqual(app.send_step.call_count, 9)
        app.status.set.assert_called_with('Rota interrompida: Desvio repetido sem alcançar ' + str(stand))

    def test_recovery_expires_when_game_window_stays_unavailable(self):
        from threading import Event
        from unittest.mock import Mock
        from pokecave import App
        app = App.__new__(App)
        app.tracker = Mock()
        app.stop_event = Mock()
        app.stop_event.is_set.return_value = False
        app.stop_event.wait.return_value = False
        app.pause_event, app.lure_hold = Event(), Event()
        app.pause_event.set()
        app.lure_hold.set()
        app.window_ready = lambda: False
        app.match_location = Mock()
        with patch('pokecave.time.monotonic', side_effect=[0, 5, 10, 15]):
            self.assertFalse(app.recover_location())
        app.match_location.assert_not_called()
        app.tracker.anchor.assert_not_called()

    def test_step_confirmation_requires_continuous_stationary_evidence(self):
        from unittest.mock import Mock
        from pokecave import App
        app = App.__new__(App)
        app.window_ready = lambda: True
        app.stop_event = Mock()
        app.stop_event.wait.return_value = False
        app.tracker = Mock()
        app.tracker.crop.return_value = self.scene
        for times, displacements, expected in (
            ([0, .08, .16], [(1, 0), (1, 0)], (1, 0)),
            ([0, 1.18, 1.34, 1.51], [(0, 0)] * 3, (0, 0)),
            ([0, 1.18, 1.34, 1.51], [None, (0, 0), (0, 0)], None),
            ([0, 1.1, 1.51], [(0, 0)] * 2, None),
        ):
            with self.subTest(times=times, displacements=displacements):
                app.tracker.displacement.side_effect = displacements
                with patch('pokecave.time.monotonic', side_effect=times):
                    delta, _ = app.verify_move(self.scene)
                self.assertEqual(delta, expected)

    def test_snapshot_rejects_unrelated_terrain(self):
        from sqm_vision import SQMTracker
        tracker = SQMTracker.__new__(SQMTracker)
        tracker.roi = [0, 0, 256, 256]
        tracker.px_tile = 32
        tracker.anchor((4, 7), self.scene)
        unrelated = self.rng.integers(0, 256, self.scene.shape, dtype=np.uint8)
        self.assertFalse(tracker.confirm_stationary(unrelated))
        self.assertIsNone(tracker.displacement(tracker.last, unrelated))
        tracker.invalidate()
        self.assertFalse(tracker.confirm_stationary(self.scene))
        self.assertEqual(tracker.pos, [4, 7])

    def test_consensus_partial_then_complete(self):
        world=self.rng.integers(0,256,(800,1000),dtype=np.uint8)
        anchor=world[100:540,100:650].copy()
        for offset in (20,35,55):
            frame=world[100:540,100+offset:650+offset].copy()
            result=estimate_consensus_shift(anchor,frame,54.7)
            self.assertIsNotNone(result)
            dx=-result[0][0]/54.7
            accepted=abs(dx-round(dx))<=.18
            self.assertEqual(accepted,offset==55)

    def test_consensus_disagreement(self):
        with patch('sqm_vision.estimate_scene_shift',return_value=((55,0),.9)), patch('sqm_vision.estimate_feature_shift',return_value=((0,55),.9)), patch('sqm_vision.estimate_grid_shift',return_value=((0,0),.9)):
            self.assertIsNone(estimate_consensus_shift(self.scene,self.scene,54.7))

    def test_consensus_single_vote(self):
        with patch('sqm_vision.estimate_scene_shift',return_value=((55,0),.9)), patch('sqm_vision.estimate_feature_shift',return_value=None), patch('sqm_vision.estimate_grid_shift',return_value=None):
            self.assertIsNone(estimate_consensus_shift(self.scene,self.scene,54.7))

    def test_consensus_majority(self):
        with patch('sqm_vision.estimate_scene_shift',return_value=((55,0),.9)), patch('sqm_vision.estimate_feature_shift',return_value=((0,55),.9)), patch('sqm_vision.estimate_grid_shift',return_value=((54,1),.95)):
            result=estimate_consensus_shift(self.scene,self.scene,54.7)
            self.assertIsNotNone(result)
            np.testing.assert_allclose(result[0],(54.5,.5))

    def test_horizontal_shift(self):
        moved=np.roll(self.scene,16,axis=1)
        shift,_=estimate_scene_shift(self.scene,moved,16)
        np.testing.assert_allclose(shift,(16,0),atol=2)

    def test_diagonal_shift(self):
        moved=np.roll(self.scene,(16,-16),axis=(0,1))
        shift,_=estimate_scene_shift(self.scene,moved,16)
        np.testing.assert_allclose(shift,(-16,16),atol=2)

    def test_local_interference(self):
        moved=self.scene.copy()
        moved[:128,:128]=self.rng.integers(0,256,(128,128),dtype=np.uint8)
        shift,_=estimate_scene_shift(self.scene,moved,16)
        np.testing.assert_allclose(shift,(0,0),atol=2)

    def test_ambiguous_motion(self):
        with patch('sqm_vision.cv2.phaseCorrelate',side_effect=[((16,0),.9),((16,0),.9),((0,16),.9),((0,16),.9)]):
            self.assertIsNone(estimate_scene_shift(self.scene,self.scene,16))

    def test_blank_scene(self):
        blank=np.zeros_like(self.scene)
        self.assertIsNone(estimate_scene_shift(blank,blank,16))

    def test_feature_horizontal(self):
        moved=np.roll(self.scene,8,axis=1)
        result=estimate_feature_shift(self.scene,moved,16)
        self.assertIsNotNone(result)
        np.testing.assert_allclose(result[0],(8,0),atol=2)

    def test_feature_vertical(self):
        moved=np.roll(self.scene,-8,axis=0)
        result=estimate_feature_shift(self.scene,moved,16)
        self.assertIsNotNone(result)
        np.testing.assert_allclose(result[0],(0,-8),atol=2)

    def test_feature_blank(self):
        blank=np.zeros_like(self.scene)
        self.assertIsNone(estimate_feature_shift(blank,blank,16))

    def test_grid_realistic_scale(self):
        scene=self.rng.integers(0,256,(440,550),dtype=np.uint8)
        moved=np.roll(scene,55,axis=1)
        result=estimate_grid_shift(scene,moved,54.7)
        self.assertIsNotNone(result)
        np.testing.assert_allclose(result[0],(55,0),atol=2)

    def test_grid_animated_region(self):
        scene=self.rng.integers(0,256,(440,550),dtype=np.uint8)
        moved=np.roll(scene,-55,axis=0)
        moved[:150,:180]=self.rng.integers(0,256,(150,180),dtype=np.uint8)
        result=estimate_grid_shift(scene,moved,54.7)
        self.assertIsNotNone(result)
        np.testing.assert_allclose(result[0],(0,-55),atol=2)

    def test_grid_blank(self):
        blank=np.zeros((440,550),dtype=np.uint8)
        self.assertIsNone(estimate_grid_shift(blank,blank,54.7))

    def test_stationary_animation(self):
        scene=self.rng.integers(0,256,(440,550),dtype=np.uint8)
        moved=scene.copy()
        moved[200:230,250:280]=self.rng.integers(0,256,(30,30),dtype=np.uint8)
        self.assertTrue(same_stationary_scene(scene,moved,54.7))

    def test_stationary_repeated_effects(self):
        scene=self.rng.integers(0,256,(440,550),dtype=np.uint8)
        previous=scene.copy()
        for i in range(20):
            moved=scene.copy()
            y=120+(i*17)%180
            x=150+(i*23)%200
            moved[y:y+55,x:x+55]=self.rng.integers(0,256,(55,55),dtype=np.uint8)
            self.assertTrue(same_stationary_scene(previous,moved,54.7),msg=f"False movement at frame {i}")
            previous=moved

    def test_recovery_rejects_diagonal(self):
        world=self.rng.integers(0,256,(800,1000),dtype=np.uint8)
        anchor=world[100:540,100:650].copy()
        moved=world[155:595,155:705].copy()
        moved[180:235,220:275]=anchor[180:235,220:275]
        self.assertFalse(same_stationary_scene(anchor,moved,54.7))

    def test_recovery_accepts_local_effect(self):
        anchor=self.rng.integers(0,256,(440,550),dtype=np.uint8)
        moved=anchor.copy()
        moved[150:250,200:300]=self.rng.integers(0,256,(100,100),dtype=np.uint8)
        self.assertTrue(same_stationary_scene(anchor,moved,54.7))

    def test_recovery_rejects_unrelated_scene(self):
        anchor=self.rng.integers(0,256,(440,550),dtype=np.uint8)
        moved=self.rng.integers(0,256,(440,550),dtype=np.uint8)
        self.assertFalse(same_stationary_scene(anchor,moved,54.7))

    def test_stationary_reject_movement(self):
        scene=self.rng.integers(0,256,(440,550),dtype=np.uint8)
        self.assertFalse(same_stationary_scene(scene,np.roll(scene,55,axis=1),54.7))

    def test_grid_closed_route(self):
        scene=self.rng.integers(0,256,(440,550),dtype=np.uint8)
        position=np.zeros(2,dtype=int)
        for dx,dy in [(1,0)]*5+[(0,1)]*2+[(-1,0)]*5+[(0,-1)]*2:
            moved=np.roll(scene,(-dy*55,-dx*55),axis=(0,1))
            result=estimate_grid_shift(scene,moved,54.7)
            self.assertIsNotNone(result)
            delta=np.rint(-np.array(result[0])/54.7).astype(int)
            np.testing.assert_array_equal(delta,(dx,dy))
            position+=delta
            scene=moved
        np.testing.assert_array_equal(position,(0,0))

    def test_grid_non_wrapping_route(self):
        world=self.rng.integers(0,256,(900,1100),dtype=np.uint8)
        x,y=275,220
        detected=np.zeros(2,dtype=int)
        scene=world[y:y+440,x:x+550].copy()
        for dx,dy in [(1,0)]*3+[(0,1)]*2+[(-1,0)]*3+[(0,-1)]*2:
            x+=dx*55
            y+=dy*55
            moved=world[y:y+440,x:x+550].copy()
            result=estimate_grid_shift(scene,moved,54.7)
            self.assertIsNotNone(result)
            np.testing.assert_allclose(result[0],(-dx*55,-dy*55),atol=2)
            detected-=np.rint(np.asarray(result[0])/54.7).astype(int)
            np.testing.assert_array_equal(detected,((x-275)//55,(y-220)//55))
            scene=moved
        self.assertEqual((x,y),(275,220))
        np.testing.assert_array_equal(detected,(0,0))

    def test_grid_long_cardinal_route(self):
        world=self.rng.integers(0,256,(1800,2400),dtype=np.uint8)
        x,y=550,440
        detected=np.zeros(2,dtype=int)
        scene=world[y:y+440,x:x+550].copy()
        for dx,dy in ([(1,0)]*10+[(0,1)]*5+[(-1,0)]*10+[(0,-1)]*5)*2:
            x+=dx*55
            y+=dy*55
            moved=world[y:y+440,x:x+550].copy()
            result=estimate_grid_shift(scene,moved,54.7)
            self.assertIsNotNone(result)
            np.testing.assert_allclose(result[0],(-dx*55,-dy*55),atol=2)
            detected-=np.rint(np.asarray(result[0])/54.7).astype(int)
            np.testing.assert_array_equal(detected,((x-550)//55,(y-440)//55))
            scene=moved
        self.assertEqual((x,y),(550,440))
        np.testing.assert_array_equal(detected,(0,0))

    def test_grid_diagonal_closed_route(self):
        world=self.rng.integers(0,256,(1800,2400),dtype=np.uint8)
        x,y=550,440
        detected=np.zeros(2,dtype=int)
        scene=world[y:y+440,x:x+550].copy()
        for dx,dy in [(1,1)]*5+[(-1,1)]*5+[(-1,-1)]*5+[(1,-1)]*5:
            x+=dx*55
            y+=dy*55
            moved=world[y:y+440,x:x+550].copy()
            result=estimate_grid_shift(scene,moved,54.7)
            self.assertIsNotNone(result)
            np.testing.assert_allclose(result[0],(-dx*55,-dy*55),atol=2)
            detected-=np.rint(np.asarray(result[0])/54.7).astype(int)
            np.testing.assert_array_equal(detected,((x-550)//55,(y-440)//55))
            scene=moved
        self.assertEqual((x,y),(550,440))
        np.testing.assert_array_equal(detected,(0,0))

    def test_lure_distinct_matches(self):
        template=self.rng.integers(0,256,(8,18),dtype=np.uint8)
        scene=self.scene.copy()
        for y,x in [(10,10),(50,60),(100,120),(180,200),(220,20)]:
            scene[y:y+8,x:x+18]=template
        self.assertEqual(count_matches(scene,template),5)

    def test_lure_missing_or_flat_template(self):
        self.assertIsNone(count_matches(None,self.scene))
        self.assertIsNone(count_matches(self.scene,np.zeros((8,18),dtype=np.uint8)))

if __name__=='__main__':
    unittest.main()
