"""Visual detection for the second Battle row and ordered Poké Bar clicks."""
from itertools import cycle
from threading import Lock
import time

import cv2

import numpy as np


def cycle_pokemon(points, stop, click, interval=1.5):
    for point in cycle(points):
        if stop.is_set():
            return
        while not click(point):
            if stop.wait(.1):
                return
        if stop.wait(interval):
            return


def battle_bars(frame, empty, kernel):
    """Find narrow horizontal features that were absent from the empty panel."""
    changed = cv2.absdiff(frame, empty) >= 24
    pixels = frame.astype(np.int16)
    bars = np.zeros(frame.shape, dtype=np.uint8)
    # A health bar has contrast against the pixels above and below it.
    center = pixels[3:-3]
    above, below = pixels[:-6], pixels[6:]
    bars[3:-3] = changed[3:-3] & (
        ((center - above >= 18) & (center - below >= 18))
        | ((above - center >= 18) & (below - center >= 18))
    )
    return cv2.morphologyEx(bars, cv2.MORPH_OPEN, kernel,
                            borderType=cv2.BORDER_CONSTANT, borderValue=0)


class BattlePresence:
    """Share an empty-panel comparison between the two combat workers."""

    def __init__(self, capture, empty):
        self.capture = capture
        self.empty = empty
        bar_width = max(12, min(24, empty.shape[1] // 4))
        self.bar_kernel = np.ones((1, bar_width | 1), dtype=np.uint8)
        self.short_bar_kernel = np.ones((1, 3), dtype=np.uint8)
        self.bar_starts = None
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
                self.bar_starts = None
                return False

            short_bars = battle_bars(frame, self.empty, self.short_bar_kernel)
            # Use an odd kernel so the opening preserves the bar's left edge.
            full_bars = cv2.morphologyEx(short_bars, cv2.MORPH_OPEN, self.bar_kernel,
                                         borderType=cv2.BORDER_CONSTANT, borderValue=0)
            starts = full_bars.astype(bool)
            starts[:, 1:] &= full_bars[:, :-1] == 0
            occupied = bool(starts.any())
            if self.active and self.bar_starts is not None:
                # A short fragment can sustain detection only near a known bar start.
                nearby = cv2.dilate(short_bars, np.ones((3, 5), dtype=np.uint8))
                retained = self.bar_starts & nearby.astype(bool)
                if retained.any():
                    occupied = True
                    starts |= retained
            if occupied:
                self.bar_starts = starts
            if occupied == self.active:
                self.streak = 0
            else:
                self.streak += 1
                if self.streak >= 2:
                    self.active = occupied
                    if not occupied:
                        self.bar_starts = None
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
        if count >= self.limit:
            self.frames = min(3, self.frames + 1)
            self.empty_frames = 0
        else:
            self.frames = 0
            self.empty_frames = min(2, self.empty_frames + 1)


class BattleLure:
    """Count Battle entries and wait for an empty list once combat starts."""

    def __init__(self, empty, row_height, limit):
        self.empty = empty
        self.row_height = row_height
        self.limit = limit
        self.reset()
        self.bar_kernel = np.ones((1, max(12, min(24, empty.shape[1] // 4))), dtype=np.uint8)

    def reset(self):
        self.frames = self.empty_frames = 0
        self.engaged = False

    def observe(self, frame):
        if frame is None or frame.shape != self.empty.shape:
            self.frames = self.empty_frames = 0
            return
        bars = battle_bars(frame, self.empty, self.bar_kernel)
        # Keep a continuous bar on a row boundary from counting as two enemies.
        lines = np.flatnonzero(bars.any(axis=1))
        bands = np.split(lines, np.flatnonzero(np.diff(lines) > 1) + 1)
        visible_rows = len(bars) // self.row_height
        rows = {(int(band[0]) + int(band[-1])) // (2 * self.row_height)
                for band in bands if band.size}
        count = sum(row < visible_rows for row in rows)
        if count >= self.limit:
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


class LureGate:
    """Pause route navigation while the calibrated enemy threshold is met."""
    def __init__(self, detector, capture, cancel, stop_walk, notify, *, disabled=None):
        self.detector = detector
        self.capture = capture
        self.cancel = cancel
        self.stop_walk = stop_walk
        self.notify = notify
        self.next_sample = 0
        self.disabled = disabled

    def wait_clear(self, walking, *, while_paused=None):
        if time.monotonic() < self.next_sample:
            return False
        interrupted = False
        missing_since = None
        while not self.cancel.is_set():
            if self.disabled is not None and self.disabled.is_set():
                self.detector.reset()
                self.next_sample = 0
                if interrupted:
                    self.notify("Lure desligado. Retomando a Hunt.")
                return interrupted
            frame = self.capture()
            self.detector.observe(frame)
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
            if interrupted and while_paused is not None and not self.cancel.is_set():
                if self.disabled is None or not self.disabled.is_set():
                    while_paused()
            self.cancel.wait(.18)
        return interrupted
