from threading import Event, Thread
import unittest

from attacks import repeat_attacks


class AttackLoopTests(unittest.TestCase):
    def test_attack_loop_repeats_and_can_stop_independently(self):
        stop = Event()
        route_active = Event()
        route_active.set()
        events = []
        actions = [("input", 0, ("key", 65, True)), ("input", 0, ("key", 65, False))]
        completed_two_cycles = Event()

        def send(vk, pressed):
            events.append((vk, pressed))
            if len(events) == 4:
                completed_two_cycles.set()
                stop.set()

        worker = Thread(target=repeat_attacks, args=(actions, stop, route_active.is_set, send,
                                                     lambda vk: events.append((vk, False))), daemon=True)
        worker.start()
        self.assertTrue(completed_two_cycles.wait(2))
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertTrue(route_active.is_set())
        self.assertEqual(events, [(65, True), (65, False)] * 2)

    def test_stop_releases_held_attack_key(self):
        stop = Event()
        released = []

        def send(vk, pressed):
            stop.set()

        repeat_attacks([("input", 0, ("key", 65, True))], stop, lambda: True, send, released.append)
        self.assertEqual(released, [65])
