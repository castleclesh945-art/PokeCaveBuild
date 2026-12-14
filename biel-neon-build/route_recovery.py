"""Checkpoint selection based on *confirmed* SQM connections and route progress.

A checkpoint identifies an occurrence in the original action sequence, not merely
an (x, y) location. Unverified/pending links are deliberately excluded.
"""
from collections import deque
import time


def nearest_checkpoint(tilemap, origin, actions, progress=0, *, now=None):
    """Return (action_index, confirmed_path) or None.

    Prefer the smallest actual walkable distance. On ties prefer checkpoints at
    or before the interrupted action; repeated coordinates use the nearest
    chronological occurrence, not the first occurrence of that coordinate.
    """
    origin = tuple(origin)
    if now is None:
        now = time.monotonic()
    checkpoints = {}
    for index, action in enumerate(actions):
        if action.get("type") != "stand":
            continue
        position = action.get("position")
        if not isinstance(position, (tuple, list)) or len(position) != 2:
            continue
        checkpoints.setdefault(tuple(position), []).append(index)
    if not checkpoints:
        return None
    queue = deque([origin])
    parent = {origin: None}
    distance = {origin: 0}
    candidates = []
    best_distance = None
    while queue:
        point = queue.popleft()
        d = distance[point]
        if best_distance is not None and d > best_distance:
            break
        if point in checkpoints:
            for index in checkpoints[point]:
                # At equal distance do not jump forward through unexplored actions.
                penalty = 0 if index <= progress else 1
                candidates.append((d, penalty, abs(index-progress), -index, index, point))
            best_distance = d
            continue
        for neighbor in sorted(tilemap.edges.get(point, ())):
            if neighbor in parent or tilemap.blocked.get((point, neighbor), 0) > now:
                continue
            parent[neighbor] = point
            distance[neighbor] = d + 1
            queue.append(neighbor)
    if not candidates:
        return None
    *_, index, destination = min(candidates)
    path = []
    while destination is not None:
        path.append(destination)
        destination = parent[destination]
    return index, path[::-1]


def confirmed_transition(previous, current):
    """Reject missing/ambiguous motion and non-adjacent image jumps."""
    if previous is None or current is None:
        return False
    a, b = tuple(previous), tuple(current)
    return len(a) == len(b) == 2 and max(abs(x-y) for x, y in zip(a, b)) == 1


def confirmed_path(tilemap, origin, destination, *, now=None):
    """Return a path using observed edges only; never invent unknown shortcuts."""
    origin, destination = tuple(origin), tuple(destination)
    if now is None:
        now = time.monotonic()
    queue = deque([origin])
    parent = {origin: None}
    while queue:
        point = queue.popleft()
        if point == destination:
            path = []
            while point is not None:
                path.append(point)
                point = parent[point]
            return path[::-1]
        for neighbor in sorted(tilemap.edges.get(point, ())):
            if neighbor not in parent and tilemap.blocked.get((point, neighbor), 0) <= now:
                parent[neighbor] = point
                queue.append(neighbor)
    return None
