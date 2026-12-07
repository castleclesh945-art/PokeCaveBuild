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
        if sum(abs(x-y) for x,y in zip(a,b)) != 1:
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

    def arrived(self, position, index):
        return tuple(position) == self.stands[index]

    def export(self):
        return {"edges":[[list(a),list(b)] for a,ns in self.edges.items() for b in ns],"stands":[list(p) for p in self.stands]}
