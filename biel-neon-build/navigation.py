from collections import deque
import time

class TileMap:
    def __init__(self):
        self.edges = {}
        self.blocked = {}
        self.pending = {}
        self.stands = []

    def observe(self, previous, current):
        a, b = tuple(previous), tuple(current)
        if len(a) != 2 or len(b) != 2:
            return False
        if max(abs(x-y) for x,y in zip(a,b)) != 1:
            return False
        self.pending.get(a,set()).discard(b)
        self.pending.get(b,set()).discard(a)
        self.edges.setdefault(a,set()).add(b)
        self.edges.setdefault(b,set()).add(a)
        self.blocked.pop((a,b),None)
        return True

    def suggest(self, origin, destination):
        a, b = tuple(origin), tuple(destination)
        if len(a) != 2 or len(b) != 2 or any(type(v) is not int for v in a+b):
            return False
        if sum(abs(x-y) for x,y in zip(a,b)) != 1:
            return False
        self.edges.setdefault(a,set())
        self.edges.setdefault(b,set())
        if b not in self.edges[a]:
            self.pending.setdefault(a,set()).add(b)
            self.pending.setdefault(b,set()).add(a)
        return True

    def add_stand(self, position):
        p = tuple(position)
        if p not in self.edges:
            raise ValueError("SQM ainda nao confirmado")
        self.stands.append(p)
        return p

    def block(self, origin, destination, seconds=15):
        self.blocked[(tuple(origin),tuple(destination))]=time.monotonic()+seconds

    def path(self, origin, destination):
        a, b = tuple(origin), tuple(destination)
        now=time.monotonic()
        return self._search_path(a, b, now, allow_pending=False) or self._search_path(
            a, b, now, allow_pending=True
        )

    def _search_path(self, a, b, now, allow_pending):
        queue = deque([a])
        parent = {a:None}
        while queue:
            p = queue.popleft()
            if p == b:
                result = []
                while p is not None:
                    result.append(p)
                    p = parent[p]
                return result[::-1]
            neighbors = self.edges.get(p, set())
            if allow_pending:
                neighbors = neighbors | self.pending.get(p, set())
            for n in sorted(neighbors):
                if n not in parent and self.blocked.get((p,n),0)<=now:
                    parent[n] = p
                    queue.append(n)
        return None

    def route_entry(self, origin, positions):
        """Find the closest route point reachable over confirmed map connections."""
        indices = {}
        for index, position in enumerate(positions):
            indices.setdefault(tuple(position), index)
        origin = tuple(origin)
        now = time.monotonic()
        confirmed = self._route_entry(origin, indices, now, allow_pending=False)
        if confirmed is not None:
            return confirmed
        return self._route_entry(origin, indices, now, allow_pending=True)

    def _route_entry(self, origin, indices, now, allow_pending):
        queue = deque([(origin, 0)])
        visited = {origin}
        best = None
        while queue:
            position, distance = queue.popleft()
            if best is not None and distance > best[0]:
                break
            if position in indices:
                candidate = distance, indices[position]
                best = candidate if best is None else min(best, candidate)
                continue
            neighbors = self.edges.get(position, set())
            if allow_pending:
                neighbors = neighbors | self.pending.get(position, set())
            for neighbor in neighbors:
                if neighbor not in visited and self.blocked.get((position, neighbor), 0) <= now:
                    visited.add(neighbor)
                    queue.append((neighbor, distance + 1))
        return best[1] if best is not None else None

    def exploration_step(self, origin, destination, attempted, radius=4):
        a,b=tuple(origin),tuple(destination)
        now=time.monotonic()
        candidates=[]
        queue=deque([(a,[])])
        seen={a}
        while queue:
            p,steps=queue.popleft()
            if len(steps)>radius:continue
            for dx,dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)):
                n=(p[0]+dx,p[1]+dy)
                if self.blocked.get((p,n),0)>now:continue
                if n not in self.edges.get(p,()):
                    if (p,n) not in attempted:
                        score=len(steps)+1+max(abs(x-y) for x,y in zip(n,b))
                        candidates.append((score,len(steps),p,n,steps))
                elif n not in seen:
                    seen.add(n)
                    queue.append((n,steps+[n]))
        if not candidates:return None
        _,_,p,n,steps=min(candidates)
        return (steps[0],False) if steps else (n,True)

    def arrived(self, position, index):
        return tuple(position) == self.stands[index]

    def export(self):
        return {"nodes":[list(p) for p in self.edges],"edges":[[list(a),list(b)] for a,ns in self.edges.items() for b in ns],"stands":[list(p) for p in self.stands],"pending":[[list(a),list(b)] for a,ns in self.pending.items() for b in ns if a<b]}
