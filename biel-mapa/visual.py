"""Register minimap images in pixel coordinates."""
from collections import Counter
import time

import cv2
import numpy as np


def landmarks(frame, marker):
    height, width = frame.shape[:2]
    side = min(31, (min(height, width) // 4) | 1)
    if side < 11:
        return []
    patches = []
    for y in range(4, height - side, side):
        for x in range(4, width - side, side):
            if x - 6 <= marker[0] <= x + side + 6 and y - 6 <= marker[1] <= y + side + 6:
                continue
            patch = frame[y:y + side, x:x + side]
            if patch.std() >= 12:
                patches.append((x, y, patch.copy()))
    return patches


def locate(frame, patches, point, marker):
    votes = Counter()
    for x, y, patch in patches:
        if any(a < b for a, b in zip(frame.shape[:2], patch.shape[:2])):
            continue
        scores = cv2.matchTemplate(frame, patch, cv2.TM_CCOEFF_NORMED)
        _, best, _, (px, py) = cv2.minMaxLoc(scores)
        if best < .90:
            continue
        height, width = patch.shape[:2]
        if px - 3 <= marker[0] <= px + width + 3 and py - 3 <= marker[1] <= py + height + 3:
            continue
        scores[max(0, py-3):py+4, max(0, px-3):px+4] = -1
        if best - scores.max() >= .07:
            votes[px-x, py-y] += 1
    if not votes:
        return None
    ranked = sorted(
        ((sum(votes[x+dx, y+dy] for dx in (-1, 0, 1) for dy in (-1, 0, 1)), count, x, y)
         for (x, y), count in votes.items()), reverse=True)
    support, _, x, y = ranked[0]
    rival = max((score for score, _, a, b in ranked if max(abs(a-x), abs(b-y)) > 2), default=0)
    if support < 2 or support <= rival:
        return None
    return point[0]+x, point[1]+y


def locate_marker(frame, template):
    # The white cross stays bright as the terrain behind it changes.
    bright = int(template.max())
    if bright >= 235:
        threshold = bright - 18
        pattern = cv2.compare(template, threshold, cv2.CMP_GE)
        ink = cv2.countNonZero(pattern)
        center = tuple(dimension // 2 for dimension in template.shape)
        if 5 <= ink <= 40 and pattern[center]:
            mask = cv2.compare(frame, threshold, cv2.CMP_GE)
            position = match_marker_pattern(mask, pattern, .92)
            if position is not None:
                return position
    return match_marker_pattern(frame, template, .82)


def match_marker_pattern(frame, template, minimum_score):
    scores = cv2.matchTemplate(frame, template, cv2.TM_CCOEFF_NORMED)
    _, best, _, (x, y) = cv2.minMaxLoc(scores)
    if best < minimum_score:
        return None
    scores[max(0, y-3):y+4, max(0, x-3):x+4] = -1
    if best - scores.max() < .09:
        return None
    return x + template.shape[1]//2, y + template.shape[0]//2


def follow_destination(capture, click, cancel, patches, point, marker, timeout=45, marker_image=None):
    deadline = time.monotonic() + timeout
    click_distance = None
    arrivals = 0
    previous_frame = None
    current = None
    previous_position = None
    previous_offset = None
    player = marker
    offscreen = False
    distance = None
    while not cancel.is_set() and time.monotonic() < deadline:
        frame = capture()
        if not np.array_equal(frame, previous_frame):
            player = locate_marker(frame, marker_image) if marker_image is not None else marker
            current = locate(frame, patches, point, player or marker)
            previous_frame = frame
        offset = tuple(x-y for x, y in zip(current, player)) if current is not None and player is not None else None
        distance = max(map(abs, offset)) if offset is not None else None
        near_after_movement = (
            click_distance is not None and distance is not None and distance <= 2
            and distance < click_distance
        )
        # Rasterization can shift the cross by one pixel between captures.
        # After a click, count consecutive readings within that same area.
        within_pixel = click_distance is not None and distance is not None and distance <= 1
        if within_pixel:
            arrivals = arrivals + 1 if previous_offset is not None and max(map(abs, previous_offset)) <= 1 else 1
        elif distance == 0 or near_after_movement:
            arrivals = arrivals + 1 if offset == previous_offset else 1
        else:
            arrivals = 0
        if arrivals == 3:
            return
        if not arrivals:
            if click_distance is None and distance is not None:
                x, y = current
                height, width = frame.shape[:2]
                offscreen = not (3 <= x < width - 3 and 3 <= y < height - 3)
                if not offscreen and current == previous_position and not cancel.is_set():
                    click(current)
                    click_distance = distance
        previous_position = current
        previous_offset = offset
        # Confirm arrivals and lock the next click quickly. Use a slower
        # cadence during transit or while the terrain is unrecognized.
        confirming = arrivals or (click_distance is None and distance is not None and not offscreen)
        cancel.wait(.065 if confirming else .14)
    if cancel.is_set():
        return
    if click_distance is not None:
        if distance is not None:
            raise RuntimeError(f"Clique enviado. Chegada não confirmada: diferença de {distance} px no minimapa.")
        raise RuntimeError("Clique enviado. A cruz do personagem ou o destino não foi reconhecido após o clique.")
    if offscreen:
        raise RuntimeError("O destino está fora da área visível do minimapa.")
    raise RuntimeError("Não consegui localizar o destino. Confira o minimapa e o zoom.")
