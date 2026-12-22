"""Targeted reversible UI binding edits, independent of unrelated graph changes."""
import copy
from ..project import ProjectError
from .model import BlueprintDocument

def ui_reference_impact(document,change):
    if not isinstance(document,BlueprintDocument):return []
    return [(g.id,n.id,copy.deepcopy(n.properties['binding'])) for g in document.graphs.values() for n in g.nodes.values()
            if n.kind.startswith('ui_') and n.properties.get('binding',{}).get('export_id')==change.get('export_id')]

class ReferencePatch:
    def __init__(self,document,changes,history=None):self.document=document;self.changes=changes;self.history=history
    def change(self,forward):
        transitions=[]
        for gid,nid,before,after in self.changes:
            n=self.document.graphs.get(gid).nodes.get(nid) if gid in self.document.graphs else None
            old,new=(before,after) if forward else (after,before)
            if n:
                if n.properties.get('binding')!=old:raise ProjectError('蓝图引用已被另行修改，撤销存在冲突；未覆盖内容。')
                transitions.append((n,old,new,gid,nid))
        for n,old,new,gid,nid in transitions:
            n.properties['binding']=copy.deepcopy(new)
            if self.history:
                for _,snapshot in self.history.past+self.history.future:
                    target=snapshot.graphs.get(gid).nodes.get(nid) if gid in snapshot.graphs else None
                    if target and target.properties.get('binding')==old:target.properties['binding']=copy.deepcopy(new)
        if self.history:self.history.revision+=1
    def apply(self):self.change(True)
    def undo(self):self.change(False)
    def redo(self):self.change(True)

def rewrite_ui_references(document,change,history=None):
    changes=[]
    for gid,nid,before in ui_reference_impact(document,change):
        after=copy.deepcopy(before);op=change['operation']
        if op=='rename':after['export_id']=change['new_id']
        elif op=='delete':after['unresolved']=True
        elif op=='ambiguous' and ('row' in after or 'column' in after):after['unresolved']=True
        elif op=='rows':
            axis=change['axis'];index=change['index'];delta=change['delta'];value=after.get(axis)
            if value is not None:
                if delta<0 and value==index:after['unresolved']=True
                elif value>=index:after[axis]=value+delta
        if before!=after:changes.append((gid,nid,before,after))
    return ReferencePatch(document,changes,history)
