"""Register minimap images in pixel coordinates."""
from collections import Counter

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


def visible_click(point, marker, shape):
    height, width = shape[:2]
    if 3 <= point[0] < width-3 and 3 <= point[1] < height-3:
        return point
    dx, dy = (p-m for p, m in zip(point, marker))
    limits = [1.0]
    for delta, start, end in ((dx, marker[0], width), (dy, marker[1], height)):
        if delta:
            limits.append(((end-4 if delta > 0 else 3)-start)/delta)
    fraction = max(0, min(limits))
    return round(marker[0]+dx*fraction), round(marker[1]+dy*fraction)
