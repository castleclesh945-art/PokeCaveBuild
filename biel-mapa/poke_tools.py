"""Visual detection for the second Battle row and ordered Poké Bar clicks."""
from itertools import cycle
from threading import Lock
import time

import cv2

import numpy as np


def cycle_pokemon(points, stop, click, *, interval=1.5):
    for point in cycle(points):
        if stop.is_set():
            return
        while not click(point):
            if stop.wait(.1):
                return
        if stop.wait(interval):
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
        self.frame_available = False
        self.aim_reference = None
        self.aim_visible = False
        self.kernel = np.ones((3, 3), dtype=np.uint8)

    def reset(self):
        with self.lock:
            self.next_read = self.streak = 0
            self.active = False
            self.aim_visible = False

    def ready(self):
        with self.lock:
            if time.monotonic() < self.next_read:
                return self.active
            frame = self.capture()
            self.next_read = time.monotonic() + .09
            self.frame_available = frame is not None and frame.shape == self.empty.shape
            if not self.frame_available:
                self.aim_visible = False
                self.streak = 0
                self.active = False
                return False

            if self.aim_reference is not None:
                (x, y, w, h), selected = self.aim_reference
                patch = frame[y:y+h, x:x+w]
                empty = self.empty[y:y+h, x:x+w]
                difference = cv2.absdiff(patch, selected).mean()
                separation = cv2.absdiff(selected, empty).mean()
                self.aim_visible = difference <= max(5, separation * .35)

            # The first Battle entry can render as thin text and a narrow life bar.
            # Detect a newly bright horizontal run before filtering out thin noise.
            interior = frame[2:-2, 2:-2].astype(np.int16)
            empty_interior = self.empty[2:-2, 2:-2].astype(np.int16)
            brighter = (interior - empty_interior >= 24).astype(np.uint8)
            bar_width = max(12, min(24, brighter.shape[1] // 3))
            life_bar = (brighter.shape[1] >= bar_width and cv2.morphologyEx(
                brighter, cv2.MORPH_OPEN, np.ones((1, bar_width), dtype=np.uint8),
                borderType=cv2.BORDER_CONSTANT, borderValue=0).any())

            changed = (cv2.absdiff(frame, self.empty) >= 26).astype(np.uint8)
            changed = cv2.morphologyEx(changed, cv2.MORPH_OPEN, self.kernel)
            density = cv2.boxFilter(changed.astype(np.float32), -1, (8, 8), borderType=cv2.BORDER_CONSTANT)
            if not (life_bar or (frame.shape[1] < 40 and density.max() >= .55)):
                self.streak = 0
                self.active = False
            else:
                self.streak = min(2, self.streak + 1)
                self.active = self.streak >= 2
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
        if count >= self.limit:
            self.frames = min(3, self.frames + 1)
            self.empty_frames = 0
        else:
            self.frames = 0
            self.empty_frames = min(2, self.empty_frames + 1)


class LureGate:
    """Pause route navigation while the calibrated enemy threshold is met."""
    def __init__(self, detector, capture, cancel, stop_walk, notify):
        self.detector = detector
        self.capture = capture
        self.cancel = cancel
        self.stop_walk = stop_walk
        self.notify = notify
        self.next_sample = 0

    def wait_clear(self, walking):
        if time.monotonic() < self.next_sample:
            return False
        interrupted = False
        missing_since = None
        while not self.cancel.is_set():
            frame = self.capture()
            self.detector.observe(frame)
            if self.detector.frames >= 3 and not interrupted:
                if walking:
                    self.stop_walk()
                self.notify("Lure ativo. Aguardando diminuir a quantidade de inimigos perto do personagem.")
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
