"""Vanilla campaign export and explicit level-reference operations."""
import copy
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import uuid
from .codec import decode_circuit,encode_circuit,CodecError
from .circuit import CircuitDocument,CircuitError
from .project import ProjectError,within,reject_links,replace_when_ready,atomic_write,import_staging
from .metadata import MetaDocument
from .ui_layout import UILayoutDocument
from .component_routing import ComponentRouter


LEVEL_KINDS={41,59}


def apply_unlock_rule(document,target,rule,parents=(),*,body_bounds=None):
    parents=list(dict.fromkeys(parents))
    if target in parents:raise CircuitError('关卡不能以前置条件引用自身。')
    if rule not in {'always','single','all','any'}:raise CircuitError('未知解锁规则。')
    if (rule=='single' and len(parents)!=1) or (rule in {'all','any'} and not parents):raise CircuitError('请为该规则选择前置关卡。')
    work=CircuitDocument(copy.deepcopy(document.data),document.catalog);connections=[]
    def node(name):
        found=next((c for c in work.data.components if c.kind in LEVEL_KINDS and c.user_label==name),None)
        if found:return found
        index=sum(c.kind in LEVEL_KINDS for c in work.data.components)
        return work.add(59,160+(index//8)*28,180-(index%8)*22,user_label=name,rotation=3,word_size=8)
    current=node(target);input_pin=work.pin(current.permanent_id,'in',0);input_point=(input_pin.x,input_pin.y)
    # Existing hand-authored unlock networks must not be silently rewritten.
    from .routing import on_segment
    for wire in work.data.wires:
        if any(on_segment(input_point,a,b) for a,b in zip(wire.points,wire.points[1:])):
            raise CircuitError('此节点已有解锁电路，请先在画布中断开其输入导线，再应用快捷规则。')
    if rule=='always':
        source=work.add(2,current.x-12,current.y+12)
        output=(source.permanent_id,'out',0)
    else:
        sources=[node(name) for name in parents]
        output=(sources[0].permanent_id,'out',0)
        if rule in {'all','any'}:
            for index,source in enumerate(sources[1:]):
                gate=work.add(4 if rule=='all' else 7,current.x-8-index*8,current.y+14+index*8,rotation=3)
                connections.append((output,(gate.permanent_id,'in',0)))
                connections.append(((source.permanent_id,'out',0),(gate.permanent_id,'in',1)))
                output=(gate.permanent_id,'out',0)
    connections.append((output,(current.permanent_id,'in',0)))
    router=ComponentRouter(work,connections,body_bounds)
    for first,second in connections:router.connect(first,second)
    issues=work.validate()
    if issues:raise CircuitError('\n'.join(issues))
    return document._perform(lambda:setattr(document,'data',work.data))


def reference_impact(project,identifier):
    result=[]
    for level in project.levels():
        ui_file=level.path/'ui.txt'
        if ui_file.exists():UILayoutDocument.parse(ui_file.read_bytes().decode('utf-8-sig'))
        file=level.path/'circuit.data'
        if level.id=='main' and file.exists():
            data=decode_circuit(file.read_bytes())
            result.extend({'kind':'map','level':level.id,'component':c.permanent_id,'text':f'main 地图节点：{identifier}'}
                          for c in data.components if c.kind in LEVEL_KINDS and c.user_label==identifier)
        for text_file in level.path.rglob('*'):
            if text_file.suffix not in {'.si','.txt'} or not text_file.is_file():continue
            try:text=text_file.read_text(encoding='utf-8-sig')
            except UnicodeError:continue
            if identifier not in text:continue
            if text_file.name=='meta.txt':
                metadata=MetaDocument.parse(text)
                for field in ['next_level','next_levels','unlocks_levels','copy_solution_to_level']:
                    value=metadata.get(field)
                    if value==identifier or (isinstance(value,list) and identifier in value):
                        result.append({'kind':'metadata','level':level.id,'file':'meta.txt','field':field,'text':f'{level.id}/meta.txt：{field}'})
            elif text_file.suffix=='.si':
                for line_number,line in enumerate(text.splitlines(),1):
                    if re.search(r'(["`])'+re.escape(identifier)+r'\1',line):
                        result.append({'kind':'script','level':level.id,'file':str(text_file.relative_to(level.path)),'line':line_number,'text':f'{level.id}/{text_file.name}:{line_number}，脚本引用需手动核对'})
    return result


def _updated_references(project,identifier,new_id=None):
    updates={}
    for level in project.levels():
        if level.id=='main' and (level.path/'circuit.data').exists():
            doc=CircuitDocument(decode_circuit((level.path/'circuit.data').read_bytes()))
            selected=[c.permanent_id for c in doc.data.components if c.kind in LEVEL_KINDS and c.user_label==identifier]
            if selected:
                if new_id:
                    for identity in selected:doc.component(identity).user_label=new_id
                else:doc.delete(selected)
                updates[(level.id,'circuit.data')]=encode_circuit(doc.data)
        file=level.path/'meta.txt';text=file.read_bytes().decode('utf-8-sig');metadata=MetaDocument.parse(text)
        for field in ['next_level','next_levels','unlocks_levels','copy_solution_to_level']:
            value=metadata.get(field)
            if value==identifier:metadata.set(field,new_id or '')
            elif isinstance(value,list) and identifier in value:metadata.set(field,[new_id if item==identifier else item for item in value] if new_id else [item for item in value if item!=identifier])
        if metadata.render()!=text:updates[(level.id,'meta.txt')]=metadata.render().encode('utf-8')
    return updates


def rename_level(project,identifier,new_id,confirmed=False):
    impacts=reference_impact(project,identifier)
    if impacts and not confirmed:raise ProjectError('关卡存在引用，需要确认影响清单。')
    updates=_updated_references(project,identifier,new_id)
    # Preflight all paths before moving or writing anything.
    for key in updates:project.file_path(*key)
    originals={key:project.read_file(*key) for key in updates}
    project.rename_level(identifier,new_id,references=impacts,confirmed=confirmed)
    try:
        for (level,file),data in updates.items():project.write_file(new_id if level==identifier else level,file,data)
    except OSError:
        project.rename_level(new_id,identifier,confirmed=True)
        for key,data in originals.items():project.write_file(*key,data)
        raise
    return impacts


def delete_level(project,identifier,confirmed=False):
    impacts=reference_impact(project,identifier)
    if not confirmed:raise ProjectError('删除关卡需要确认影响清单。')
    updates=_updated_references(project,identifier)
    originals={key:project.read_file(*key) for key in updates}
    recovery=project.delete_level(identifier,references=impacts,confirmed=True)
    try:
        for (level,file),data in updates.items():
            if level!=identifier:project.write_file(level,file,data)
        # Keep affected map/config files as part of the recovery record.
        for (level,file),data in originals.items():
            target=within(recovery/'references'/level/file,project.root);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
        record=json.loads((recovery/'record.json').read_text(encoding='utf-8'))
        record['reference_after']={f'{level}/{file}':hashlib.sha256(project.read_file(level,file)).hexdigest() for level,file in updates if level!=identifier}
        (recovery/'record.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    except OSError:
        project.restore_level(recovery.name)
        for key,data in originals.items():project.write_file(*key,data)
        raise
    return recovery,impacts


def campaign_export_directory(selected):
    selected=Path(selected).absolute()
    return selected if selected.name.casefold()=='campaign' else selected/'campaign'


def _check_export_destination(project,destination):
    destination=Path(destination).absolute()
    for path in (destination,*destination.parents):
        if path.is_symlink() or path.is_junction():raise ProjectError(f'导出路径不支持链接或目录联接：{path}')
    destination=destination.resolve()
    if destination==destination.parent:raise ProjectError('导出目标不能是磁盘根目录。')
    sources=[project.source,project.config.get('template_source')]
    for protected in [project.root,*(Path(source).resolve() for source in sources if source)]:
        if destination==protected or protected in destination.parents or destination in protected.parents:
            raise ProjectError('导出目录不能覆盖或包含原版目录、当前工程，也不能位于其中。')
    if destination.exists() and not destination.is_dir():raise ProjectError('导出目标不是文件夹。')
    return destination


def _destination_state(destination):
    if not destination.exists():return None
    if not destination.is_dir():raise ProjectError('导出目标目录已发生变化，请重新导出。')
    reject_links(destination)
    stat=destination.stat();identity=(stat.st_dev,stat.st_ino,stat.st_mtime_ns,stat.st_mode);entries=[]
    for path in sorted(destination.rglob('*')):
        if path.is_symlink() or path.is_junction():raise ProjectError(f'不支持链接或目录联接：{path}')
        stat=path.stat();digest=None
        if path.is_file():
            with path.open('rb') as source:digest=hashlib.file_digest(source,'sha256').hexdigest()
        entries.append((path.relative_to(destination).as_posix(),path.is_dir(),stat.st_mtime_ns,stat.st_mode,digest))
    return identity,tuple(entries)


def _merge_campaign(existing,incoming,merged):
    for path in incoming.rglob('*'):
        target=existing/path.relative_to(incoming)
        if target.exists() and path.is_dir()!=target.is_dir():raise ProjectError(f'合并导出存在文件与文件夹同名冲突：{target}')
    shutil.copytree(existing,merged)
    shutil.copytree(incoming,merged,dirs_exist_ok=True)
    return merged


def _install_campaign(prepared,destination,expected_state):
    # Both moves stay in the checked destination parent. Keep the backup out of
    # import_staging: failed rollback must never let its cleanup delete originals.
    parent=destination.parent;prepared=prepared.resolve()
    if prepared.parent.parent!=parent or not prepared.parent.name.startswith('.tc-import-'):
        raise ProjectError('导出暂存目录越界。')
    if _destination_state(destination)!=expected_state:raise ProjectError('导出目标目录已发生变化，请重新导出。')
    backup=None
    if expected_state is not None:
        backup=parent/('.tc-export-backup-'+uuid.uuid4().hex)
        if backup.exists() or backup.resolve().parent!=parent:raise ProjectError('无法分配导出备份目录。')
        replace_when_ready(destination,backup)
    try:
        if backup is not None and _destination_state(backup)!=expected_state:
            raise ProjectError('导出目标目录在移入备份时发生变化，停止导出并恢复。')
        replace_when_ready(prepared,destination)
    except Exception as error:
        if backup is not None:
            try:replace_when_ready(backup,destination)
            except OSError as rollback_error:
                raise ProjectError(f'导出未能完成，原目录已保留在 {backup}；恢复原位置失败：{rollback_error}') from error
        raise
    if backup is not None:
        try:
            if backup.resolve()!=backup or backup.parent!=parent or not backup.name.startswith('.tc-export-backup-'):
                raise ProjectError('导出备份目录边界已改变。')
            reject_links(backup)
            if _destination_state(backup)!=expected_state:raise ProjectError('备份中出现后续修改，停止清理。')
            shutil.rmtree(backup)
        except (OSError,ValueError) as error:
            raise ProjectError(f'导出已完成，但原目录备份未能清理，请保留并检查：{backup}；{error}') from error


def export_campaign(project,destination,*,overrides=None,before_publish=None,existing='error',on_existing=None):
    if existing not in {'error','merge','replace'}:raise ProjectError('未知的已有目录处理方式。')
    overrides=overrides or {}
    for (level_id,relative),data in overrides.items():
        project.resource_file_path(level_id,relative)
        if not isinstance(data,bytes):raise ProjectError('导出覆盖内容必须是字节。')
    from .compatibility import compatibility_export_overrides
    overrides=compatibility_export_overrides(project,overrides)
    from .level_ports import prepare_foundry_overrides
    overrides=prepare_foundry_overrides(project,overrides)
    def read(level_id,relative):
        key=(level_id,relative)
        return overrides[key] if key in overrides else project.read_file(level_id,relative)
    destination=_check_export_destination(project,destination)
    original_state=_destination_state(destination);nonempty=original_state is not None and bool(original_state[1])
    if nonempty and existing=='error' and on_existing is None:raise ProjectError('请选择不存在或为空的导出目录。')
    reject_links(project.campaign)
    from .compatibility import compatibility_issues
    identifiers={level.id for level in project.levels()};issues=compatibility_issues(project,read=read)
    from .component_budget import component_budget_issues
    issues.extend(str(issue) for issue in component_budget_issues(project,overrides))
    for level in project.levels():
        file=level.path/'circuit.data'
        if not file.exists():continue
        doc=None
        try:
            doc=CircuitDocument(decode_circuit(read(level.id,'circuit.data')));issues.extend(f'{level.id}: {message}' for message in doc.validate())
            if level.id=='main':
                issues.extend(f'main: 节点引用不存在的关卡 {c.user_label}' for c in doc.data.components if c.kind in LEVEL_KINDS and c.user_label not in identifiers)
        except CodecError as error:issues.append(f'{level.id}: {error}')
        metadata=MetaDocument.parse(read(level.id,'meta.txt').decode('utf-8-sig'));metadata.validate_fields()
        from .level_ports import foundry_port_issues
        if doc is not None:issues.extend(f'{level.id}: {message}' for message in foundry_port_issues(doc.data,metadata))
        size=metadata.get('size',64);upper=700 if level.id=='main' else 256
        if not 1<=size<=upper:issues.append(f'{level.id}: size={size} 超出当前支持范围 1–{upper}')
    if issues:raise ProjectError('\n'.join(issues))
    destination.parent.mkdir(parents=True,exist_ok=True)
    with import_staging(destination.parent) as folder:
        staging=Path(folder).resolve()
        if staging.parent!=destination.parent:raise ProjectError('临时导出目录越界。')
        shutil.copytree(project.campaign,staging/'campaign')
        for (level_id,relative),data in overrides.items():
            target=within(staging/'campaign'/level_id/relative,staging/'campaign')
            atomic_write(target,data)
        if _destination_state(destination)!=original_state:raise ProjectError('导出目标目录已发生变化，请重新导出。')
        mode=on_existing(destination) if nonempty and on_existing is not None else existing
        if mode is None:return None
        if mode not in {'error','merge','replace'}:raise ProjectError('未知的已有目录处理方式。')
        if nonempty and mode=='error':raise ProjectError('已有导出目录尚未选择处理方式。')
        _check_export_destination(project,destination)
        if _destination_state(destination)!=original_state:raise ProjectError('导出目标目录已发生变化，请重新导出。')
        prepared=staging/'campaign'
        if mode=='merge' and destination.exists():prepared=_merge_campaign(destination,prepared,staging/'merged')
        if before_publish:before_publish()
        _check_export_destination(project,destination)
        if _destination_state(destination)!=original_state:raise ProjectError('导出目标目录已发生变化，请重新导出。')
        _install_campaign(prepared,destination,original_state)
    return destination
