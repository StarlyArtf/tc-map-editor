"""Bounded, journaled writes of editor graphs and their generated script."""
import base64
import hashlib
import json
from ..project import ProjectError,validate_id,within,reject_links,atomic_write
from .model import load_blueprint

def script_digest(data):return hashlib.sha256(data).hexdigest() if data is not None else None
def read_optional(path):return path.read_bytes() if path.is_file() else None
def encode(data):return base64.b64encode(data).decode('ascii') if data is not None else None
def decode(data):return base64.b64decode(data,validate=True) if data is not None else None

class BlueprintStore:
    def __init__(self,project):self.project=project
    def folder(self,level_id):
        validate_id(level_id);root=self.project.root;path=root/'.editor/blueprints'/level_id
        for item in [root/'.editor',root/'.editor/blueprints',path]:
            if item.exists() or item.is_symlink():reject_links(item)
        return within(path,root)
    def path(self,level_id):return self.folder(level_id)/'test.blueprint.json'
    def script_path(self,level_id):return self.project.file_path(level_id,'test.si')
    def assert_script(self,level_id,expected):
        if script_digest(read_optional(self.script_path(level_id)))!=expected:raise ProjectError('test.si 存在外部修改冲突；请保留内容并明确选择来源后再生成。')
    def load(self,level_id):
        self.recover_level(level_id);file=self.path(level_id)
        return load_blueprint(file.read_bytes()) if file.exists() else None
    def backup_source(self,level_id,data):
        path=self.folder(level_id)/f'source-{script_digest(data)}.si'
        if not path.exists():atomic_write(path,data)
    def write_payload(self,path,data):
        if data is None:
            if path.exists():path.unlink()
        else:atomic_write(path,data)
    def commit(self,level_id,draft_bytes,generated_bytes,expected_script_digest):
        graph=self.path(level_id);script=self.script_path(level_id);journal=self.folder(level_id)/'pending.json'
        self.recover_level(level_id)
        if generated_bytes is not None:self.assert_script(level_id,expected_script_digest)
        old_graph=read_optional(graph);old_script=read_optional(script)
        record={'old_graph':encode(old_graph),'new_graph':encode(draft_bytes),'old_script':encode(old_script),
                'new_script':encode(generated_bytes if generated_bytes is not None else old_script)}
        atomic_write(journal,json.dumps(record).encode())
        try:
            if generated_bytes is not None:
                self.assert_script(level_id,expected_script_digest);atomic_write(script,generated_bytes)
            atomic_write(graph,draft_bytes);journal.unlink()
        except Exception:
            # Roll back only our own old/new payloads; never overwrite a third-party edit.
            try:
                for path,key in [(script,'script'),(graph,'graph')]:
                    current=read_optional(path)
                    if current not in [decode(record['old_'+key]),decode(record['new_'+key])]:raise ProjectError('保存期间文件发生外部修改；保留恢复记录。')
                    self.write_payload(path,decode(record['old_'+key]))
                journal.unlink()
            except Exception:pass
            raise
    def recover_level(self,level_id):
        folder=self.folder(level_id);journal=folder/'pending.json'
        if not journal.exists():return
        try:record=json.loads(journal.read_bytes())
        except (ValueError,UnicodeError) as error:raise ProjectError('蓝图提交恢复记录损坏，请先保留工程副本。') from error
        files=[(self.script_path(level_id),'script'),(self.path(level_id),'graph')]
        for path,key in files:
            if read_optional(path) not in [decode(record['old_'+key]),decode(record['new_'+key])]:raise ProjectError('未完成提交与外部修改冲突；恢复记录已保留。')
        for path,key in files:self.write_payload(path,decode(record['new_'+key]))
        journal.unlink()
    def recover_pending(self):
        base=self.project.root/'.editor/blueprints'
        if base.exists():
            reject_links(base)
            for child in base.iterdir():
                if child.is_dir():self.recover_level(child.name)
