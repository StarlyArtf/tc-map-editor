"""Keep editor-side graphs alongside campaign directory operations."""
import json
import shutil
import uuid
from ..project import ProjectError,atomic_write,within,reject_links,validate_id,import_staging
from .storage import BlueprintStore

def remove_owned(folder,root):
    folder=within(folder,root)
    if folder==root:raise ProjectError('不能删除工程根目录。')
    reject_links(folder)
    if folder.exists():shutil.rmtree(folder)

class LifecycleEdit:
    def __init__(self,project,operation,level_id,new_id=None,recovery_token=None,journal=None):
        self.project=project;self.operation=operation;self.level_id=validate_id(level_id);self.new_id=validate_id(new_id) if new_id else None
        self.recovery_token=recovery_token;self.store=BlueprintStore(project);self.applied=False
        if recovery_token and (len(recovery_token)!=32 or any(c not in '0123456789abcdef' for c in recovery_token)):raise ProjectError('无效恢复记录。')
        side=self.store.folder(level_id)
        if operation in {'copy','rename'}:
            if not new_id:raise ProjectError('缺少目标关卡 ID。')
            self.source=side;self.destination=self.store.folder(new_id)
        else:
            if not recovery_token:raise ProjectError('缺少恢复记录。')
            recovery=within(project.root/'.editor/recovery'/recovery_token,project.root);reject_links(recovery)
            self.source,self.destination=(side,recovery/'blueprint') if operation=='delete' else (recovery/'blueprint',side)
        from ..logic_storage import LogicGraphStore
        logic=LogicGraphStore(project);logic_side=logic.folder(level_id)
        if operation in {'copy','rename'}:logic_pair=(logic_side,logic.folder(new_id))
        else:logic_pair=(logic_side,recovery/'logic') if operation=='delete' else (recovery/'logic',logic_side)
        self.pairs=[(self.source,self.destination),logic_pair]
        folder=within(project.root/'.editor/blueprint-operations' ,project.root);reject_links(folder)
        self.journal=journal or folder/(uuid.uuid4().hex+'.json')
    def apply(self):
        for source,destination in self.pairs:
            reject_links(source);reject_links(destination)
            if destination.exists():raise ProjectError('目标关卡的蓝图数据已存在，请先保留并处理。')
        if not any(source.exists() for source,destination in self.pairs):return
        record={'operation':self.operation,'level_id':self.level_id,'new_id':self.new_id,'recovery_token':self.recovery_token}
        atomic_write(self.journal,json.dumps(record).encode());self.applied=True
        try:
            for source,destination in self.pairs:
                if not source.exists():continue
                destination.parent.mkdir(parents=True,exist_ok=True)
                if self.operation=='copy':shutil.copytree(source,destination)
                else:source.rename(destination)
        except Exception:self.rollback();raise
    def complete(self):
        if self.journal.exists():self.journal.unlink()
    def rollback(self):
        if not self.applied:return
        for source,destination in reversed(self.pairs):
            if destination.exists():
                if self.operation=='copy':remove_owned(destination,self.project.root)
                elif not source.exists():destination.rename(source)
                else:raise ProjectError('蓝图回滚路径冲突，已保留恢复记录。')
        self.complete();self.applied=False
    def copy_native(self,source,destination):
        parent=within(self.project.root/'.editor/blueprint-copy-staging',self.project.root);reject_links(parent);parent.mkdir(parents=True,exist_ok=True)
        with import_staging(parent) as staging:
            staged=staging/'level'
            shutil.copytree(source,staged)
            self.project.localization.remap_level(self.new_id,root=staged)
            staged.rename(destination)

class BlueprintLifecycle:
    def __init__(self,project):self.project=project
    def prepare(self,operation,level_id,new_id=None,recovery_token=None):return LifecycleEdit(self.project,operation,level_id,new_id,recovery_token)
    def recover(self):
        folder=self.project.root/'.editor/blueprint-operations'
        if not folder.exists():return
        reject_links(folder)
        for file in folder.glob('*.json'):
            try:record=json.loads(file.read_bytes());edit=LifecycleEdit(self.project,**record,journal=file)
            except (ValueError,TypeError) as error:raise ProjectError('蓝图目录操作恢复记录损坏。') from error
            op=edit.operation;native=self.project.level_path(edit.level_id,False);exists=(native/'meta.txt').is_file()
            if op in {'copy','rename'}:
                target=self.project.level_path(edit.new_id,False);committed=(target/'meta.txt').is_file()
                if op=='rename' and committed and exists:raise ProjectError('蓝图目录恢复存在两个关卡，请先保留工程副本。')
            elif op=='delete':committed=not exists and (self.project.root/'.editor/recovery'/edit.recovery_token/'level/meta.txt').is_file()
            else:committed=exists
            if committed:
                for source,destination in edit.pairs:
                    if source.exists() and not destination.exists():
                        reject_links(source);reject_links(destination);destination.parent.mkdir(parents=True,exist_ok=True)
                        if op=='copy':shutil.copytree(source,destination)
                        else:source.rename(destination)
                edit.complete()
            else:edit.applied=True;edit.rollback()
