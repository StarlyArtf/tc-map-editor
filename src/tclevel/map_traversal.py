"""Read-only counterclockwise traversal of a native campaign map."""
from collections import defaultdict
import math
from .catalog import ComponentCatalog
from .routing import on_segment


def counterclockwise_order(positions,edges,first):
    """Depth-first walk of a screen-coordinate embedding, each node once.

    Rotate counterclockwise from the incoming back edge. At the first node,
    start from the outward ray from the map centre through that node.
    """
    if not positions:return []
    if not isinstance(first,str) or first not in positions:first=min(positions,key=lambda name:(-positions[name][1],positions[name][0],name))
    centre=(sum(p[0] for p in positions.values())/len(positions),sum(p[1] for p in positions.values())/len(positions))
    def around(origin,reference,label):
        x,y=positions[label];dx,dy=x-origin[0],y-origin[1]
        return ((math.atan2(-dy,dx)-reference)%math.tau,dx*dx+dy*dy,label.casefold(),label)
    result=[];visited=set()
    # The remaining components also follow spatial order, not storage order.
    origin=positions[first];ray=math.atan2(-(origin[1]-centre[1]),origin[0]-centre[0])
    remaining=sorted(positions,key=lambda label:around(origin,ray,label))
    for start in [first,*remaining]:
        stack=[(start,None)]
        while stack:
            label,previous=stack.pop()
            if label in visited:continue
            visited.add(label);result.append(label);point=positions[label]
            back=positions[previous] if previous is not None else (2*point[0]-centre[0],2*point[1]-centre[1])
            dx,dy=back[0]-point[0],back[1]-point[1]
            reference=math.atan2(-dy,dx) if dx or dy else -math.pi/2
            following=sorted((n for n in edges.get(label,()) if n in positions and n not in visited),
                             key=lambda n:around(point,reference,n))
            stack.extend((n,label) for n in reversed(following))
    return result


def map_graph(board,level_ids):
    """Resolve unlock wires through intermediate logic, stopping at level nodes."""
    catalog=ComponentCatalog();parents={}
    def root(point):
        parents.setdefault(point,point)
        while parents[point]!=point:
            parents[point]=parents[parents[point]];point=parents[point]
        return point
    def join(a,b):parents[root(a)]=root(b)
    wires=[w for w in board.wires if w.points]
    for wire in wires:
        for point in wire.points:join(wire.points[0],point)
    pins=[(c,p) for c in board.components for p in catalog.pins(c)]
    junctions={p for w in wires for p in (w.points[0],w.points[-1])}|{(p.x,p.y) for _,p in pins}
    for point in junctions:
        for wire in wires:
            if any(on_segment(point,a,b) for a,b in zip(wire.points,wire.points[1:])):join(point,wire.points[0])
    outputs=defaultdict(set);inputs=defaultdict(set);components={c.permanent_id:c for c in board.components}
    for component,pin in pins:
        net=root((pin.x,pin.y))
        (outputs if pin.direction=='out' else inputs)[net].add(component.permanent_id)
    successors=defaultdict(set)
    for net,drivers in outputs.items():
        for driver in drivers:successors[driver].update(inputs[net])
    nodes={c.permanent_id:c.user_label for c in board.components if c.kind in {41,59}}
    positions={}
    for c in sorted(board.components,key=lambda c:c.permanent_id):
        if c.permanent_id in nodes and c.user_label in level_ids and c.user_label!='main':positions.setdefault(c.user_label,(c.x,c.y))
    def targets(identity):
        pending=list(successors[identity]);seen={identity};found=set()
        while pending:
            current=pending.pop()
            if current in seen:continue
            seen.add(current)
            if current in nodes:
                if nodes[current] in positions:found.add(nodes[current])
            else:pending.extend(successors[current]-seen)
        return found
    edges={label:set() for label in positions};seeds=set()
    for identity,label in nodes.items():
        if label in positions:edges[label].update(targets(identity)-{label})
    for identity,c in components.items():
        definition=catalog.get(c.kind)
        if definition and definition.symbol=='com_on':seeds.update(targets(identity))
    return positions,edges,seeds


def map_level_order(board,level_ids,first=None):
    level_ids=set(level_ids);positions,edges,seeds=map_graph(board,level_ids)
    if not isinstance(first,str) or first not in positions:
        if 'introduction' in positions:first='introduction'
        else:
            incoming={n for values in edges.values() for n in values}
            roots=set(positions)-incoming
            candidates=(seeds&roots) or roots or set(positions)
            first=min(candidates,key=lambda name:(-positions[name][1],positions[name][0],name)) if candidates else None
    ordered=counterclockwise_order(positions,edges,first)
    off_map=sorted(level_ids-set(ordered)-{'main'},key=lambda name:(name.casefold(),name))
    return (['main'] if 'main' in level_ids else [])+ordered+off_map
