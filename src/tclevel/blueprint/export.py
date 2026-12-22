"""Capture current source buffers, compile snapshots, guard against late edits."""
from dataclasses import dataclass,field
from pathlib import Path
import hashlib
import json
from ..project import ProjectError,reject_links
from ..codec import CircuitData,decode_circuit,encode_circuit
from ..ui_layout import UILayoutDocument
from ..compiler_paths import compiler_file
from ..simplex import build_context,check_source,preflight_source
from .model import BlueprintDocument,UnsupportedBlueprint,dump_blueprint,load_blueprint
from .storage import read_optional,script_digest
from .context import build_blueprint_context
from .compiler import compile_blueprint
from ..inherited_io import IOResolver
from ..script_source import resolve_script,campaign_file_key

class BlueprintExportError(ProjectError):
    def __init__(self,message,code='INVALID_BLUEPRINT'):super().__init__(message);self.code=code

@dataclass
class BlueprintExportSnapshot:
    project:object
    files:dict
    blueprints:dict
    fingerprint:str
    unified_levels:tuple=()

@dataclass
class BlueprintExportPlan:
    overrides:dict
    diagnostics:list
    checked:bool
    snapshot_fingerprint:str
    def assert_current(self,workspace):
        if capture_export_snapshot(workspace).fingerprint!=self.snapshot_fingerprint:raise BlueprintExportError('准备导出后工程或文件发生变化，请重新导出。','STALE_EXPORT')

def capture_export_snapshot(workspace):
    project=workspace.project;documents=[workspace.document(info.id) for info in project.levels()]
    reject_links(project.campaign)
    from ..logic_storage import LogicGraphStore
    for level in documents:
        level.logic  # Recover interrupted script/graph commits before reading native bytes.
        if LogicGraphStore(project).path(level.id).is_file():level.unified_logic
    all_files={p.relative_to(project.campaign).as_posix():p.read_bytes() for p in project.campaign.rglob('*') if p.is_file()}
    # Native shared-data folders may have scripts/ISA/UI but no meta.txt.
    files={(parts[0],'/'.join(parts[1:])):data for relative,data in all_files.items() if len(parts:=relative.split('/'))>1}
    original_files=dict(files);graphs={};graph_hashes={};unified=[]
    for shared in getattr(workspace,'shared_documents',{}).values():
        shared.check_save_conflicts()
        for relative,doc in shared.texts.items():
            if doc.dirty:files[campaign_file_key(shared.id,relative)]=doc.bytes()
    for level in documents:
        if level.circuit and level.circuit.dirty:
            current=files.get((level.id,'circuit.data'))
            if current!=level.circuit_original_bytes:raise BlueprintExportError(level.id+' 电路文件存在外部修改冲突。','SOURCE_CONFLICT')
            files[level.id,'circuit.data']=encode_circuit(level.circuit.data)
        for relative,doc in level.texts.items():
            if doc.dirty:
                key=(level.id,Path(relative).as_posix());current=files.get(key)
                if current is not None and current!=doc.original:raise BlueprintExportError(level.id+'/'+relative+' 存在外部修改冲突。','SOURCE_CONFLICT')
                files[key]=doc.bytes()
        if level._unified_logic or (level.texts.get('test.si') and level.texts['test.si'].dirty):
            level.retire_legacy_logic();unified.append(level.id)
            if level._unified_logic:
                level._unified_logic.refresh_from_text()
                if level._unified_logic.graph and any(n.fields.get('ui_binding_unresolved') for n in level._unified_logic.graph.all_nodes().values()):raise BlueprintExportError(level.id+' 存在未确认的 UI 单元格引用，请重新选择目标。','INVALID_UI_REFERENCE')
        if level._unified_logic and level._unified_logic.graph:graph_hashes['unified:'+level.id]=script_digest(level._unified_logic.graph.dump_bytes())
        logic=level.logic;disk_graph=read_optional(logic.store.path(level.id));graph_hashes[level.id]=script_digest(disk_graph)
        if logic.dirty and disk_graph!=logic._saved:raise BlueprintExportError(level.id+' 蓝图文件存在外部修改冲突。','SOURCE_CONFLICT')
        graph=logic.blueprint
        if not logic.dirty and disk_graph!=logic._saved:
            try:graph=load_blueprint(disk_graph) if disk_graph is not None else None
            except (ValueError,UnicodeError) as error:raise BlueprintExportError(level.id+': '+str(error)) from error
        if isinstance(graph,UnsupportedBlueprint):raise BlueprintExportError(level.id+': '+graph.reason)
        if isinstance(graph,BlueprintDocument):
            graph_hashes[level.id]=script_digest(dump_blueprint(graph))+':'+str(script_digest(disk_graph))
            if graph.mode=='blueprint':
                expected=logic._expected_digest if graph is logic.blueprint else graph.generation.get('script_digest')
                if script_digest(original_files.get((level.id,'test.si')))!=expected:raise BlueprintExportError(level.id+'/test.si 存在外部修改冲突。','SOURCE_CONFLICT')
                graphs[level.id]=load_blueprint(dump_blueprint(graph))
    changed_scripts={key for key,data in files.items() if key[1].endswith('test.si') and data!=original_files.get(key)}
    # Shared consumers must be checked even after saving their source clears dirty state.
    for level in documents:
        try:script=resolve_script(project,level.id,files=files)
        except (ValueError,OSError) as error:raise BlueprintExportError(level.id+'：'+str(error),'SHARED_SCRIPT_ERROR') from error
        folder,name=script.origin.rsplit('/',1)
        if (script.shared or campaign_file_key(folder,name) in changed_scripts) and level.id not in unified:unified.append(level.id)
    value={'files':{'/'.join(key):script_digest(data) for key,data in files.items()},'disk':{key:script_digest(data) for key,data in all_files.items()},'graphs':graph_hashes}
    fingerprint=hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
    return BlueprintExportSnapshot(project,files,graphs,fingerprint,tuple(unified))

def prepare_export_snapshot(snapshot,game,allow_unchecked=False):
    overrides=dict(snapshot.files);diagnostics=[];checked=True
    try:resolver=IOResolver(snapshot.project,files=snapshot.files)
    except (ValueError,OSError) as error:raise BlueprintExportError(str(error),'INHERITED_IO_CONFLICT') from error
    resolved={}
    for level_id in resolver.ids:
        try:script=resolve_script(snapshot.project,level_id,files=snapshot.files)
        except (ValueError,OSError) as error:
            # capture_export_snapshot validates complete shared sources. Partial
            # pass-through snapshots may omit unrelated scripts; keep that contract.
            if level_id in snapshot.unified_levels or level_id in snapshot.blueprints:
                raise BlueprintExportError(level_id+'：'+str(error),'SHARED_SCRIPT_ERROR') from error
            script=None
        preflight=preflight_source(script.source,script.origin,syntax=False) if script else None
        if preflight and preflight.status!='ok':
            raise BlueprintExportError('；'.join(f'{d.file}:{d.line}：{d.message}' for d in preflight.diagnostics),
                                       'RUNTIME_INCOMPATIBLE')
        if preflight:diagnostics.extend(preflight.diagnostics)
        # Unchanged unrelated boards (including future, read-only formats)
        # remain byte-for-byte pass-through unless their script is checked.
        if not resolver.parents[level_id]:continue
        try:resolved[level_id]=resolver.resolve(level_id)
        except (ValueError,OSError) as error:raise BlueprintExportError(str(error),'INHERITED_IO_CONFLICT') from error
        effective=resolved[level_id]
        if effective.inherited_ids:
            overrides[level_id,'circuit.data']=encode_circuit(effective.circuit)
    def read_circuit(level_id):
        if level_id not in resolved:
            try:resolved[level_id]=resolver.resolve(level_id)
            except (ValueError,OSError) as error:raise BlueprintExportError(str(error),'INHERITED_IO_CONFLICT') from error
        return resolved[level_id].circuit
    from ..simplex_syntax import parse_simplex
    for level_id in snapshot.unified_levels:
        try:source=resolve_script(snapshot.project,level_id,files=snapshot.files).source
        except (ValueError,OSError) as error:raise BlueprintExportError(level_id+'：'+str(error),'SHARED_SCRIPT_ERROR') from error
        parsed=parse_simplex(source)
        if not parsed.program or parsed.diagnostics:raise BlueprintExportError(level_id+' 的 Simplex 无法解析，不能导出过期蓝图。','INVALID_SOURCE')
        if compiler_file(game) is None:
            if not allow_unchecked:raise BlueprintExportError('尚未通过原版编译检查；请选择编译器或明确选择未检查导出。','MISSING_COMPILER')
            checked=False
        else:
            circuit=read_circuit(level_id);result=check_source(source,build_context(circuit),game)
            if result.status!='ok':raise BlueprintExportError(level_id+' 原版编译检查失败：'+result.status+'；'+'；'.join(d.message for d in result.diagnostics),'COMPILE_FAILED')
    for level_id,doc in snapshot.blueprints.items():
        try:
            circuit=read_circuit(level_id);ui=UILayoutDocument.parse(snapshot.files.get((level_id,'ui.txt'),b'').decode('utf-8-sig'))
            context=build_blueprint_context(level_id,circuit,ui);generated=compile_blueprint(doc,context)
        except (ValueError,KeyError) as error:raise BlueprintExportError(level_id+': '+str(error)) from error
        diagnostics.extend(generated.diagnostics)
        if generated.source is None:raise BlueprintExportError(level_id+': '+'；'.join(d.message for d in generated.diagnostics if d.severity=='error'))
        if compiler_file(game) is None:
            if not allow_unchecked:raise BlueprintExportError('蓝图尚未通过原版编译检查；请选择编译器或明确选择未检查导出。','MISSING_COMPILER')
            checked=False
        else:
            result=check_source(generated.source,build_context(circuit),game)
            if result.status!='ok':raise BlueprintExportError(level_id+' 原版编译检查失败：'+result.status+'；'+'；'.join(d.message for d in result.diagnostics),'COMPILE_FAILED')
        overrides[level_id,'test.si']=generated.source.encode('utf-8')
    from ..level_ports import prepare_foundry_overrides
    overrides=prepare_foundry_overrides(snapshot.project,overrides)
    return BlueprintExportPlan(overrides,diagnostics,checked,snapshot.fingerprint)

def prepare_blueprint_export(workspace,game,allow_unchecked=False):return prepare_export_snapshot(capture_export_snapshot(workspace),game,allow_unchecked)
