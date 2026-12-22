"""Independent orthogonal routing. Never uses the game's fixed JPS cache."""
import heapq


def on_segment(point,a,b):
    return ((point[0]-a[0])*(b[1]-a[1])==(point[1]-a[1])*(b[0]-a[0])
            and min(a[0],b[0])<=point[0]<=max(a[0],b[0])
            and min(a[1],b[1])<=point[1]<=max(a[1],b[1]))


def compact(points):
    result=[]
    for point in points:
        point=tuple(point)
        if result and point==result[-1]:continue
        while len(result)>=2:
            a,b=result[-2:]
            if (b[0]-a[0])*(point[1]-b[1])!=(b[1]-a[1])*(point[0]-b[0]):break
            if (b[0]-a[0])*(point[0]-b[0])+(b[1]-a[1])*(point[1]-b[1])<0:break
            result.pop()
        result.append(point)
    return result


def octilinear_route(start,end):
    start,end=tuple(start),tuple(end)
    dx,dy=end[0]-start[0],end[1]-start[1]
    if not dx or not dy or abs(dx)==abs(dy):return [start,end]
    def sign(value):return 1 if value>0 else -1
    if abs(dx)>abs(dy):
        bend=(start[0]+sign(dx)*(abs(dx)-abs(dy)),start[1])
    else:
        bend=(start[0],start[1]+sign(dy)*(abs(dy)-abs(dx)))
    return [start,bend,end]


def nearest_wire_point(points,point,include_endpoints=False):
    best=None
    for index,(a,b) in enumerate(zip(points,points[1:])):
        vx,vy=b[0]-a[0],b[1]-a[1];length2=vx*vx+vy*vy
        if not length2:continue
        t=((point[0]-a[0])*vx+(point[1]-a[1])*vy)/length2
        t=max(0,min(1,t))
        step=round(t*max(abs(vx),abs(vy)))
        candidate=(a[0]+((vx>0)-(vx<0))*step,a[1]+((vy>0)-(vy<0))*step)
        if not include_endpoints and (candidate==a or candidate==b):continue
        distance=(point[0]-candidate[0])**2+(point[1]-candidate[1])**2
        if best is None or distance<best[0]:best=(distance,index+1,candidate)
    return (best[1],best[2]) if best else None


def segment_hits_rectangle(a,b,box):
    """Closed intersection for the axis-aligned steps used by the auto router."""
    left,top,right,bottom=box
    return (left<=a[0]<=right and max(min(a[1],b[1]),top)<=min(max(a[1],b[1]),bottom) if a[0]==b[0] else
            top<=a[1]<=bottom and max(min(a[0],b[0]),left)<=min(max(a[0],b[0]),right))


def route(start,end,blocked=(),max_visited=150000,*,rectangles=(),margin=48,crossings=None):
    start,end=tuple(start),tuple(end)
    if start==end:return [start]
    blocked=set(blocked)-{start,end}
    lowx=max(-32768,min(start[0],end[0])-margin);highx=min(32767,max(start[0],end[0])+margin)
    lowy=max(-32768,min(start[1],end[1])-margin);highy=min(32767,max(start[1],end[1])+margin)
    heuristic=lambda p:abs(p[0]-end[0])+abs(p[1]-end[1])
    crossings=crossings or {};initial=(start,0)
    queue=[(heuristic(start),0,start,0)];cost={initial:0};previous={}
    while queue and len(cost)<max_visited:
        _,distance,point,incoming=heapq.heappop(queue);state=(point,incoming)
        if distance!=cost[state]:continue
        if point==end:
            points=[point]
            while state in previous:state=previous[state];points.append(state[0])
            return compact(reversed(points))
        for dx,dy in ((1,0),(0,1),(-1,0),(0,-1)):
            following=point[0]+dx,point[1]+dy
            if following in blocked or not (lowx<=following[0]<=highx and lowy<=following[1]<=highy):continue
            if any(segment_hits_rectangle(point,following,box) for box in rectangles):continue
            axis=1 if dx else 2
            if crossings.get(point,0) and (incoming!=axis or crossings[point]&axis):continue
            if crossings.get(following,0)&axis:continue
            next_state=(following,axis if crossings else 0)
            candidate=distance+1
            if candidate>=cost.get(next_state,1<<60):continue
            cost[next_state]=candidate;previous[next_state]=state;heapq.heappush(queue,(candidate+heuristic(following),candidate,following,next_state[1]))
    raise ValueError('无法在当前范围内找到布线路径，请调整元件位置或手工布线。')
