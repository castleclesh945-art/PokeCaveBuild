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
        a,b = tuple(origin),tuple(destination)
        now=time.monotonic()
        return self._path(a, b, now, include_pending=False) or self._path(a, b, now, include_pending=True)

    def _path(self, a, b, now, include_pending):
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
            if include_pending:
                neighbors = neighbors | self.pending.get(p, set())
            for n in sorted(neighbors):
                if n not in parent and self.blocked.get((p,n),0)<=now:
                    parent[n] = p
                    queue.append(n)
        return None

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

    @staticmethod
    def nearest_stand_index(actions, position):
        stands = (index for index, action in enumerate(actions) if action["type"] == "stand")
        return min(stands, key=lambda index: sum(
            abs(a - b) for a, b in zip(position, actions[index]["position"])
        ), default=None)

    def arrived(self, position, index):
        return tuple(position) == self.stands[index]

    def export(self):
        return {"nodes":[list(p) for p in self.edges],"edges":[[list(a),list(b)] for a,ns in self.edges.items() for b in ns],"stands":[list(p) for p in self.stands],"pending":[[list(a),list(b)] for a,ns in self.pending.items() for b in ns if a<b]}
