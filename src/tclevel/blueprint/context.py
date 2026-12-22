"""Resolve graph bindings against current vanilla I/O and UI declarations."""
from dataclasses import dataclass,asdict
import hashlib
import json
from ..host_context import describe_io

@dataclass(frozen=True)
class UITarget:
    id:str
    kind:str
    columns:tuple=()

@dataclass
class BlueprintContext:
    level_id:str
    io:object
    ui_targets:dict
    fingerprint:str
    def field(self,component_id,direction):
        group=self.io.inputs if direction=='in' else self.io.outputs
        matches=[f for f in group if f.component_id==component_id]
        if len(matches)!=1:raise ValueError('输入输出引用不存在或不唯一。')
        return matches[0]
    def ui_address(self,binding):
        if binding.get('unresolved'):raise ValueError('请重新选择粘贴或删除后失效的 UI 引用。')
        target=self.ui_targets.get(binding.get('export_id'))
        if not target or target.kind!=binding.get('kind'):raise ValueError('UI 引用不存在或类型已改变。')
        if 'row' in binding or 'column' in binding:
            row=binding.get('row');col=binding.get('column')
            if target.kind!='table' or type(row)!=int or type(col)!=int or not 0<=row<len(target.columns) or not 0<=col<target.columns[row]:raise ValueError('表格单元格不存在。')
            return f'{target.id}[{row}][{col}]'
        return target.id

def build_blueprint_context(level_id,circuit,ui):
    io=describe_io(circuit);targets={}
    for w in ui.widgets:
        if w.known and w.export_id:
            if w.export_id in targets:raise ValueError('UI id 重复。')
            targets[w.export_id]=UITarget(w.export_id,w.kind,tuple(len(row) for row in w.rows))
    value={'level_id':level_id,'io':asdict(io),'ui':{k:asdict(v) for k,v in targets.items()}}
    digest=hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return BlueprintContext(level_id,io,targets,digest)
