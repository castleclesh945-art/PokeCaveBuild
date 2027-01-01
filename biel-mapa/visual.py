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


class ArrivalDistanceError(RuntimeError):
    """The click was sent and the destination is still measurable."""


class DestinationNotVisible(RuntimeError):
    """The current leg could not proceed, with a usable minimap for recovery."""
    def __init__(self, message, frame):
        super().__init__(message)
        self.frame = frame


def visible_in_frame(frame, patches, point, marker, marker_image):
    player = locate_marker(frame, marker_image) if marker_image is not None else marker
    if player is None:
        return True
    current = locate(frame, patches, point, player)
    height, width = frame.shape[:2]
    return current is not None and 3 <= current[0] < width-3 and 3 <= current[1] < height-3


def follow_destination(capture, click, cancel, patches, point, marker, timeout=45, marker_image=None, on_capture_wait=None, lure=None, scan_for_visible=False, *, retry_click=True, loot=None, resume_when_still=False, aim_click_at=None, arrival_radius=2, after_transition=False, settle_for_action=False):
    started = time.monotonic()
    deadline = started + timeout
    absolute_deadline = started + 2 * timeout
    best_distance = None
    clicks = 0
    stationary_offset = None
    retry_at = 0
    arrivals = 0
    arrival_since = None
    stable_destination = 0
    previous_frame = None
    current = None
    previous_position = None
    player = marker
    offscreen = False
    distance = None
    blank_since = None
    readable = False
    last_offset = None
    stationary_since = None
    invisible_since = None
    last_map_click = float("-inf")
    while not cancel.is_set():
        now = time.monotonic()
        if (lure is not None or loot is not None) and (not after_transition or clicks):
            interrupted = lure is not None and lure.wait_clear(
                clicks > 0, while_paused=(lambda: loot(False)) if loot is not None else None
            )
            if loot is not None and not cancel.is_set():
                interrupted = loot(clicks > 0 and not interrupted) or interrupted
            if cancel.is_set():
                return
            if interrupted:
                clicks = arrivals = 0
                arrival_since = None
                stationary_since = last_offset = invisible_since = None
                best_distance = stationary_offset = previous_frame = previous_position = None
            pause = time.monotonic() - now
            deadline += pause
            absolute_deadline += pause
            now += pause
        if now >= deadline:
            break
        frame = capture()
        if frame is None:
            invisible_since = None
            now = time.monotonic()
            if blank_since is None:
                blank_since = now
                if on_capture_wait is not None:
                    on_capture_wait()
            if now - blank_since >= 15:
                raise RuntimeError("O minimapa ficou indisponível por 15 s. Deixe o OTP visível e tente novamente.")
            previous_frame = previous_position = stationary_offset = None
            arrivals = 0
            arrival_since = None
            stable_destination = 0
            stationary_since = last_offset = None
            before_wait = time.monotonic()
            cancel.wait(.2)
            pause = time.monotonic() - before_wait
            deadline += pause
            absolute_deadline += pause
            continue
        blank_since = None
        if not np.array_equal(frame, previous_frame):
            player = locate_marker(frame, marker_image) if marker_image is not None else marker
            current = locate(frame, patches, point, player or marker)
            previous_frame = frame
            readable = scan_for_visible and player is not None and frame.std() >= 5
        height, width = frame.shape[:2]
        destination_visible = current is not None and (3 <= current[0] < width-3 and 3 <= current[1] < height-3)
        if after_transition and not clicks:
            if destination_visible and player is not None:
                stable_destination = stable_destination + 1 if current == previous_position else 1
            else:
                stable_destination = 0
        if scan_for_visible and clicks == 0 and readable and not destination_visible:
            if invisible_since is None:
                invisible_since = now
            elif now - invisible_since >= .5:
                raise DestinationNotVisible("Destino fora do minimapa visível.", frame)
        else:
            invisible_since = None
        offset = tuple(x-y for x, y in zip(current, player)) if current is not None and player is not None else None
        distance = max(map(abs, offset)) if offset is not None else None
        within_arrival_radius = distance is not None and distance <= arrival_radius
        arrivals = arrivals + 1 if clicks and within_arrival_radius else 0
        if settle_for_action:
            if not arrivals:
                arrival_since = None
            elif arrival_since is None or offset != last_offset:
                arrival_since = now
        if arrivals >= 3 and (not settle_for_action or
                              (arrival_since is not None and now - arrival_since >= .25)):
            return
        recent_aim = aim_click_at() if aim_click_at is not None else float("-inf")
        aim_after_map = last_map_click < recent_aim <= now
        track_stall = destination_visible if resume_when_still or aim_after_map else scan_for_visible and readable
        if clicks and track_stall and offset is not None and not within_arrival_radius:
            if stationary_since is None or offset != last_offset:
                stationary_since = now
            if (scan_for_visible and readable and not resume_when_still and not aim_after_map
                    and now - stationary_since >= .9
                    and (clicks >= 2 or stationary_offset is None)):
                raise DestinationNotVisible("Personagem parado longe do destino.", frame)
        else:
            stationary_since = None
        last_offset = offset
        if clicks and offset != stationary_offset:
            stationary_offset = None
        if clicks and distance is not None and distance + 2 <= best_distance:
            best_distance = distance
            deadline = max(deadline, min(now + 10, absolute_deadline))
        if resume_when_still:
            retry = stationary_since is not None and now - stationary_since >= 5
        else:
            retry = (retry_click and clicks == 1 and stationary_offset is not None
                     and not within_arrival_radius and now >= retry_at)
        retry_after_aim = (aim_after_map and stationary_since is not None
                           and now - max(recent_aim, stationary_since) >= .35)
        if (clicks == 0 or retry or retry_after_aim) and distance is not None:
            x, y = current
            height, width = frame.shape[:2]
            offscreen = not (3 <= x < width - 3 and 3 <= y < height - 3)
            ready_to_click = not after_transition or clicks or stable_destination >= 3
            if ready_to_click and not offscreen and current == previous_position and not cancel.is_set():
                click(current)
                last_map_click = now
                if clicks == 0:
                    best_distance = distance
                    stationary_offset = offset
                    retry_at = now + .8
                clicks += 1
                stationary_since = now
        previous_position = current
        # Confirm arrivals and lock the next click quickly. Use a slower
        # cadence during transit or while the terrain is unrecognized.
        confirming = arrivals or (clicks == 0 and distance is not None and not offscreen)
        cancel.wait(.045 if confirming else .10)
    if cancel.is_set():
        return
    if clicks:
        if distance is not None:
            raise ArrivalDistanceError(f"Clique enviado. Chegada não confirmada: diferença de {distance} px no minimapa.")
        raise RuntimeError("Clique enviado. A cruz do personagem ou o destino não foi reconhecido após o clique.")
    if after_transition:
        raise DestinationNotVisible("Destino seguinte ainda não reconhecido após a ação.", previous_frame)
    if offscreen:
        raise RuntimeError("O destino está fora da área visível do minimapa.")
    raise RuntimeError("Não consegui localizar o destino. Confira o minimapa e o zoom.")
