"""Associate recorded movement holds with a visually confirmed route."""
from bisect import bisect_right
from math import isfinite

DIRECTIONS={
    'left':(-1,0), 'right':(1,0), 'up':(0,-1), 'down':(0,1),
    'home':(-1,-1), 'page_up':(1,-1), 'end':(-1,1), 'page_down':(1,1),
    'a':(-1,0), 'd':(1,0), 'w':(0,-1), 's':(0,1),
}


def confirmed_holds(events, observations, tilemap):
    if not observations:
        return {}
    times=[time for time,_ in observations]
    holds={}
    pressed={}
    for instant,key,is_down in events:
        if is_down:
            if key not in pressed:
                # Overlapping directions are left to the visual navigator.
                if pressed:
                    pressed={name:None for name in pressed}
                    pressed[key]=None
                else:
                    pressed[key]=instant
            continue
        began=pressed.pop(key,None)
        if began is None or began<times[0]:
            continue
        duration=instant-began
        if not .04<=duration<=5:
            continue
        start_index=max(0,bisect_right(times,began)-1)
        end_index=max(0,bisect_right(times,instant+.20)-1)
        start=observations[start_index][1]
        end=observations[end_index][1]
        dx,dy=DIRECTIONS[key]
        distance=max(abs(a-b) for a,b in zip(start,end))
        if not 1<=distance<=8 or end!=(start[0]+distance*dx,start[1]+distance*dy):
            continue
        expected=[(start[0]+i*dx,start[1]+i*dy) for i in range(distance+1)]
        visited=[point for _,point in observations[start_index:end_index+1]]
        if visited!=expected:
            continue
        if all(b in tilemap.edges.get(a,()) for a,b in zip(expected,expected[1:])):
            holds[(start,end)]=duration
    return holds


def load_holds(raw, tilemap):
    holds={}
    for entry in raw[:10000]:
        if not isinstance(entry,list) or len(entry)!=3:
            continue
        left,right,duration=entry
        if not isinstance(left,list) or not isinstance(right,list) or len(left)!=2 or len(right)!=2:
            continue
        if any(type(value) is not int for value in left+right):
            continue
        start,end=tuple(left),tuple(right)
        if start not in tilemap.edges or end not in tilemap.edges:
            continue
        if type(duration) not in (int,float) or not isfinite(duration) or not .04<=duration<=5:
            continue
        holds[(start,end)]=duration
    return holds
