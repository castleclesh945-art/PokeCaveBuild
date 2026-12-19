"""Visual detection for the second Battle row and ordered Poké Bar clicks."""
from itertools import cycle

import numpy as np


def cycle_pokemon(points, stop, click):
    for point in cycle(points):
        if stop.is_set():
            return
        while not click(point):
            if stop.wait(.1):
                return
        if stop.wait(2.0):
            return


class BattleSlot:
    def __init__(self, empty):
        self.empty = empty.ravel()[::3].astype(np.int16)
        self.frames = 0
        self.empty_frames = 0
        self.targeted = False

    def observe(self, frame):
        if frame is None:
            self.frames = self.empty_frames = 0
            return False
        sample = frame.ravel()[::3].astype(np.int16)
        if sample.max() <= 5:
            self.frames = self.empty_frames = 0
            return False
        if np.count_nonzero(np.abs(sample - self.empty) >= 26) * 100 >= sample.size * 12:
            self.frames = min(3, self.frames + 1)
            self.empty_frames = 0
        else:
            self.frames = 0
            self.empty_frames += 1
            if self.empty_frames >= 2:
                self.targeted = False
        return self.frames >= 3 and not self.targeted


class LureGate:
    """Pause route navigation while the calibrated enemy threshold row is occupied."""
    def __init__(self, empty, capture, cancel, stop_walk, notify):
        self.slot = BattleSlot(empty)
        self.capture = capture
        self.cancel = cancel
        self.stop_walk = stop_walk
        self.notify = notify
        self.next_sample = 0

    def wait_clear(self, walking):
        import time

        if time.monotonic() < self.next_sample:
            return False
        interrupted = False
        missing_since = None
        while not self.cancel.is_set():
            frame = self.capture()
            self.slot.observe(frame)
            if self.slot.frames >= 3 and not interrupted:
                if walking:
                    self.stop_walk()
                self.notify("Lure ativo. Aguardando o Battle baixar.")
                interrupted = True
            if self.slot.empty_frames >= 2:
                self.next_sample = time.monotonic() + .18
                return interrupted
            if self.slot.frames == 0 and self.slot.empty_frames == 0:
                now = time.monotonic()
                missing_since = now if missing_since is None else missing_since
                if now - missing_since >= 15:
                    raise RuntimeError("Lure indisponível: a área do Battle ficou sem imagem.")
            else:
                missing_since = None
            if not interrupted and self.slot.frames and self.next_sample:
                self.next_sample = time.monotonic() + .18
                return False
            self.cancel.wait(.18)
        return interrupted
