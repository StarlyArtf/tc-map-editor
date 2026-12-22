"""Obstacle-aware routing for generated level-unlock circuits, in native cells."""
import math
from .catalog import rotate
from .circuit import CircuitError
from .routing import compact,on_segment,route,segment_hits_rectangle


def component_body_bounds(component,catalog):
    """Match the canvas's schematic body when no sprite footprint is available."""
    x,y=component.x,component.y
    if component.kind not in (41,59):return x-1.3,y-.8,x+1.3,y+.8
    pins=catalog.pins(component);xs=[x]+[p.x for p in pins];ys=[y]+[p.y for p in pins]
    left,right=min(xs)+.35,max(xs)-.35;top,bottom=min(ys)+.35,max(ys)-.35
    width,height=max(4.2,right-left),max(4.2,bottom-top)
    return (left+right-width)/2,(top+bottom-height)/2,(left+right+width)/2,(top+bottom+height)/2


def _inside(point,box):
    return box is not None and box[0]<=point[0]<=box[2] and box[1]<=point[1]<=box[3]


def _cells(points):
    for a,b in zip(points,points[1:]):
        steps=math.gcd(abs(b[0]-a[0]),abs(b[1]-a[1]))
        if not steps:yield tuple(a);continue
        dx,dy=(b[0]-a[0])//steps,(b[1]-a[1])//steps
        for step in range(steps+1):yield a[0]+step*dx,a[1]+step*dy


class ComponentRouter:
    def __init__(self,document,connections,body_bounds=None):
        self.document=document;self.boxes={};self.pin_points={(p.x,p.y) for p in document.pins()}
        for component in document.data.components:
            left,top,right,bottom=(body_bounds(component) if body_bounds else
                                   component_body_bounds(component,document.catalog))
            # Keep sub-cell gaps; each routed edge is checked against the full
            # rectangle, including bodies lying between integer grid points.
            self.boxes[component.permanent_id]=(left-.3,top-.3,right+.3,bottom+.3) if right>left and bottom>top else None
        self.ports={}
        for first,second in connections:
            for key in (first,second):
                key=tuple(key)
                if key not in self.ports:self.ports[key]=self._port(key)

    def _port(self,key):
        pin=self.document.pin(*key);component=self.document.component(pin.component_id)
        start=(pin.x,pin.y);box=self.boxes[pin.component_id]
        dx,dy=rotate(1 if pin.direction=='out' else -1,0,component.rotation)
        end=start
        if _inside(start,box):
            if dx<0:end=(math.ceil(box[0])-1,pin.y)
            elif dx>0:end=(math.floor(box[2])+1,pin.y)
            elif dy<0:end=(pin.x,math.ceil(box[1])-1)
            else:end=(pin.x,math.floor(box[3])+1)
        if any(not -32768<=value<=32767 for value in end):
            raise CircuitError('引脚出口超出可布线范围，请将元件移离画布坐标边界。')
        cells=set(_cells([start,end])) or {start}
        if any(segment_hits_rectangle(start,end,other) for identity,other in self.boxes.items()
               if identity!=pin.component_id and other is not None):
            raise CircuitError('引脚出口被其他元件挡住，无法安全布线；请调整元件位置后重试。')
        if (cells-{start}) & self.pin_points:
            raise CircuitError('引脚出口与其他引脚重叠，请调整元件位置后重试。')
        return start,end,cells

    def _foreign_wires(self,start,end):
        # Existing branches of the same signal may be reused. Other signals
        # permit straight perpendicular crossings, but no overlapping or turns.
        remaining=set(range(len(self.document.data.wires)));connected={start,end};segments=[]
        while True:
            attached=set()
            for index in remaining:
                wire=self.document.data.wires[index]
                if not wire.points:continue
                endpoints=(wire.points[0],wire.points[-1])
                touches_known_endpoint=any(on_segment(point,a,b) for point in connected
                                           for a,b in zip(wire.points,wire.points[1:]))
                endpoint_touches_known_wire=any(on_segment(point,a,b) for point in endpoints for a,b in segments)
                if touches_known_endpoint or endpoint_touches_known_wire:attached.add(index)
            if not attached:break
            for index in attached:
                wire=self.document.data.wires[index]
                if wire.points:connected.update((wire.points[0],wire.points[-1]))
                segments.extend(zip(wire.points,wire.points[1:]))
            remaining-=attached
        crossings={};ends=set()
        for index in remaining:
            wire=self.document.data.wires[index]
            ends.update(wire.points)
            for a,b in zip(wire.points,wire.points[1:]):
                axis=1 if a[1]==b[1] else 2 if a[0]==b[0] else 4
                for point in _cells([a,b]):crossings[point]=crossings.get(point,0)|axis
        return crossings,ends

    def connect(self,first,second):
        first,second=tuple(first),tuple(second)
        start,escape_start,start_cells=self.ports[first]
        end,escape_end,end_cells=self.ports[second]
        reserved={point for key,(_,_,points) in self.ports.items() if key not in (first,second) for point in points}
        crossings,ends=self._foreign_wires(start,end)
        if (start_cells|end_cells) & (reserved|crossings.keys()):
            raise CircuitError('引脚出口被其他连线占用，无法安全布线；请调整元件或导线后重试。')
        blocked=(self.pin_points-{start,end})|reserved|ends
        rectangles=[box for box in self.boxes.values() if box is not None]
        if any(point in blocked or any(_inside(point,box) for box in rectangles) for point in (escape_start,escape_end)):
            raise CircuitError('元件之间没有可用的引脚出口，请调整元件位置后重试。')
        for margin in (48,128,384):
            try:
                middle=route(escape_start,escape_end,blocked,rectangles=rectangles,margin=margin,crossings=crossings)
                path=compact([start,*middle,end])
                return self.document.connect(first,second,points=path)
            except ValueError as error:
                last_error=error
        raise CircuitError('无法找到绕开元件的布线路径，请调整元件位置或手工布线。') from last_error
