"""Collect visible loot during the Hunt using calibrated screen regions."""
import cv2
import numpy as np


def crop(frame, rect):
    x, y, w, h = rect
    return frame[y:y+h, x:x+w]


def slots_in_row(rect, count):
    x, y, w, h = rect
    edges = [x + w * i // count for i in range(count + 1)]
    return [(left, y, right-left, h) for left, right in zip(edges, edges[1:])]


def find_body(frame, area, bodies, excluded=None):
    scene = crop(frame, area)
    matches = []
    for body in bodies:
        scores = cv2.matchTemplate(scene, body, cv2.TM_CCOEFF_NORMED)
        if excluded is not None:
            x = excluded[0] - area[0] - body.shape[1]//2
            y = excluded[1] - area[1] - body.shape[0]//2
            scores[max(0, y-8):max(0, y+9), max(0, x-8):max(0, x+9)] = -1
        _, confidence, _, (x, y) = cv2.minMaxLoc(scores)
        if confidence >= .83:
            matches.append((confidence, (area[0]+x+body.shape[1]//2, area[1]+y+body.shape[0]//2)))
    return max(matches)[1] if matches else None


def loot_panel_open(frame, header, sample):
    return frame is not None and cv2.matchTemplate(
        crop(frame, header), sample, cv2.TM_CCOEFF_NORMED
    )[0, 0] >= .85


def collect_loot(read, click, cancel, config, body):
    _, _, header, header_sample, slots, empty_slot, close = config
    first = slots[0]
    x, y, w, h = first
    point = x+w//2, y+h//2

    def panel_open(frame):
        return loot_panel_open(frame, header, header_sample)

    if cancel.is_set() or not click(body, True):
        return "clique cancelado"
    for _ in range(12):
        if cancel.wait(.1):
            return "coleta cancelada"
        frame = read()
        if panel_open(frame):
            break
    else:
        return "o painel do corpo não abriu"

    empty_reads = 0
    result = "tempo limite de coleta"
    for _ in range(60):
        if not panel_open(frame):
            result = "painel indisponível"
            if frame is not None:
                return result
        else:
            slot = cv2.resize(crop(frame, first), empty_slot.shape[::-1])
            if np.mean(cv2.absdiff(slot, empty_slot) >= 28) < .12:
                empty_reads += 1
                if empty_reads >= 2:
                    result = "loot recolhido"
                    break
            else:
                empty_reads = 0
                if not click(point, True):
                    return "coleta cancelada"
        if cancel.wait(.16):
            return "coleta cancelada"
        frame = read()
    if panel_open(frame):
        click(close, False)
        cancel.wait(.16)
    return result
