"""Persistent function-frame geometry, placement and collision constraints."""
from dataclasses import dataclass,asdict,replace
import heapq,math
from .logic_authoring import children,child

SECTION_GAP=80.0
DEFAULT_WIDTH=960.0
DEFAULT_HEIGHT=640.0
MIN_WIDTH=420.0
MIN_HEIGHT=240.0
PAD=32.0
HEADER=64.0

@dataclass(frozen=True)
class Geometry:
 x:float;y:float;width:float;height:float;origin_x:float=PAD;origin_y:float=HEADER
 @property
 def right(self):return self.x+self.width
 @property
 def bottom(self):return self.y+self.height
 def translated(self,dx,dy):return replace(self,x=self.x+dx,y=self.y+dy)
 def to_dict(self):return asdict(self)

def has_gap(a,b,gap=SECTION_GAP):
 return a.right+gap<=b.x+1e-7 or b.right+gap<=a.x+1e-7 or a.bottom+gap<=b.y+1e-7 or b.bottom+gap<=a.y+1e-7

def display_nodes(section):
 hidden={n.id for n in section.nodes.values() if n.kind in {'block','param','case'}};aliases={}
 for n in section.nodes.values():
  if n.fields.get('count_loop'):
   stack=[e.target for e in children(section,n.id) if e.role=='condition']
   while stack:
    identity=stack.pop()
    if identity in hidden:continue
    hidden.add(identity);stack.extend(e.target for e in children(section,identity))
  if n.fields.get('workflow_owner'):
   stack=[n.id]
   while stack:
    identity=stack.pop()
    if identity in hidden:continue
    hidden.add(identity);stack.extend(e.target for e in children(section,identity))
  if n.fields.get('result_of'):hidden.add(n.id);aliases[n.id]=n.fields['result_of']
 for n in section.nodes.values():
  if n.fields.get('workflow_key')=='assert':
   condition=child(section,n.id,'condition')
   if condition:hidden.add(condition.id)
  if n.kind in {'input_read','output_read','output_is_z'}:
   for edge in children(section,n.id):
    if edge.role=='target' and section.nodes.get(edge.target) and section.nodes[edge.target].kind=='identifier':hidden.add(edge.target)
  if n.kind=='struct_literal':
   stack=[edge.target for edge in children(section,n.id) if edge.role=='field']
   while stack:
    child_id=stack.pop()
    if child_id in hidden or child_id not in section.nodes:continue
    nested=section.nodes[child_id]
    if nested.kind!='field' and not nested.fields.get('implicit_default'):continue
    hidden.add(child_id);stack.extend(edge.target for edge in children(section,child_id))
  if n.kind=='expression_statement':
   wrapped=child(section,n.id,'expression')
   if wrapped and wrapped.kind=='call':hidden.add(wrapped.id);aliases[wrapped.id]=n.id
  if n.fields.get('call_result'):
   wrapped=child(section,n.id,'value')
   if wrapped and wrapped.kind=='call':hidden.add(wrapped.id);aliases[wrapped.id]=n.id
  if n.kind=='call':
   callee=child(section,n.id,'callee')
   if callee and callee.kind=='identifier':hidden.add(callee.id)
  if n.fields.get('implicit_default') and n.kind in {'number','bool','string','identifier'}:hidden.add(n.id)
 return [n for n in section.nodes.values() if n.id not in hidden],hidden,aliases

def content_bounds(section):
 visible,_,_=display_nodes(section);rects=[]
 if section.function:rects.append((-10.0,-2.0,270.0,110.0))
 for n in visible:
  effective=child(section,n.id,'expression') if n.kind=='expression_statement' else n
  height=max(110,80+26*(len(children(section,effective.id))+2)) if effective else 110
  rects.append((n.x-10,n.y-2,n.x+270,n.y+height))
 if not rects:rects=[(0,0,260,110)]
 left=min(r[0] for r in rects);top=min(r[1] for r in rects)
 return Geometry(left,top,max(r[2] for r in rects)-left,max(r[3] for r in rects)-top)

def _saved(section):
 raw=section.fields.get('layout')
 if not isinstance(raw,dict):return None
 try:
  g=Geometry(**{k:float(raw[k]) for k in Geometry.__dataclass_fields__})
  if any(not math.isfinite(v) or abs(v)>1e9 for v in asdict(g).values()) or g.width<MIN_WIDTH or g.height<MIN_HEIGHT:return None
  return g
 except (KeyError,TypeError,ValueError):return None

def required_bounds(section,g):
 b=content_bounds(section);left=g.x+g.origin_x+b.x-PAD;top=g.y+g.origin_y+b.y-HEADER
 return Geometry(left,top,b.width+2*PAD,b.height+HEADER+PAD)

def _expanded_for_contents(section,g):
 b=required_bounds(section,g);left=min(g.x,b.x);top=min(g.y,b.y);right=max(g.right,b.right,left+MIN_WIDTH);bottom=max(g.bottom,b.bottom,top+MIN_HEIGHT)
 return Geometry(left,top,right-left,bottom-top,g.x+g.origin_x-left,g.y+g.origin_y-top)

def nearby(g,obstacles):
 """Search adjacent free positions, keeping the requested size and local origin."""
 obstacles=list(obstacles);queue=[];seen=set();serial=0
 def push(x,y):
  nonlocal serial
  key=(round(x,6),round(y,6))
  if key in seen:return
  seen.add(key);serial+=1;heapq.heappush(queue,((x-g.x)**2+(y-g.y)**2,serial,x,y))
 push(g.x,g.y)
 for _ in range(10000):
  if not queue:break
  _,_,x,y=heapq.heappop(queue);candidate=replace(g,x=x,y=y)
  block=next((r for r in obstacles if not has_gap(candidate,r)),None)
  if block is None:return candidate
  push(block.x-g.width-SECTION_GAP,y);push(block.right+SECTION_GAP,y);push(x,block.y-g.height-SECTION_GAP);push(x,block.bottom+SECTION_GAP)
 return replace(g,x=max([r.right for r in obstacles]+[g.x])+SECTION_GAP)

def resolve_layouts(document):
 requests=[];cursor=0
 for section in document.sections:
  saved=_saved(section)
  if saved:
   fitted=_expanded_for_contents(section,saved);requests.append((0 if fitted==saved else 1,section.id,fitted))
  else:
   b=content_bounds(section);g=Geometry(b.x-PAD,cursor,max(DEFAULT_WIDTH,b.width+2*PAD),max(DEFAULT_HEIGHT,b.height+HEADER+PAD),PAD-b.x,HEADER-b.y)
   requests.append((2,section.id,g));cursor=g.bottom+SECTION_GAP
 result={}
 for _,sid,g in sorted(requests,key=lambda r:r[0]):result[sid]=nearby(g,result.values())
 return result

def _first_contact(a,b,obstacle):
 """Earliest strict overlap along an interpolated move/resize; stops at the gap."""
 low=0.0;high=1.0
 constraints=[(a.x-obstacle.right-SECTION_GAP,b.x-obstacle.right-SECTION_GAP),
              (obstacle.x-a.right-SECTION_GAP,obstacle.x-b.right-SECTION_GAP),
              (a.y-obstacle.bottom-SECTION_GAP,b.y-obstacle.bottom-SECTION_GAP),
              (obstacle.y-a.bottom-SECTION_GAP,obstacle.y-b.bottom-SECTION_GAP)]
 for start,end in constraints:
  delta=end-start
  if abs(delta)<1e-12:
   if start>=-1e-9:return None
  elif delta>0:high=min(high,-start/delta)
  else:low=max(low,-start/delta)
 if low<high-1e-10 and high>0 and low<1:return max(0.0,low)
 return None

def constrained_transition(start,target,obstacles):
 amount=1.0
 for other in obstacles:
  hit=_first_contact(start,target,other)
  if hit is not None:amount=min(amount,hit)
 return Geometry(**{k:getattr(start,k)+(getattr(target,k)-getattr(start,k))*amount for k in Geometry.__dataclass_fields__})

def _persist(document,layouts):
 for section in document.sections:
  if section.id in layouts:section.fields['layout']=layouts[section.id].to_dict()

def move_section(document,section_id,target,base=None):
 layouts=dict(base or resolve_layouts(document));start=layouts[section_id]
 target=replace(start,x=target.x,y=target.y)
 obstacles=[r for sid,r in layouts.items() if sid!=section_id]
 direct=constrained_transition(start,target,obstacles);candidates=[direct]
 for horizontal_first in [True,False]:
  intermediate=replace(direct,x=target.x) if horizontal_first else replace(direct,y=target.y)
  slide=constrained_transition(direct,intermediate,obstacles)
  candidates.append(constrained_transition(slide,replace(slide,x=target.x,y=target.y),obstacles))
 result=min(candidates,key=lambda g:(g.x-target.x)**2+(g.y-target.y)**2)
 layouts[section_id]=result;_persist(document,layouts);return result

def resize_section(document,section_id,target,base=None):
 layouts=dict(base or resolve_layouts(document));start=layouts[section_id];section=next(s for s in document.sections if s.id==section_id);needed=required_bounds(section,start)
 left=min(target.x,needed.x);top=min(target.y,needed.y);right=max(target.right,needed.right,left+MIN_WIDTH);bottom=max(target.bottom,needed.bottom,top+MIN_HEIGHT)
 target=Geometry(left,top,right-left,bottom-top,start.x+start.origin_x-left,start.y+start.origin_y-top)
 result=constrained_transition(start,target,(r for sid,r in layouts.items() if sid!=section_id));layouts[section_id]=result;_persist(document,layouts);return result

def place_new_section(document,section_id,x,y,existing=None):
 layouts=dict(existing or resolve_layouts(document));layouts.pop(section_id,None);section=next(s for s in document.sections if s.id==section_id);b=content_bounds(section)
 g=Geometry(x,y,max(DEFAULT_WIDTH,b.width+2*PAD),max(DEFAULT_HEIGHT,b.height+HEADER+PAD),PAD-b.x,HEADER-b.y)
 layouts[section_id]=nearby(g,layouts.values());_persist(document,layouts);return layouts[section_id]
