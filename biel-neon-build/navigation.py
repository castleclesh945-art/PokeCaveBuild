from collections import deque
import time

class TileMap:
    def __init__(self):
        self.edges = {}
        self.blocked = {}
        self.stands = []

    def observe(self, previous, current):
        a, b = tuple(previous), tuple(current)
        if len(a) != 2 or len(b) != 2:
            return False
        if max(abs(x-y) for x,y in zip(a,b)) != 1:
            return False
        self.edges.setdefault(a,set()).add(b)
        self.edges.setdefault(b,set()).add(a)
        self.blocked.pop((a,b),None)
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
            for n in sorted(self.edges.get(p,())):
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

    def arrived(self, position, index):
        return tuple(position) == self.stands[index]

    def export(self):
        return {"nodes":[list(p) for p in self.edges],"edges":[[list(a),list(b)] for a,ns in self.edges.items() for b in ns],"stands":[list(p) for p in self.stands]}
