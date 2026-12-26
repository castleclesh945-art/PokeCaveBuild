"""Visual detection for the second Battle row and ordered Poké Bar clicks."""
from itertools import cycle
from threading import Lock
import time

import cv2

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


class BattlePresence:
    """Share an empty-panel comparison between the two combat workers."""

    def __init__(self, capture, empty):
        self.capture = capture
        self.empty = empty
        self.lock = Lock()
        self.next_read = 0
        self.streak = 0
        self.active = False

    def ready(self):
        with self.lock:
            if time.monotonic() < self.next_read:
                return self.active
            frame = self.capture()
            self.next_read = time.monotonic() + .09
            if frame is None or frame.shape != self.empty.shape:
                self.streak = 0
                self.active = False
                return False

            changed = (cv2.absdiff(frame, self.empty) >= 26).astype(np.float32)
            density = cv2.boxFilter(changed, -1, (8, 8))
            occupied = density.max() >= .45
            if occupied == self.active:
                self.streak = 0
            else:
                self.streak += 1
                if self.streak >= 2:
                    self.active = occupied
                    self.streak = 0
            return self.active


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


class SceneLure:
    """Count matches of the calibrated enemy marker inside the selected area."""
    def __init__(self, template, limit):
        self.template = template
        self.limit = limit
        self.frames = self.empty_frames = 0

    def observe(self, frame):
        if frame is None or frame.max() <= 5:
            self.frames = self.empty_frames = 0
            return
        scores = cv2.matchTemplate(frame, self.template, cv2.TM_CCOEFF_NORMED)
        h, w = self.template.shape
        count = 0
        while count < self.limit:
            _, score, _, (x, y) = cv2.minMaxLoc(scores)
            if score < .90:
                break
            count += 1
            scores[max(0, y-h+1):y+h, max(0, x-w+1):x+w] = -1
        if self.limit is not None and count >= self.limit:
            self.frames = min(3, self.frames + 1)
            self.empty_frames = 0
        else:
            self.frames = 0
            self.empty_frames = min(2, self.empty_frames + 1)


class BattleLure:
    """Count Battle entries and wait for an empty list once combat starts."""

    def __init__(self, empty, row_height, limit):
        self.empty = empty.astype(np.int16)
        self.row_height = row_height
        self.limit = limit
        self.frames = self.empty_frames = 0
        self.engaged = False
        self.bar_kernel = np.ones((1, max(12, min(24, empty.shape[1] // 4))), dtype=np.uint8)

    def observe(self, frame):
        if frame is None or frame.shape != self.empty.shape:
            self.frames = self.empty_frames = 0
            return
        brighter = (frame.astype(np.int16) - self.empty >= 24).astype(np.uint8)
        bars = cv2.morphologyEx(brighter, cv2.MORPH_OPEN, self.bar_kernel,
                               borderType=cv2.BORDER_CONSTANT, borderValue=0)
        count = sum(bool(bars[y:y+self.row_height].any())
                    for y in range(0, len(bars)-self.row_height+1, self.row_height))
        if self.limit is not None and count >= self.limit:
            self.frames = min(3, self.frames + 1)
            self.empty_frames = 0
            if self.frames == 3:
                self.engaged = True
        elif self.engaged and count:
            self.frames = 3
            self.empty_frames = 0
        else:
            self.frames = 0
            self.empty_frames = min(2, self.empty_frames + 1)
            if self.empty_frames == 2:
                self.engaged = False


        return count


class BattleTab:
    """Target immediately, then cycle every two seconds with multiple enemies."""

    def __init__(self, tap, clock=time.monotonic):
        self.tap = tap
        self.clock = clock
        self.next_tap = None

    def observe(self, count):
        if count == 0:
            self.next_tap = None
            return
        if count is None:
            return
        if self.next_tap is None or (count >= 2 and self.clock() >= self.next_tap):
            if self.tap():
                self.next_tap = self.clock() + 2.0


class LureGate:
    """Pause route navigation while the calibrated enemy threshold is met."""
    def __init__(self, detector, capture, cancel, stop_walk, notify, *, tab=None, pause=True):
        self.detector = detector
        self.capture = capture
        self.cancel = cancel
        self.stop_walk = stop_walk
        self.notify = notify
        self.next_sample = 0
        self.tab = tab
        self.pause = pause

    def wait_clear(self, walking):
        if time.monotonic() < self.next_sample:
            return False
        interrupted = False
        missing_since = None
        while not self.cancel.is_set():
            frame = self.capture()
            count = self.detector.observe(frame)
            if self.tab is not None:
                self.tab.observe(count)
            if not self.pause:
                self.next_sample = time.monotonic() + .18
                return False
            if self.detector.frames >= 3 and not interrupted:
                if walking:
                    self.stop_walk()
                self.notify("Lure ativo. Aguardando o Battle esvaziar.")
                interrupted = True
            if self.detector.empty_frames >= 2:
                self.next_sample = time.monotonic() + .18
                return interrupted
            if self.detector.frames == 0 and self.detector.empty_frames == 0:
                now = time.monotonic()
                missing_since = now if missing_since is None else missing_since
                if now - missing_since >= 15:
                    raise RuntimeError("Lure indisponível: a área selecionada ficou sem imagem.")
            else:
                missing_since = None
            if not interrupted and self.detector.frames and self.next_sample:
                self.next_sample = time.monotonic() + .18
                return False
            self.cancel.wait(.18)
        return interrupted
