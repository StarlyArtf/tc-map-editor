"""Native circuit edits and history, independent from Qt and preview cards."""
import copy
import uuid
from collections import deque
from .catalog import ComponentCatalog
from .codec import CircuitData,Component,Wire,encode_circuit,CodecError
from .routing import route,on_segment,compact,nearest_wire_point
from .level_ports import SINGLE_PORT_KINDS,FOUNDRY_PORT_KINDS,FOUNDRY_KIND_MAP


class CircuitError(ValueError):pass


class CircuitDocument:
    def __init__(self,data=None,catalog=None):
        self.data=data if data is not None else CircuitData();self.catalog=catalog or ComponentCatalog()
        self.history=[];self.future=[];self.saved=copy.deepcopy(self.data.signature());self._group_before=None
        self.port_conversion_enabled=False
    @property
    def dirty(self):return self.data.signature()!=self.saved
    def mark_saved(self):self.saved=copy.deepcopy(self.data.signature())
    def replace_contents(self,data):
        """Replace a whole board as one undoable edit, retaining this document."""
        if self.data.signature()==data.signature():return
        replacement=copy.deepcopy(data)
        self.end_edit_group()
        def edit():self.data=replacement
        self._perform(edit)
    def component(self,identity):
        for component in self.data.components:
            if component.permanent_id==identity:return component
        raise CircuitError(f'元件不存在：{identity}')
    def pin(self,identity,direction,index):
        for pin in self.catalog.pins(self.component(identity)):
            if pin.direction==direction and pin.index==index:return pin
        raise CircuitError('该元件的引脚几何尚不可用。')
    def pins(self):return [pin for c in self.data.components for pin in self.catalog.pins(c)]
    def _perform(self,callback):
        before=copy.deepcopy(self.data)
        try:
            result=callback();encode_circuit(self.data)
        except (ValueError,IndexError) as error:
            self.data=before;raise CircuitError(str(error)) from error
        if self._group_before is None:self.history.append(before);self.future.clear()
        return result
    def begin_edit_group(self):
        if self._group_before is not None:raise CircuitError('已有编辑操作尚未结束。')
        self._group_before=copy.deepcopy(self.data)
    def end_edit_group(self):
        before=self._group_before;self._group_before=None
        if before is not None and before.signature()!=self.data.signature():self.history.append(before);self.future.clear()
    def undo(self):
        self.end_edit_group()
        if self.history:self.future.append(copy.deepcopy(self.data));self.data=self.history.pop()
    def redo(self):
        self.end_edit_group()
        if self.future:self.history.append(copy.deepcopy(self.data));self.data=self.future.pop()
    def new_id(self):
        used={c.permanent_id for c in self.data.components}
        while True:
            identity=uuid.uuid4().int&0x7fffffffffffffff
            if identity and identity not in used:return identity
    def add(self,kind,x,y,allow_unknown=False,**attributes):
        original_kind=kind
        if self.port_conversion_enabled:
            kind=FOUNDRY_KIND_MAP.get(kind,kind)
            if original_kind in {60,68}:attributes['word_size']=1
        definition=self.catalog.get(kind)
        if not allow_unknown and (not definition or not definition.creatable):raise CircuitError('此元件尚不支持创建。')
        def edit():
            defaults={46:[0],79:[2],81:[0],59:[1],41:[1,0],89:[0],93:[0],101:[0],118:[0,0,0],52:[0]}
            word_size=8 if kind in {30,31,32,33,34,35,36,37,41,46,58,59,61,69,79,81,93,106,118} or (definition and '_word' in definition.symbol) else 1
            component=Component(kind=kind,x=int(x),y=int(y),permanent_id=self.new_id(),word_size=word_size,settings=defaults.get(kind,[]).copy(),cost_gate=-1)
            if kind==118:component.buffer_size=256
            for key,value in attributes.items():
                if not hasattr(component,key):raise CircuitError(f'未知元件属性：{key}')
                setattr(component,key,value)
            self.data.components.append(component);return component
        return self._perform(edit)
    def normalize_foundry_ports(self):
        kinds=FOUNDRY_KIND_MAP if self.port_conversion_enabled else FOUNDRY_PORT_KINDS
        identities=[c.permanent_id for c in self.data.components if c.kind in kinds]
        if not identities:return False
        # Preflight the whole conversion on a copy. A bad port cannot leave an
        # earlier port changed, and the final conversion is one undo operation.
        work=CircuitDocument(copy.deepcopy(self.data),self.catalog)
        for identity in identities:work.set_port_foundry(identity,self.port_conversion_enabled)
        self._perform(lambda:setattr(self,'data',work.data))
        return True
    def set_port_foundry(self,identity,enabled):
        """Change a single port's purpose while anchoring its connected pin."""
        c=self.component(identity)
        if c.kind not in SINGLE_PORT_KINDS:raise CircuitError('只有单引脚的关卡输入／输出支持切换工坊用途。')
        if type(enabled) is not bool:raise CircuitError('工坊用途必须为开或关。')
        if (c.kind in FOUNDRY_PORT_KINDS)==enabled:return False
        old_pin=self.catalog.pins(c)[0]
        width=1 if c.kind in {60,68} else c.word_size
        if not 1<=width<=64:raise CircuitError('端口位宽必须为 1–64。')
        is_input=c.kind in {60,61,106}
        target=(106 if is_input else 58) if enabled else ((60 if width==1 else 61) if is_input else (68 if width==1 else 69))
        def edit():
            c.kind=target;c.word_size=width
            new_pin=self.catalog.pins(c)[0]
            # Keep even wire-interior branches untouched. Native port bodies have
            # different offsets, so move the body instead of rerouting the net.
            c.x+=old_pin.x-new_pin.x;c.y+=old_pin.y-new_pin.y
            return True
        return self._perform(edit)
    def update(self,identity,**attributes):
        def edit():
            component=self.component(identity)
            for key,value in attributes.items():
                if key in {'permanent_id','kind','x','y','rotation'} or not hasattr(component,key):raise CircuitError('请使用专门的元件变换操作。')
                setattr(component,key,value)
        return self._perform(edit)
    def _relocate(self,identities,transform):
        identities=set(identities)
        old_pins={(p.component_id,p.direction,p.index):(p.x,p.y) for p in self.pins() if p.component_id in identities}
        fixed={(p.x,p.y) for p in self.pins() if p.component_id not in identities}
        for identity in identities:transform(self.component(identity))
        new_pins={(p.component_id,p.direction,p.index):(p.x,p.y) for p in self.pins() if p.component_id in identities}
        groups={}
        for key,old in old_pins.items():groups.setdefault(old,set()).add(new_pins[key])
        remap={};bridges=[]
        original_wires=copy.deepcopy(self.data.wires)
        for old,following in groups.items():
            if following=={old}:continue
            interior=any(any(on_segment(old,a,b) and old not in {wire.points[0],wire.points[-1]} for a,b in zip(wire.points,wire.points[1:])) for wire in original_wires if wire.points)
            if interior or old in fixed or len(following)>1:
                if any(any(on_segment(old,a,b) for a,b in zip(w.points,w.points[1:])) for w in original_wires):
                    bridges.extend((new,old) for new in following if new!=old)
            else:remap[old]=next(iter(following))
        blocked={(p.x,p.y) for p in self.pins()}
        for wire in self.data.wires:
            if len(wire.points)<2:continue
            start=remap.get(wire.points[0],wire.points[0]);end=remap.get(wire.points[-1],wire.points[-1])
            if start==wire.points[0] and end==wire.points[-1]:continue
            if len(wire.points)==2:wire.points=route(start,end,blocked)
            else:
                middle=wire.points[1:-1]
                wire.points=compact(route(start,middle[0],blocked)+middle[1:]+route(middle[-1],end,blocked)[1:])
        for start,end in bridges:self.data.wires.append(Wire(points=route(start,end,blocked)))
    def move(self,identities,dx,dy):
        def transform(c):c.x+=int(dx);c.y+=int(dy)
        return self._perform(lambda:self._relocate(identities,transform))
    def rotate(self,identities,turns=1):
        def transform(c):c.rotation=(c.rotation+turns)&3
        return self._perform(lambda:self._relocate(identities,transform))
    def _connection_path(self,first,second,points=None):
        a,b=self.pin(*first),self.pin(*second)
        if a==b:raise CircuitError('请选择两个不同的引脚。')
        if a.width is not None and b.width is not None and a.width!=b.width:raise CircuitError('引脚位宽不匹配。')
        if a.direction=='in' and b.direction=='out':a,b=b,a
        if points:
            path=list(points)
            if path and path[0]==(b.x,b.y) and path[-1]==(a.x,a.y):path.reverse()
            if not path or path[0]!=(a.x,a.y) or path[-1]!=(b.x,b.y):raise CircuitError('导线路径没有连接两个引脚。')
        else:path=route((a.x,a.y),(b.x,b.y),{(p.x,p.y) for p in self.pins()})
        return path
    def connect(self,first,second,color=0,points=None):
        path=self._connection_path(first,second,points)
        def edit():
            wire=Wire(color=color,points=path);self.data.wires.append(wire);return wire
        return self._perform(edit)
    def add_wire(self,points,color=0,comment=''):
        def edit():
            wire=Wire(color=color,comment=comment,points=compact(points));self.data.wires.append(wire);return wire
        return self._perform(edit)
    def delete_wire(self,index):return self._perform(lambda:self.data.wires.pop(index))
    def set_wire_points(self,index,points):
        return self._perform(lambda:setattr(self.data.wires[index],'points',compact(points)))
    def insert_wire_vertex(self,index,point):
        def edit():
            wire=self.data.wires[index];insertion=nearest_wire_point(wire.points,point)
            if insertion is None:return None
            insert_at,position=insertion;wire.points.insert(insert_at,position);return position
        return self._perform(edit)
    @staticmethod
    def _wire_segments(wire,cuts=()):
        segments=[]
        for a,b in zip(wire.points,wire.points[1:]):
            if a==b:continue
            interior=sorted({p for p in cuts if p not in {a,b} and on_segment(p,a,b)},key=lambda p:(p[0]-a[0])**2+(p[1]-a[1])**2)
            points=[a,*interior,b]
            for first,second in zip(points,points[1:]):
                segment=copy.deepcopy(wire);segment.points=[first,second];segments.append(segment)
        return segments
    def draw_wire(self,points,connection=None,color=0,comment=''):
        """Commit a stroke and its branch cuts together; plain crossings stay separate."""
        path=compact(self._connection_path(*connection,points=points) if connection else points)
        if len(path)<2:raise CircuitError('导线需要两个不同的端点。')
        def touches(point,wire_points):return any(on_segment(point,a,b) for a,b in zip(wire_points,wire_points[1:]))
        # Only deliberate nodes connect at crossings: stroke vertices, existing
        # endpoints/bends and component pins, never two bare segment interiors.
        junctions=set(path)
        junctions.update(p for wire in self.data.wires for p in wire.points if touches(p,path))
        junctions.update((p.x,p.y) for p in self.pins() if touches((p.x,p.y),path))
        def edit():
            existing=[]
            for wire in self.data.wires:
                if wire.points and any(p not in {wire.points[0],wire.points[-1]} and touches(p,wire.points) for p in junctions):
                    existing.extend(self._wire_segments(wire,junctions))
                else:existing.append(wire)
            segments=self._wire_segments(Wire(color=color,comment=comment,points=path),junctions)
            self.data.wires[:]=existing+segments;return segments
        return self._perform(edit)
    def split_wire(self,index,point):
        wire=self.data.wires[index];nearest=nearest_wire_point(wire.points,point,include_endpoints=True)
        if nearest is None:return None
        position=nearest[1];segments=self._wire_segments(wire,{position})
        if len(segments)<=1:return None
        def edit():self.data.wires[index:index+1]=segments;return position
        return self._perform(edit)
    def wires_for_components(self,identities):
        """Keep segment chains joining selected pins, pruning dangling branches."""
        identities=set(identities)
        terminals={(p.x,p.y) for c in self.data.components if c.permanent_id in identities for p in self.catalog.pins(c)}
        adjacency={};ends={}
        for index,wire in enumerate(self.data.wires):
            if len(wire.points)<2:continue
            ends[index]=(wire.points[0],wire.points[-1])
            for node in ends[index]:adjacency.setdefault(node,set()).add(index)
        leaves=deque(node for node,edges in adjacency.items() if len(edges)==1 and node not in terminals)
        while leaves:
            node=leaves.popleft()
            if node in terminals or len(adjacency[node])!=1:continue
            edge=next(iter(adjacency[node]))
            for endpoint in ends[edge]:
                adjacency[endpoint].discard(edge)
                if len(adjacency[endpoint])==1 and endpoint not in terminals:leaves.append(endpoint)
        seen=set();kept=set()
        for node,edges in adjacency.items():
            if not edges or node in seen:continue
            pending=[node];nodes=set();component_edges=set()
            while pending:
                following=pending.pop()
                if following in seen:continue
                seen.add(following);nodes.add(following)
                for edge in adjacency[following]:component_edges.add(edge);pending.extend(ends[edge])
            if len(nodes&terminals)>=2:kept.update(component_edges)
        return [self.data.wires[index] for index in sorted(kept)]
    def duplicate(self,identities,dx=8,dy=8):
        identities=set(identities)
        def edit():
            selected=[c for c in self.data.components if c.permanent_id in identities]
            wires=self.wires_for_components(identities);mapping={}
            for component in selected:
                clone=copy.deepcopy(component);clone.permanent_id=self.new_id();mapping[component.permanent_id]=clone.permanent_id
                clone.x+=dx;clone.y+=dy;self.data.components.append(clone)
            for c in self.data.components:
                if c.permanent_id in mapping.values():c.linked=[(mapping.get(a,a),b,name,offset,bits) for a,b,name,offset,bits in c.linked]
            copied=[]
            for wire in wires:
                clone=copy.deepcopy(wire);clone.points=[(x+dx,y+dy) for x,y in clone.points];copied.append(clone)
            self.data.wires.extend(copied);return list(mapping.values())
        return self._perform(edit)
    def delete(self,identities):
        return self.erase(identities)
    def erase(self,identities=(),wire_indices=()):
        identities=set(identities)
        indices=set(wire_indices)
        if any(type(index) is not int or not 0<=index<len(self.data.wires) for index in indices):raise CircuitError('导线不存在。')
        identities&={c.permanent_id for c in self.data.components}
        if not identities and not indices:return False
        def edit():
            pins={(p.x,p.y) for c in self.data.components if c.permanent_id in identities for p in self.catalog.pins(c)}
            self.data.components[:]=[c for c in self.data.components if c.permanent_id not in identities]
            self.data.wires[:]=[w for index,w in enumerate(self.data.wires) if index not in indices and (not w.points or (w.points[0] not in pins and w.points[-1] not in pins))]
            return True
        return self._perform(edit)
    def validate(self):
        issues=[];seen=set()
        for component in self.data.components:
            if component.permanent_id in seen:issues.append(f'重复元件标识：{component.permanent_id}')
            seen.add(component.permanent_id)
            if component.rotation not in range(4):issues.append(f'元件旋转值无效：{component.permanent_id}')
        try:encode_circuit(self.data)
        except CodecError as error:issues.append(str(error))
        return issues
