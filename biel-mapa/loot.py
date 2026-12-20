"""Collect visible loot at Hunt stops using calibrated screen regions."""
import cv2
import numpy as np


def crop(frame, rect):
    x, y, w, h = rect
    return frame[y:y+h, x:x+w]


def slots_in_row(rect, count):
    x, y, w, h = rect
    edges = [x + w * i // count for i in range(count + 1)]
    return [(left, y, right-left, h) for left, right in zip(edges, edges[1:])]


def collect_loot(read, click, cancel, config):
    area, bodies, header, header_sample, slots, empty_slot, close = config
    attempted = []

    def open_panel(frame):
        return frame is not None and cv2.matchTemplate(
            crop(frame, header), header_sample, cv2.TM_CCOEFF_NORMED
        )[0, 0] >= .85

    def wait_for(predicate):
        for _ in range(10):
            if cancel.wait(.1):
                return None
            frame = read()
            if frame is not None and predicate(frame):
                return frame
        return None

    def occupied(frame):
        found = []
        for x, y, w, h in slots:
            slot = crop(frame, (x, y, w, h))
            sample = cv2.resize(slot, (empty_slot.shape[1], empty_slot.shape[0]))
            if np.mean(cv2.absdiff(sample, empty_slot) >= 28) >= .12:
                found.append((x, y, w, h))
        return found

    for _ in range(5):
        if cancel.is_set():
            return
        frame = read()
        if frame is None or open_panel(frame):
            return
        scene = crop(frame, area)
        matches = []
        for body in bodies:
            scores = cv2.matchTemplate(scene, body, cv2.TM_CCOEFF_NORMED)
            for x, y in attempted:
                bx = x - area[0] - body.shape[1]//2
                by = y - area[1] - body.shape[0]//2
                scores[max(0, by-8):max(0, by+9), max(0, bx-8):max(0, bx+9)] = -1
            _, confidence, _, (x, y) = cv2.minMaxLoc(scores)
            if confidence >= .83:
                matches.append((confidence, (area[0]+x+body.shape[1]//2, area[1]+y+body.shape[0]//2)))
        if not matches:
            return
        _, point = max(matches)
        attempted.append(point)
        if not click(point, True):
            return
        frame = wait_for(open_panel)
        if frame is None:
            continue
        for _ in slots:
            items = occupied(frame)
            if not items:
                break
            x, y, w, h = items[0]
            if not click((x+w//2, y+h//2), True):
                break
            before = crop(frame, (x, y, w, h))
            frame = wait_for(lambda image: open_panel(image) and
                             np.mean(cv2.absdiff(crop(image, (x, y, w, h)), before) >= 20) >= .08)
            if frame is None:
                break
        frame = read()
        if frame is None or (open_panel(frame) and
                             (not click(close, False) or wait_for(lambda image: not open_panel(image)) is None)):
            return
