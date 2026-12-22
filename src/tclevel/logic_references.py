"""Reversible literal UI addresses in the unified Simplex graph."""
import copy,json,re
from .logic_authoring import children,child,function_name
from .project import ProjectError
from .ui_layout import UILayoutDocument

_ADDRESS=re.compile(r'^([^\[\]]+)(?:\[(\d+)\]\[(\d+)\])?$')
def literal_address(node):
 if node.kind not in {'string','template'}:return None
 if node.kind=='string':value=node.fields.get('value','')
 else:
  text=node.fields.get('text','')
  try:value=json.loads(text) if text.startswith('"') else text[1:-1] if text.startswith('`') and '{' not in text else None
  except ValueError:return None
 return value if isinstance(value,str) and _ADDRESS.fullmatch(value) else None

def ui_arguments(graph):
 from .host_api import is_ui_target_function
 for section in graph.sections:
  for node in section.nodes.values():
   if node.kind!='call' or not is_ui_target_function(function_name(section,node) or ''):continue
   args=[edge for edge in children(section,node.id) if edge.role=='argument']
   if args:
    argument=section.nodes[args[0].target];address=literal_address(argument)
    if address is not None:yield argument,address

def raw_changes(before,after):
 try:old=UILayoutDocument.parse(before);new=UILayoutDocument.parse(after)
 except ValueError:return []
 existing={w.export_id:w for w in new.widgets if w.export_id};result=[]
 for widget in old.widgets:
  if not widget.export_id:continue
  target=existing.get(widget.export_id)
  if target is None or target.kind!=widget.kind:result.append({'operation':'delete','export_id':widget.export_id})
  elif widget.kind=='table' and widget.rows!=target.rows:result.append({'operation':'ambiguous','export_id':widget.export_id})
 return result

class UnifiedReferencePatch:
 def __init__(self,logic,changes,ui_transition=None):
  self.logic=logic;self.ui_transition=ui_transition;logic.refresh_from_text();self.transitions=[]
  if not logic.graph or logic.parse_status!='current':return
  for node,address in ui_arguments(logic.graph):
   literal_key='value' if node.kind=='string' else 'text'
   before={k:copy.deepcopy(node.fields.get(k)) for k in [literal_key,'ui_binding_unresolved']};after=copy.deepcopy(before)
   match=_ADDRESS.fullmatch(address);identifier,row,column=match.groups();row=int(row) if row is not None else None;column=int(column) if column is not None else None
   for change in changes:
    if identifier!=change.get('export_id'):continue
    op=change['operation']
    if op=='rename':identifier=change['new_id']
    elif op=='delete':after['ui_binding_unresolved']=True
    elif op=='ambiguous' and row is not None:after['ui_binding_unresolved']=True
    elif op=='rows' and row is not None:
     value=row if change['axis']=='row' else column;at=change['index'];delta=change['delta']
     if delta<0 and value==at:after['ui_binding_unresolved']=True
     elif value>=at:
      if change['axis']=='row':row+=delta
      else:column+=delta
   target=identifier+(f'[{row}][{column}]' if row is not None else '')
   if target!=address:after[literal_key]=target if node.kind=='string' else json.dumps(target,ensure_ascii=False)
   if before!=after:self.transitions.append((node.id,before,after))
 def change(self,forward):
  self.logic.refresh_from_text();updates=[];nodes=self.logic.graph.all_nodes()
  for nid,before,after in self.transitions:
   old,new=(before,after) if forward else (after,before);node=nodes.get(nid)
   if node is None:
    literal_key='value' if 'value' in old else 'text'
    matches=[n for n,address in ui_arguments(self.logic.graph) if n.fields.get(literal_key)==old.get(literal_key)]
    node=matches[0] if len(matches)==1 else None
   if node is None or any(node.fields.get(k)!=v for k,v in old.items()):raise ProjectError('UI 引用已被另行修改，撤销存在冲突；已保留现有脚本。')
   updates.append((node.id,new))
  def mutate(graph):
   for nid,value in updates:
    node=graph.all_nodes()[nid]
    for k,v in value.items():
     if v is None:node.fields.pop(k,None)
     else:node.fields[k]=v
  if updates and self.logic.apply_graph_edit('更新 UI 引用',mutate) and self.ui_transition:
   document,before_ui,after_ui=self.ui_transition
   effect=UIHistoryEffect(document,before_ui,after_ui) if forward else UIHistoryEffect(document,after_ui,before_ui)
   self.logic.past[-1]=(*self.logic.past[-1],effect)
 def apply(self):self.change(True)
 def undo(self):self.change(False)
 def redo(self):self.change(True)

class CompoundPatch:
 def __init__(self,patches):self.patches=patches
 def apply(self):
  done=[]
  try:
   for patch in self.patches:patch.apply();done.append(patch)
  except Exception:
   for patch in reversed(done):patch.undo()
   raise
 def undo(self):
  for patch in reversed(self.patches):patch.undo()
 def redo(self):self.apply()


class UIHistoryEffect:
 def __init__(self,document,before,after):self.document=document;self.before=before;self.after=after
 def change(self,old,new):
  if self.document.text!=old:raise ProjectError('UI 已被另行修改，撤销存在冲突；已保留内容。')
  self.document.set_text(new)
 def undo(self):self.change(self.after,self.before)
 def redo(self):self.change(self.before,self.after)
