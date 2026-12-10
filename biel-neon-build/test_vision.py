import unittest
from unittest.mock import patch
import numpy as np
import cv2
from sqm_vision import estimate_scene_shift, estimate_feature_shift, estimate_grid_shift, same_stationary_scene
from sqm_vision import estimate_consensus_shift, estimate_calibration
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

    def test_calibration_scales(self):
        world=self.rng.integers(0,256,(800,1000),dtype=np.uint8)
        a=world[100:540,100:650].copy()
        for scale in (16,32,48,55,64):
            for dx,dy in ((scale,0),(0,-scale)):
                with self.subTest(scale=scale,dx=dx,dy=dy):
                    b=world[100+dy:540+dy,100+dx:650+dx].copy()
                    dist,_=estimate_calibration(a,b)
                    self.assertAlmostEqual(dist,scale,delta=2)

    def test_centered_minimap_tracks_terrain_around_the_fixed_crosshair(self):
        from sqm_vision import match_minimap_offset, minimap_step

        world = np.zeros((260, 300), dtype=np.uint8)
        for x, y, width, height, brightness in (
            (32, 36, 73, 52, 110), (130, 31, 58, 41, 180),
            (60, 125, 36, 72, 240), (155, 132, 65, 53, 95),
            (103, 61, 28, 10, 220), (96, 142, 59, 15, 185),
        ):
            world[y:y+height,x:x+width] = brightness

        def frame(dx,dy):
            scene = world[25+dy:205+dy,28+dx:218+dx].copy()
            scene[86:95,94:97] = 255
            scene[89:92,91:100] = 255
            return scene

        before = frame(0,0)
        after = frame(2,0)
        self.assertEqual(match_minimap_offset(before,after,[(x,0) for x in range(12)])[0], (2,0))
        self.assertEqual(minimap_step(before,after,2), (1,0))
        self.assertEqual(minimap_step(before,frame(-2,2),2), (-1,1))
        self.assertEqual(minimap_step(before,before.copy(),2), (0,0))
        self.assertEqual(minimap_step(before,frame(6,0),2,span=3), (3,0))
        self.assertIsNone(minimap_step(before,frame(6,0),2))
        flat = np.zeros_like(before)
        self.assertIsNone(minimap_step(flat,flat,2))

    def test_long_native_route_requires_a_distinct_destination_landmark(self):
        from types import SimpleNamespace
        from pokecave import App

        app = App.__new__(App)
        world = self.rng.integers(0, 256, (256,300), dtype=np.uint8)
        def frame(x):
            return world[:,x*2:x*2+256].copy()
        app.tracker = SimpleNamespace(px_tile=2, primary_frame=lambda frame:frame)
        app.visual_refs = {(x,0):[x] for x in range(1,6)}
        app.decode_reference = frame
        check = app.native_segment_landmark((0,0),(5,0),frame(0))
        self.assertIsNotNone(check)
        self.assertFalse(check(frame(4)))
        self.assertTrue(check(frame(5)))

        app.visual_refs[(5,0)] = [2]
        self.assertIsNone(app.native_segment_landmark((0,0),(5,0),frame(0)))
        del app.visual_refs[(3,0)]
        self.assertIsNone(app.native_segment_landmark((0,0),(5,0),frame(0)))

    def test_movement_trace_only_keeps_holds_with_every_checkpoint_confirmed(self):
        from movement_trace import confirmed_holds
        from navigation import TileMap

        tilemap=TileMap()
        tilemap.observe((0,0),(1,0))
        tilemap.observe((1,0),(2,0))
        events=[(.05,'right',True),(.70,'right',False)]
        points=[(0,(0,0)),(.35,(1,0)),(.75,(2,0))]
        hold=confirmed_holds(events,points,tilemap)
        self.assertAlmostEqual(hold[((0,0),(2,0))],.65)
        self.assertEqual(confirmed_holds(events,[points[0],points[2]],tilemap),{})

    def test_recorded_hold_releases_when_the_destination_is_seen(self):
        from threading import Event
        from types import SimpleNamespace
        from unittest.mock import Mock
        from pokecave import App

        app=App.__new__(App)
        app.target=SimpleNamespace(isActive=True)
        app.tracker=SimpleNamespace(
            rect=lambda:(100,200,400,400),roi=[20,30,180,160],px_tile=2,
            crop=Mock(return_value=self.scene),anchor=Mock(),
        )
        app.stop_event=SimpleNamespace(wait=Mock(return_value=False))
        app.pause_event,app.lure_hold=Event(),Event()
        app.pause_event.set()
        app.lure_hold.set()
        app.remember_tile=Mock()
        app.visual_delta_from_anchor=Mock(side_effect=[(1,0),(2,0),(2,0)])
        with patch('pokecave.pyautogui') as driver:
            self.assertTrue(app.walk_native_segment((0,0),(2,0),self.scene,hold=.7))
        driver.keyDown.assert_called_once_with('right',_pause=False)
        driver.keyUp.assert_called_once_with('right',_pause=False)
        driver.click.assert_not_called()

    def test_native_minimap_navigation_checks_arrival_and_cancels_on_stop(self):
        from threading import Event
        from types import SimpleNamespace
        from unittest.mock import Mock
        from navigation import TileMap
        from pokecave import App

        app = App.__new__(App)
        app.tilemap = TileMap()
        route = [{'type':'waypoint','position': [x,0]} for x in range(5)]
        for x in range(4):
            app.tilemap.observe((x,0),(x+1,0))
        stand = {'type':'stand','position':[2,0]}
        self.assertEqual(app.native_waypoints(route), [route[0],route[3],route[4]])
        self.assertIn(stand, app.native_waypoints(route[:2]+[stand]+route[3:]))

        app.target = SimpleNamespace(isActive=True)
        app.tracker = SimpleNamespace(
            rect=lambda: (100,200,400,400), roi=[20,30,180,160], px_tile=2,
            crop=Mock(return_value=self.scene), anchor=Mock(),
        )
        app.stop_event = SimpleNamespace(wait=Mock(return_value=False))
        app.pause_event, app.lure_hold = Event(), Event()
        app.pause_event.set()
        app.lure_hold.set()
        app.remember_tile = Mock()
        app.visual_delta_from_anchor = Mock(side_effect=[(1,0),(3,0),(3,0)])
        with patch('pokecave.pyautogui') as input:
            self.assertTrue(app.walk_native_segment((0,0),(3,0),self.scene))
            input.click.assert_called_once_with(216,310,_pause=False)
            input.press.assert_not_called()
            app.tracker.anchor.assert_called_once_with((3,0),self.scene)

            app.stop_event.wait.return_value = True
            self.assertFalse(app.walk_native_segment((0,0),(3,0),self.scene))
            input.press.assert_called_once_with('escape',_pause=False)

            input.press.reset_mock()
            app.stop_event.wait.return_value = False
            app.visual_delta_from_anchor.side_effect = [(0,1),(0,1)]
            app.anchor_observed_position = Mock(return_value=True)
            self.assertFalse(app.walk_native_segment((0,0),(3,0),self.scene))
            app.anchor_observed_position.assert_called_once_with((0,0),(0,1),self.scene)
            input.press.assert_called_once_with('escape',_pause=False)

    def test_route_does_not_probe_unmapped_tiles_when_passage_is_blocked(self):
        from threading import Event
        from types import SimpleNamespace
        from unittest.mock import Mock
        from navigation import TileMap
        from pokecave import App

        app = App.__new__(App)
        app.route = [{'type':'waypoint','position':[1,0]}]
        app.tilemap = TileMap()
        app.tilemap.observe((0,0),(1,0))
        app.tilemap.block((0,0),(1,0))
        app.tracker = SimpleNamespace(pos=[0,0],crop=lambda:self.scene,
                                      confirm_stationary=lambda frame:True)
        event = Event()
        app.stop_event = SimpleNamespace(is_set=event.is_set,wait=lambda delay:event.set())
        app.pause_event,app.lure_hold=Event(),Event()
        app.pause_event.set()
        app.lure_hold.set()
        app.run_repeat,app.run_correct,app.run_delay=False,True,0
        app.window_ready=lambda:True
        app.root=SimpleNamespace(after=lambda delay,callback:callback())
        app.status,app.send_step=Mock(),Mock()
        app.play()
        app.send_step.assert_not_called()
        self.assertIn('Caminho bloqueado',app.status.set.call_args.args[0])

    def test_map_paints_route_over_a_copy_of_the_confirmed_capture(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from navigation import TileMap
        from pokecave import App, CYAN, GREEN

        app = App.__new__(App)
        app.root = object()
        app.route = [{'position':[0,0]}, {'position':[1,0]}]
        app.route_goal = (1,0)
        app.tilemap = TileMap()
        app.tilemap.observe((0,0),(1,0))
        original = self.scene.copy()
        app.tracker = SimpleNamespace(valid=True, pos=[0,0], last=self.scene,
                                      px_tile=2, primary_frame=lambda frame: frame)
        window, canvas = Mock(), Mock()
        window.winfo_exists.return_value = True
        canvas.winfo_width.return_value = canvas.winfo_height.return_value = 256

        with patch('pokecave.tk.Toplevel', return_value=window), \
             patch('pokecave.tk.Canvas', return_value=canvas), \
             patch('pokecave.tk.Label'), patch('pokecave.tk.Checkbutton'), \
             patch('pokecave.tk.BooleanVar', return_value=SimpleNamespace(get=lambda: True)), \
             patch('PIL.ImageTk.PhotoImage', return_value='preview'):
            app.open_route_map()

        canvas.create_image.assert_called_once_with(128,128,image='preview')
        canvas.create_line.assert_called_once_with(128,128,130,128,fill=CYAN,width=3)
        self.assertTrue(any(call.kwargs.get('fill')==GREEN for call in canvas.create_oval.call_args_list))
        np.testing.assert_array_equal(self.scene,original)
        window.after.assert_called_once()

    def test_minimap_uses_terrain_view_when_the_map_does_not_change(self):
        from sqm_vision import SQMTracker

        tracker = SQMTracker.__new__(SQMTracker)
        tracker.roi, tracker.px_tile, tracker.minimap = [0, 0, 160, 144], 2, True
        tracker.support_roi, tracker.support_scale = [0, 144, 320, 320], 32
        minimap = np.zeros((144,160), dtype=np.uint8)
        world = self.rng.integers(0, 256, (400,450), dtype=np.uint8)

        def frame(x):
            pixels = np.zeros((464,320), dtype=np.uint8)
            pixels[:144,:160] = minimap
            pixels[144:] = world[:320,x:x+320]
            return pixels

        before, after = frame(0), frame(32)
        tracker.anchor((0,0), before)
        self.assertTrue(tracker.confirm_stationary(before.copy()))
        self.assertFalse(tracker.confirm_stationary(after))
        self.assertEqual(tracker.recording_displacement(before,after,allow_gap=False), (1,0))
        with patch('sqm_vision.minimap_step', return_value=(0,1)):
            self.assertIsNone(tracker.minimap_displacement(before,after))

    def test_minimap_route_records_and_returns_from_three_tiles_away(self):
        from threading import Event
        from types import SimpleNamespace
        from unittest.mock import Mock
        from navigation import TileMap
        from pokecave import App
        from sqm_vision import SQMTracker

        world = np.zeros((280, 320), dtype=np.uint8)
        for x, y, width, height, brightness in (
            (38,34,78,59,110), (139,34,61,42,180), (57,116,48,65,240),
            (141,129,71,66,95), (110,67,34,11,220), (101,151,53,17,185),
        ):
            world[y:y+height,x:x+width] = brightness
        position = [0, 0]

        def frame():
            x,y = (32 + value*2 for value in position)
            scene = world[y:y+180,x:x+190].copy()
            scene[86:95,94:97] = 255
            scene[89:92,91:100] = 255
            return scene

        tracker = SQMTracker.__new__(SQMTracker)
        tracker.roi, tracker.px_tile, tracker.minimap = [0, 0, 190, 180], 2, True
        tracker.pos = [0, 0]
        tracker.invalidate()
        tracker.crop = frame

        app = App.__new__(App)
        app.tracker, app.tilemap, app.route = tracker, TileMap(), []
        app.visual_refs, app.origin_reference = {}, None
        app.background = app.recording = app.running = app.closing = False
        app.worker = None
        app.render = Mock()
        app.status = Mock()
        app.target = SimpleNamespace(isActive=True)
        app.auto_save = SimpleNamespace(get=lambda: True)
        app.interval = SimpleNamespace(get=lambda: 1)
        app.root = SimpleNamespace(after=Mock(return_value='record-job'), after_cancel=Mock())
        app.toggle_record()
        for x in (1, 2):
            position[0] = x
            self.assertTrue(app.poll_recording())
        app.toggle_record()
        self.assertEqual(app.record_total_steps, 2)
        self.assertEqual([action['position'] for action in app.route], [[0,0],[1,0],[2,0]])

        position[1] = 3
        app.capture_position(manual_index=0)
        self.assertEqual(tracker.pos, [2,3])
        self.assertEqual(app.tilemap.route_entry(tracker.pos, (a['position'] for a in app.route)), 2)
        commands = []
        def move(direction):
            self.assertEqual(direction, 'up')
            commands.append(direction)
            position[1] -= 1

        app.send_step = move
        app.window_ready = lambda: True
        app.stop_event, app.pause_event, app.lure_hold = Event(), Event(), Event()
        app.pause_event.set()
        app.lure_hold.set()
        app.run_delay, app.run_repeat, app.run_correct = 0, False, True
        app.play()
        self.assertEqual(commands, ['up','up','up'])
        self.assertEqual(tracker.pos, [2,0])
        self.assertEqual(app.tilemap.export()['pending'], [])

        # A loaded route has saved terrain, but no current anchor.
        position[:] = [4,0]
        tracker.invalidate()
        app.capture_position(manual_index=0)
        self.assertEqual(tracker.pos, [4,0])
        self.assertEqual(app.tilemap.route_entry(tracker.pos, (a['position'] for a in app.route)), 2)

        # Replay the recorded straight run through the client-native click entry point.
        position[:] = [0,0]
        tracker.anchor(position,frame())
        tracker.rect = lambda: (100,200,500,400)
        app.run_native = True
        app.send_step = Mock(side_effect=AssertionError('Unexpected keyboard move'))

        def native_movement(px,py,**kwargs):
            self.assertEqual((px,py), (199,290))
            position[:] = [2,0]

        with patch('pokecave.pyautogui') as client_input:
            client_input.click.side_effect = native_movement
            app.play()
            client_input.click.assert_called_once()
            client_input.press.assert_not_called()
        app.send_step.assert_not_called()
        self.assertEqual(tracker.pos, [2,0])

        # Starting a one-shot route at its final point should still walk the route.
        app.run_native = False
        directions = []

        def replay_step(direction):
            self.assertIn(direction, ('left','right'))
            directions.append(direction)
            position[0] += -1 if direction == 'left' else 1

        app.send_step = replay_step
        app.play()
        self.assertEqual(directions, ['left','left','right','right'])
        self.assertEqual(tracker.pos, [2,0])

    def test_minimap_header_finds_the_panel_after_it_moves(self):
        from sqm_vision import SQMTracker

        header = self.rng.integers(0,256,(13,40),dtype=np.uint8)
        tracker = SQMTracker.__new__(SQMTracker)
        tracker.minimap = True
        tracker.roi = (11,27,82,84)
        tracker.map_header,tracker.header_offset = header,(2,17)
        for x,y in ((9,10),(176,139),(214,7),(21,163)):
            image = np.zeros((280,320),dtype=np.uint8)
            image[y:y+13,x:x+40] = header
            image[y+17:y+101,x+2:x+84] = 102
            tracker.screen = lambda: image
            self.assertTrue(np.all(tracker.crop()==102))
            self.assertEqual(tracker.active_roi,(x+2,y+17,82,84))
        image[22:35,175:215] = header
        with self.assertRaisesRegex(RuntimeError,'Cabeçalho'):
            tracker.crop()

    def test_f8_records_movement_even_if_the_first_map_read_fails(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from navigation import TileMap
        from pokecave import App

        app=App.__new__(App)
        app.closing=app.running=app.recording=app.background=False
        app.worker=None
        app.target=SimpleNamespace(isActive=True)
        app.tracker=SimpleNamespace(pos=[0,0])
        app.route=[]
        app.tilemap=TileMap()
        app.prepare_recording_vision=Mock()
        app.capture_position=Mock(side_effect=[ValueError('Mapa em leitura'),self.scene])
        app.render,app.remember_tile,app.status=Mock(),Mock(),Mock()
        app.root=SimpleNamespace(after=Mock())
        app.toggle_record()
        self.assertTrue(app.recording)
        self.assertEqual(app.route,[])
        app.capture_motion_key(SimpleNamespace(char='d'),True)
        app.capture_motion_key(SimpleNamespace(char='d'),False)
        self.assertEqual([event[1:] for event in app.motion_events],[('d',True),('d',False)])
        self.assertTrue(app.poll_recording())
        self.assertEqual(app.route[0]['position'],[0,0])

    def test_first_f8_configures_the_selected_client_without_opening_settings(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from navigation import TileMap
        from pokecave import App

        app = App.__new__(App)
        app.closing = app.running = app.recording = app.background = False
        app.worker = None
        app.target = SimpleNamespace(isActive=True,activate=Mock())
        app.tracker = None
        app.route = []
        app.tilemap = TileMap()
        app.render,app.remember_tile,app.status = Mock(),Mock(),Mock()
        app.root = SimpleNamespace(after=Mock())
        tracker = SimpleNamespace(calibrated=True,pos=[0,0],win=SimpleNamespace(withdraw=Mock()))
        def auto_setup():
            tracker.calibrated = True

        tracker.auto_setup_minimap = Mock(side_effect=auto_setup)
        tracker.crop = Mock(side_effect=RuntimeError('Cabeçalho antigo'))
        app.capture_position = Mock(return_value=self.scene)
        with patch('sqm_vision.SQMTracker',return_value=tracker), patch('pokecave.time.sleep'):
            app.toggle_record()
        tracker.win.withdraw.assert_called_once()
        tracker.auto_setup_minimap.assert_called_once()
        tracker.crop.assert_not_called()
        self.assertTrue(app.recording)
        self.assertEqual(app.route[0]['position'],[0,0])

    def test_automatic_minimap_setup_recovers_four_pixel_scale(self):
        from types import SimpleNamespace
        from sqm_vision import SQMTracker

        tracker = SQMTracker.__new__(SQMTracker)
        tilemap = self.rng.integers(0,5,(40,48),dtype=np.uint8)*49
        image = np.repeat(np.repeat(tilemap,4,axis=0),4,axis=1)
        tracker.target = object()
        tracker.screen = lambda:image
        icon = np.zeros((48,16,4),dtype=np.uint8)
        assets = SimpleNamespace(is_file=lambda:True,read_bytes=lambda:b'icon')
        class Assets:
            def __truediv__(self,name):
                return assets
        with patch('sqm_vision.client_minimap_assets',return_value=Assets()), \
             patch('sqm_vision.cv2.imdecode',return_value=icon), \
             patch('sqm_vision.find_panel',return_value=(12,12,160,144)):
            tracker.auto_setup_minimap()
        self.assertTrue(tracker.calibrated)
        self.assertTrue(tracker.minimap)
        self.assertEqual(tracker.px_tile,4)

    def test_action_sequence_accepts_game_hotkeys_and_preserves_the_interval(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from action_window import ActionWindow

        actions = ActionWindow.__new__(ActionWindow)
        actions.recording = False
        actions.worker = None
        target = object()
        actions.get_target = lambda: target
        actions.commands = SimpleNamespace(get=lambda:'F1 F2 F3')
        actions.interval = SimpleNamespace(get=lambda:'0,5')
        actions.input = SimpleNamespace(KEYBOARD_KEYS=['f1','f2','f3','f9'])
        actions.status = Mock()
        actions.use_keys()
        self.assertEqual(actions.events, [(0,'key','f1'),(.5,'key','f2'),(1,'key','f3')])
        self.assertEqual(actions.length, 1.5)
        self.assertIs(actions.target, target)
        actions.commands.get = lambda:'F1 F9'
        actions.use_keys()
        self.assertIn('F9',actions.status.set.call_args.args[0])
        self.assertEqual(len(actions.events),3)

    def test_actions_replay_keys_and_relative_clicks_without_moving_the_route(self):
        from threading import Event
        from types import SimpleNamespace
        from unittest.mock import Mock
        from action_window import ActionWindow

        actions = ActionWindow.__new__(ActionWindow)
        actions.target = SimpleNamespace(left=100,top=150,width=320,height=240,isActive=True)
        actions.get_target = lambda:actions.target
        actions.input = Mock()
        actions.stop_event = Event()
        actions.events = [(0,'key','f1'),(.4,'click',(30,50,'left'))]
        actions.length = 1.2
        actions.closed = False
        actions.root = SimpleNamespace(after=lambda delay,callback:callback())
        actions.status = Mock()
        actions.wait_active = Mock(side_effect=[True,True,False])
        actions.replay()
        actions.input.keyDown.assert_called_once_with('f1',_pause=False)
        actions.input.keyUp.assert_called_once_with('f1',_pause=False)
        actions.input.click.assert_called_once_with(130,200,button='left',_pause=False)
        self.assertEqual([call.args[0] for call in actions.wait_active.call_args_list[:2]], [0,.4])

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

    def test_playback_confirms_two_frames_without_an_extra_capture_delay(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from pokecave import App

        app = App.__new__(App)
        before, first, second = object(), object(), object()
        app.tracker = SimpleNamespace(
            crop=Mock(side_effect=[first, second]),
            recording_displacement=Mock(return_value=(1, 0)),
        )
        app.stop_event = SimpleNamespace(is_set=lambda: False, wait=Mock(return_value=False))
        with patch('pokecave.time.monotonic', side_effect=[0, 0, .040, .040, .080]):
            self.assertEqual(app.verify_move(before), ((1, 0), second))
        self.assertEqual(app.tracker.crop.call_count, 2)
        app.stop_event.wait.assert_called_once_with(0)

        app.tracker.crop.reset_mock(side_effect=True)
        app.tracker.crop.return_value = first
        app.stop_event.wait.return_value = True
        with patch('pokecave.time.monotonic', side_effect=[0, 0, .010]):
            self.assertEqual(app.verify_move(before), (None, None))
        app.tracker.crop.assert_called_once()

    def test_playback_rejects_a_multi_tile_jump(self):
        from sqm_vision import SQMTracker

        tracker = SQMTracker.__new__(SQMTracker)
        tracker.px_tile = 32
        world = self.rng.integers(0, 256, (320, 640), dtype=np.uint8)
        before = world[:, :320].copy()
        after = world[:, 64:384].copy()
        self.assertEqual(tracker.recording_displacement(before, after), (2, 0))
        self.assertIsNone(tracker.recording_displacement(before, after, allow_gap=False))

    def test_recording_confirms_grid_only_step_across_frames(self):
        from sqm_vision import SQMTracker

        tracker = SQMTracker.__new__(SQMTracker)
        tracker.px_tile = 32
        world = self.rng.integers(0, 256, (320, 450), dtype=np.uint8)
        before = world[:, :320].copy()
        after = world[:, 32:352].copy()
        with patch('sqm_vision.estimate_scene_shift', return_value=None), \
             patch.object(tracker, 'displacement', return_value=None):
            self.assertIsNone(tracker.recording_displacement(before, after))
            self.assertEqual(tracker.recording_displacement(before, after), (1, 0))
            self.assertEqual(tracker.recording_displacement(before, after), (1, 0))
            self.assertEqual(tracker.recording_displacement(before, before), (0, 0))
            self.assertIsNone(tracker.recording_displacement(before, after))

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

    def test_record_and_replay_recovers_without_skipping_destination(self):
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
        app.interval = SimpleNamespace(get=lambda: 1)
        world = self.rng.integers(0, 256, (480, 560), dtype=np.uint8)
        position = [0, 0]

        def frame():
            x, y = (64 + coordinate * 32 for coordinate in position)
            return world[y:y+320, x:x+320].copy()

        app.tracker = SQMTracker.__new__(SQMTracker)
        app.tracker.roi = [0, 0, 320, 320]
        app.tracker.px_tile = 32
        app.tracker.anchor(position, frame())
        app.tracker.crop = frame
        app.target = SimpleNamespace(isActive=True)
        app.window_ready = lambda: True
        app.stop_event, app.pause_event, app.lure_hold = Event(), Event(), Event()
        app.pause_event.set()
        app.lure_hold.set()
        app.run_delay, app.run_repeat, app.run_correct = 0, False, True
        app.status = Mock()
        scheduled = Mock(return_value='record-job')
        app.root = SimpleNamespace(after=scheduled, after_cancel=Mock())
        app.closing = app.running = app.recording = False
        app.worker = None
        app.capture_position = frame

        app.toggle_record()
        self.assertTrue(app.recording)
        for x in (1, 2):
            position[0] = x
            self.assertTrue(app.poll_recording())
        app.toggle_record()
        self.assertFalse(app.recording)
        self.assertEqual(app.record_total_steps, 2)
        self.assertEqual([point['position'] for point in app.route], [[0, 0], [1, 0], [2, 0]])

        position[:] = [0, 0]
        app.tracker.anchor(position, frame())
        app.tilemap.observe((0, 1), (1, 0))
        app.root.after = lambda delay, callback: callback()
        reached = []

        def move(direction):
            commands = [(0, 'right', (0, 1)), (1, 'pageup', (1, 0)), (2, 'right', (2, 0))]
            index, expected, destination = commands[len(reached)]
            self.assertEqual(direction, expected, msg=f'Unexpected command {index}')
            position[:] = destination
            reached.append(destination)

        app.send_step = move
        app.play()
        self.assertEqual(reached, [(0, 1), (1, 0), (2, 0)])
        self.assertEqual(app.tracker.pos, [2, 0])

        # Resume after moving one SQM off the map from the last trusted position.
        position[:] = [1, 0]
        app.tracker.anchor(position, frame())
        position[:] = [1, -1]
        app.background = False
        app.match_location = Mock(side_effect=ValueError('Nenhum SQM'))
        del app.capture_position
        app.capture_position(manual_index=0)
        self.assertEqual(app.tracker.pos, [1, -1])
        reached.clear()
        commands = iter([('down', (1, 0)), ('right', (2, 0))])

        def resume_move(direction):
            expected, destination = next(commands)
            self.assertEqual(direction, expected)
            position[:] = destination
            reached.append(destination)

        app.send_step = resume_move
        app.play()
        self.assertEqual(reached, [(1, 0), (2, 0)])
        self.assertEqual(app.tracker.pos, [2, 0])

        # An unexpected adjacent location can be recovered during the run too.
        position[:] = [2, 1]
        self.assertTrue(app.recover_location())
        self.assertEqual(app.tracker.pos, [2, 1])
        self.assertEqual(app.tilemap.route_entry(app.tracker.pos, ((0, 0), (1, 0), (2, 0))), 2)

    def test_known_route_point_can_be_confirmed_when_visual_match_fails(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from navigation import TileMap
        from pokecave import App
        from sqm_vision import SQMTracker

        app = App.__new__(App)
        tracker = SQMTracker.__new__(SQMTracker)
        tracker.roi, tracker.px_tile = [0, 0, 256, 256], 32
        tracker.pos = [0, 0]
        tracker.invalidate()
        tracker.crop = Mock(return_value=self.scene)
        app.tracker = tracker
        app.route = [{'position': [0, 0]}, {'position': [1, 0]}]
        app.tilemap = TileMap()
        app.tilemap.observe((0, 0), (1, 0))
        app.background = False
        app.root = None
        app.target = SimpleNamespace(isActive=True, activate=Mock())
        app.match_location = Mock(side_effect=ValueError('Nenhum SQM'))
        app.remember_tile = Mock()
        with patch('pokecave.time.sleep'), patch('pokecave.messagebox.askyesno', side_effect=[False, True, True]) as confirm:
            with self.assertRaisesRegex(ValueError, 'Nenhum SQM'):
                app.capture_position()
            confirm.assert_not_called()
            with self.assertRaisesRegex(ValueError, 'Localização não confirmada'):
                app.capture_position(manual_index=0)
            self.assertFalse(tracker.valid)
            app.capture_position(manual_index=0)
            self.assertEqual(tracker.pos, [0, 0])
            tracker.invalidate()
            app.capture_position(manual_index=1)
            self.assertEqual(tracker.pos, [1, 0])
            app.remember_tile.assert_called_with((1, 0), self.scene)

    def test_stand_uses_the_confirmed_frame_without_a_second_capture(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from navigation import TileMap
        from pokecave import App

        app = App.__new__(App)
        app.running, app.recording = False, True
        app.route = [{'type':'waypoint','position':[0,0]}]
        app.tilemap = TileMap()
        app.tilemap.observe((0,0),(1,0))
        app.tracker = SimpleNamespace(pos=[1,0], crop=Mock(side_effect=AssertionError('extra capture')))
        app.record_confirmed_frame = self.scene
        app.poll_recording = Mock(side_effect=[True,True,False])
        app.origin_reference = {'position':[0,0]}
        app.render,app.status,app.remember_tile = Mock(),Mock(),Mock()
        app.add_stand(hotkey=True)
        app.tracker.pos = [0,0]
        app.add_stand(hotkey=True)
        app.add_stand(hotkey=True)
        self.assertEqual([p['position'] for p in app.route], [[0,0],[1,0],[0,0]])
        app.tracker.crop.assert_not_called()
        self.assertIn('Stand não registrado',app.status.set.call_args.args[0])

    def test_f9_and_stand_select_the_correct_manual_reference(self):
        from threading import Event
        from types import SimpleNamespace
        from unittest.mock import Mock
        from pokecave import App

        app = App.__new__(App)
        app.target = object()
        app.route = [
            {'type': 'waypoint', 'position': [0, 0]},
            {'type': 'waypoint', 'position': [1, 0]},
        ]
        app.recording = app.running = app.closing = False
        app.worker = None
        app.stop_event, app.pause_event = Event(), Event()
        app.delay = SimpleNamespace(get=lambda: 50)
        app.repeat = SimpleNamespace(get=lambda: False)
        app.correct = SimpleNamespace(get=lambda: True)
        app.status = Mock()
        app.capture_position = Mock(return_value=self.scene)
        app.prepare_recording_vision = Mock()
        with patch('pokecave.pyautogui', object()), patch('pokecave.threading.Thread') as thread:
            app.start()
        app.prepare_recording_vision.assert_called_once()
        app.capture_position.assert_called_once_with(manual_index=0)
        thread.return_value.start.assert_called_once()

        app.running = False
        app.tree = SimpleNamespace(selection=lambda: ('second-row',), index=lambda row: 1)
        app.tracker = SimpleNamespace(pos=[1, 0])
        app.tilemap = SimpleNamespace(edges={(1, 0): set()})
        app.origin_reference = {'position': [0, 0]}
        app.render = Mock()
        app.remember_tile = Mock()
        app.capture_position.reset_mock()
        app.add_stand(hotkey=True)
        app.capture_position.assert_called_once_with(manual_index=1)
        self.assertEqual(app.route[-1], {'type': 'stand', 'position': [1, 0], 'wait': 0})

    def test_find_route_origin_with_one_obscured_region(self):
        from types import SimpleNamespace
        from pokecave import App

        initial = self.scene.copy()
        obscured = initial.copy()
        obscured[:128, :128] = self.rng.integers(0, 256, (128, 128), dtype=np.uint8)
        self.assertLess(cv2.matchTemplate(initial, obscured, cv2.TM_CCOEFF_NORMED)[0, 0], .90)
        app = App.__new__(App)
        app.visual_refs = {}
        app.origin_reference = None
        app.remember_tile((0, 0), initial)
        app.remember_tile((1, 0), np.roll(initial, 32, axis=1))
        app.tracker = SimpleNamespace(crop=lambda: obscured)
        score, position = app.match_location()
        self.assertGreaterEqual(score, .90)
        self.assertEqual(position, (0, 0))
        unrelated = self.rng.integers(0, 256, initial.shape, dtype=np.uint8)
        with self.assertRaisesRegex(ValueError, 'Nenhum SQM'):
            app.match_location(unrelated)

    def test_stationary_sqm_tolerates_local_animation_but_rejects_motion(self):
        world = self.rng.integers(0, 256, (480, 560), dtype=np.uint8)
        first = world[64:384, 64:384].copy()
        same_tile = first.copy()
        same_tile[:160, :160] = self.rng.integers(0, 256, (160, 160), dtype=np.uint8)
        next_tile = world[64:384, 96:416].copy()
        self.assertTrue(same_stationary_scene(first, same_tile, 32))
        self.assertFalse(same_stationary_scene(first, next_tile, 32))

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
