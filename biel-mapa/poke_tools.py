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
