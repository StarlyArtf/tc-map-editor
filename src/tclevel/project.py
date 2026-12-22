"""Independent vanilla campaign projects; all mutations stay inside the copy."""
from __future__ import annotations
from dataclasses import dataclass
from contextlib import contextmanager
from pathlib import Path
import json
import hashlib
import os
import re
import shutil
import time
import uuid


class ProjectError(ValueError):pass


def validate_id(identifier):
    if (not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}',identifier)
            or identifier.endswith('.') or identifier.split('.')[0].upper() in
            {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}):
        raise ProjectError('关卡 ID 只能包含英文、数字、下划线、连字符和点，且不能使用系统保留名称。')
    return identifier


def validate_text_filename(name):
    reserved={'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}
    if (not name or name in {'.','..'} or len(name)>200 or name.endswith((' ','.'))
            or any(c in '<>:"/\\|?*' or ord(c)<32 for c in name) or name.split('.')[0].upper() in reserved):
        raise ProjectError('请输入有效文件名，不能包含路径分隔符、特殊字符或系统保留名称。')
    return name


def within(path,root):
    path,root=Path(path).resolve(),Path(root).resolve()
    if path!=root and root not in path.parents:raise ProjectError(f'路径超出工程目录：{path}')
    return path


def reject_links(path):
    path=Path(path)
    if path.is_symlink() or path.is_junction():raise ProjectError(f'不支持链接或目录联接：{path}')
    if path.is_dir():
        for folder,dirs,files in os.walk(path,followlinks=False):
            for name in dirs+files:
                child=Path(folder)/name
                if child.is_symlink() or child.is_junction():raise ProjectError(f'不支持链接或目录联接：{child}')


def replace_when_ready(source,destination):
    # Windows can briefly retain a sharing lock after a write/copy closes.
    for attempt in range(8):
        try:os.replace(source,destination);return
        except PermissionError:
            if attempt==7:raise
            time.sleep(.025*(attempt+1))


def atomic_write(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    # On Windows tempfile.mkstemp can mistake denied creation for collisions
    # and retry millions of names. Retry actual collisions only, with a bound.
    flags=os.O_RDWR|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0)
    for attempt in range(8):
        temporary=path.parent/('.tc-write-'+uuid.uuid4().hex)
        try:fd=os.open(temporary,flags,0o600)
        except FileExistsError:continue
        except PermissionError as error:
            raise PermissionError(13,f'无法保存 {path}：没有写入权限，请选择可写的工程目录。',str(path)) from error
        else:break
    else:raise FileExistsError(f'无法在 {path.parent} 创建临时保存文件。')
    try:
        with os.fdopen(fd,'wb') as output:output.write(data);output.flush();os.fsync(output.fileno())
        replace_when_ready(temporary,path)
    finally:
        if Path(temporary).exists():Path(temporary).unlink()


@contextmanager
def import_staging(parent):
    """A permission failure is not a filename collision (Windows mkdtemp retries it)."""
    parent=Path(parent).resolve();staging=None
    for attempt in range(8):
        candidate=parent/('.tc-import-'+uuid.uuid4().hex)
        try:candidate.mkdir(mode=0o700)
        except FileExistsError:continue
        except PermissionError as error:
            raise ProjectError(f'无法在 {parent} 创建工程临时目录：没有写入权限。请选择可写文件夹作为工程父目录。') from error
        else:staging=candidate;break
    if staging is None:raise ProjectError('无法分配工程临时目录，请更换工程父目录。')
    try:yield staging
    finally:
        if staging.exists():
            if staging.parent!=parent or not staging.name.startswith('.tc-import-') or staging.is_symlink() or staging.is_junction():
                raise ProjectError('临时目录边界已改变，停止清理。')
            shutil.rmtree(staging)


def ensure_project_parent(destination):
    parent=Path(destination).resolve().parent
    try:parent.mkdir(parents=True,exist_ok=True)
    except PermissionError as error:
        raise ProjectError(f'无法创建工程父目录 {parent}：没有写入权限。请选择当前用户可写的文件夹。') from error
    except OSError as error:
        raise ProjectError(f'无法创建工程父目录 {parent}：{error}') from error
    if not parent.is_dir():raise ProjectError(f'工程父目录不是文件夹：{parent}')
    return parent


@dataclass(frozen=True)
class LevelInfo:
    id:str
    path:Path
    title:str


class Project:
    FORMAT='tc-level-project-v1'

    @classmethod
    def create_original(cls,destination,progress=None,*,source=None):
        from .game_assets import campaign_source
        source=campaign_source(source)
        return cls.create(source,destination,progress=progress,_builtin=True)

    @classmethod
    def create_blank(cls,destination,progress=None,*,source=None):
        from .compatibility import minimal_campaign_files,TEMPLATE_ID,REQUIRED_LEVELS
        destination=Path(destination).resolve()
        if destination.exists():raise ProjectError('工程目标目录已存在，请选择新的目录。')
        parent=ensure_project_parent(destination)
        config={'format':cls.FORMAT,'name':destination.name,'campaign':'campaign','source':'','version':1,
            'compatibility':{'template':TEMPLATE_ID,'required_levels':list(REQUIRED_LEVELS)}}
        from .game_assets import TEMPLATES,campaign_source
        if source is not None or not (TEMPLATES/'native_bootstrap/nand_gate/meta.txt').exists():
            source=campaign_source(source)
            if source==destination or source in destination.parents or destination in source.parents:
                raise ProjectError('工程目标不能与源目录相同或互相包含。')
            config['template_source']=str(source)
        files=minimal_campaign_files(source)
        if progress:progress(0,len(files),'创建最小原版兼容模板')
        with import_staging(parent) as staging:
            for index,(relative,data) in enumerate(files.items(),1):
                if progress:progress(index-1,len(files),relative)
                atomic_write(staging/'campaign'/relative,data)
            atomic_write(staging/'project.tclevel.json',json.dumps(config,ensure_ascii=False,indent=2).encode('utf-8'))
            if progress:progress(len(files),len(files),'完成')
            replace_when_ready(staging,destination)
        return cls.open(destination/'project.tclevel.json')

    def __init__(self,manifest,config):
        self.manifest=Path(manifest).resolve();self.root=self.manifest.parent;self.config=config
        self._localization=None
        relative=Path(config.get('campaign','campaign'))
        if relative.is_absolute() or '..' in relative.parts:raise ProjectError('工程 campaign 路径必须位于工程内部。')
        self.campaign=within(self.root/relative,self.root)
        if self.campaign==self.root:raise ProjectError('campaign 不能与工程根目录相同。')
        self.name=config.get('name',self.root.name);self.source=config.get('source','')
        if self.source:
            source=Path(self.source).resolve()
            if source in {self.campaign,self.root} or source in self.root.parents or self.root in source.parents:
                raise ProjectError('工程与原始导入目录不能相同或互相包含。')
        reject_links(self.campaign)

    @classmethod
    def create(cls,source,destination,progress=None,_builtin=False):
        source=Path(source).resolve();destination=Path(destination).resolve()
        if not (source/'main/meta.txt').is_file():raise ProjectError('请选择包含 main/meta.txt 的 campaign 根目录。')
        if source==destination or source in destination.parents or destination in source.parents:
            raise ProjectError('工程目标不能与源目录相同或互相包含。')
        if destination.exists():raise ProjectError('工程目标目录已存在，请选择新的目录。')
        reject_links(source);parent=ensure_project_parent(destination)
        config={'format':cls.FORMAT,'name':destination.name,'campaign':'campaign','source':str(source),'compiler_dir':str(source.parent),'version':1}
        ignore=None
        if _builtin:
            from .game_assets import TEMPLATES
            config['template']='vanilla-2.1.344'
            config['source']=''
            config.pop('compiler_dir',None)
            if source!=(TEMPLATES/'native_campaign').resolve():
                config['template_source']=str(source)
            allowed=set(json.loads((TEMPLATES/'campaign-files.json').read_bytes()))
            directories={part.as_posix() for name in allowed for part in Path(name).parents}
            entries=allowed|directories
            def ignore(directory,names):
                return [name for name in names
                        if (Path(directory)/name).relative_to(source).as_posix() not in entries]
        # The temporary directory is created under this checked destination parent.
        with import_staging(parent) as folder:
            staging=Path(folder).resolve()
            if staging.parent!=parent:raise ProjectError('临时目录越界。')
            total=sum(1 for p in source.rglob('*') if p.is_file() and (not _builtin or p.relative_to(source).as_posix() in allowed));copied=0
            def copy_file(a,b):
                nonlocal copied
                if progress:progress(copied,total,str(Path(a).relative_to(source)))
                result=shutil.copy2(a,b);copied+=1
                return result
            shutil.copytree(source,staging/'campaign',copy_function=copy_file,ignore=ignore)
            if progress:progress(total,total,'完成')
            (staging/'project.tclevel.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
            replace_when_ready(staging,destination)
        return cls.open(destination/'project.tclevel.json')

    @classmethod
    def open(cls,manifest):
        manifest=Path(manifest)
        if manifest.is_dir():manifest=manifest/'project.tclevel.json'
        try:config=json.loads(manifest.read_text(encoding='utf-8'))
        except (OSError,ValueError) as error:raise ProjectError(f'无法打开工程：{error}') from error
        if config.get('format')!=cls.FORMAT:raise ProjectError('不支持的工程格式。')
        project=cls(manifest,config)
        if not (project.campaign/'main/meta.txt').is_file():raise ProjectError('工程缺少 main/meta.txt。')
        from .blueprint.lifecycle import BlueprintLifecycle
        BlueprintLifecycle(project).recover()
        return project

    def levels(self):
        result=[]
        for directory in sorted(self.campaign.iterdir(),key=lambda p:(p.name!='main',p.name)):
            if directory.is_dir() and (directory/'meta.txt').is_file():
                text=(directory/'meta.txt').read_text(encoding='utf-8-sig')
                match=re.search(r'^title\s*=\s*(.*)',text,re.M)
                title=directory.name
                if match:
                    quoted=re.search(r'[`"]([^`"]*)[`"]',match[1])
                    if quoted:title=quoted[1]
                result.append(LevelInfo(directory.name,directory,title))
        return result

    def level_path(self,identifier,must_exist=True):
        validate_id(identifier);path=within(self.campaign/identifier,self.campaign)
        if path==self.campaign:raise ProjectError('无效关卡路径。')
        if must_exist and not (path/'meta.txt').is_file():raise ProjectError(f'关卡不存在：{identifier}')
        reject_links(path)
        return path

    def file_path(self,identifier,relative):
        relative=Path(relative)
        if relative.is_absolute() or '..' in relative.parts:raise ProjectError('文件路径必须位于当前关卡中。')
        root=self.level_path(identifier);path=within(root/relative,root)
        if path==root:raise ProjectError('文件路径不能是关卡目录。')
        current=root
        for part in relative.parts:
            current=current/part
            if current.is_symlink() or current.is_junction():raise ProjectError('不能通过链接写入文件。')
        return path

    def resource_file_path(self,folder,relative):
        relative=Path(relative)
        if relative.is_absolute() or '..' in relative.parts:raise ProjectError('资源文件路径必须位于共享目录内。')
        root=within(self.campaign/folder,self.campaign)
        if root==self.campaign:raise ProjectError('资源文件必须位于 campaign 子目录内。')
        reject_links(root)
        path=within(root/relative,root)
        if path==root:raise ProjectError('请选择资源目录中的文件。')
        reject_links(path.parent);reject_links(path)
        return path
    def read_file(self,identifier,relative):return self.file_path(identifier,relative).read_bytes()
    def write_file(self,identifier,relative,data):atomic_write(self.file_path(identifier,relative),data)
    @property
    def localization(self):
        if self._localization is None:
            from .localization import LocalizationRegistry
            self._localization=LocalizationRegistry(self)
        return self._localization

    def create_text_file(self,identifier,name):
        path=self.file_path(identifier,validate_text_filename(name))
        try:
            with path.open('xb'):pass
        except FileExistsError as error:raise ProjectError(f'文件已存在：{name}') from error
        return path

    def create_level(self,identifier,title,kind='combinational'):
        from .metadata import format_value
        path=self.level_path(identifier,False)
        if path.exists():raise ProjectError('关卡 ID 已存在。')
        if kind not in {'combinational','sequential','architecture','misc','foundry','isa_test'}:raise ProjectError('无效关卡类型。')
        path.mkdir()
        # Establish meta before calling methods which require a recognized level.
        localized_title=self.localization.localize(f'{identifier}/meta.txt:title',title)
        menu_defaults='modify_component_budget = []\n'
        atomic_write(path/'meta.txt',f'kind = {kind}\nsize = 64\nbackground = 5\ntitle = {format_value(localized_title)}\n{menu_defaults}'.encode('utf-8'))
        # Empty native v16: 64 zero bytes (header, empty components and wires), raw Snappy.
        atomic_write(path/'circuit.data',b'\x10\x40\xf0\x3f'+b'\0'*64)
        atomic_write(path/'test.si',b'def get_input(cycle: Int) Input {\n    return Input {}\n}\n\ndef check_output(cycle: Int, input: Input, output: Output) TestResult {\n    return pass\n}\n')
        return path

    def _blueprint_edit(self,operation,identifier,new_id=None,recovery_token=None):
        from .blueprint.lifecycle import BlueprintLifecycle
        return BlueprintLifecycle(self).prepare(operation,identifier,new_id,recovery_token)

    def copy_level(self,identifier,new_id):
        source=self.level_path(identifier);destination=self.level_path(new_id,False)
        if destination.exists():raise ProjectError('关卡 ID 已存在。')
        edit=self._blueprint_edit('copy',identifier,new_id);edit.apply()
        try:edit.copy_native(source,destination)
        except Exception:
            edit.rollback();raise
        edit.complete();return destination

    def rename_level(self,identifier,new_id,references=(),confirmed=False):
        if identifier.casefold()=='main':raise ProjectError('不能重命名 main。')
        self.check_compatibility_id(identifier)
        source=self.level_path(identifier);destination=self.level_path(new_id,False)
        if destination.exists():raise ProjectError('关卡 ID 已存在。')
        if references and not confirmed:raise ProjectError('该关卡存在引用，请确认影响后再重命名。')
        edit=self._blueprint_edit('rename',identifier,new_id);edit.apply()
        try:source.rename(destination)
        except Exception:edit.rollback();raise
        edit.complete();return destination

    def delete_level(self,identifier,references=(),confirmed=False):
        if identifier.casefold()=='main':raise ProjectError('不能删除 main。')
        self.check_compatibility_id(identifier)
        source=self.level_path(identifier)
        if not confirmed:raise ProjectError('删除关卡需要确认；该关卡可能存在引用。')
        token=uuid.uuid4().hex;recovery=within(self.root/'.editor/recovery'/token,self.root)
        reject_links(recovery.parent);recovery.mkdir(parents=True)
        atomic_write(recovery/'record.json',json.dumps({'id':identifier,'references':list(references)},ensure_ascii=False).encode('utf-8'))
        destination=within(recovery/'level',self.root)
        edit=self._blueprint_edit('delete',identifier,recovery_token=token);edit.apply()
        try:shutil.move(str(source),str(destination))
        except Exception:edit.rollback();raise
        edit.complete();return recovery

    def check_compatibility_id(self,identifier):
        config=self.config.get('compatibility',{})
        if isinstance(config,dict) and identifier.casefold() in {name.casefold() for name in config.get('required_levels',[])}:
            raise ProjectError(f'{identifier} 是原版兼容入口，需保留目录 ID；可以修改标题、电路和脚本。')

    def restore_level(self,token):
        if not re.fullmatch(r'[a-f0-9]{32}',token):raise ProjectError('无效恢复记录。')
        recovery=within(self.root/'.editor/recovery'/token,self.root);reject_links(recovery)
        record=json.loads((recovery/'record.json').read_text(encoding='utf-8'));target=self.level_path(record['id'],False)
        if target.exists():raise ProjectError('原关卡 ID 已被占用。')
        backups=[]
        for relative,expected in record.get('reference_after',{}).items():
            parts=Path(relative).parts
            file=self.file_path(parts[0],Path(*parts[1:]))
            current=file.read_bytes()
            if hashlib.sha256(current).hexdigest()!=expected:
                raise ProjectError('引用文件在删除后已有其他修改，不能自动恢复，请先备份并手动合并。')
            backup=within(recovery/'references'/relative,self.root)
            backups.append((file,backup.read_bytes(),current))
        source=within(recovery/'level',self.root)
        edit=self._blueprint_edit('restore',record['id'],recovery_token=token);edit.apply()
        written=[]
        try:
            for file,data,current in backups:
                atomic_write(file,data)
                written.append((file,current))
            source.rename(target)
        except Exception:
            try:
                for file,current in reversed(written):atomic_write(file,current)
            finally:edit.rollback()
            raise
        edit.complete();return target

    def save_config(self):
        self.config['name']=self.name
        atomic_write(self.manifest,json.dumps(self.config,ensure_ascii=False,indent=2).encode('utf-8'))


class SessionStore:
    def __init__(self,path):self.path=Path(path)
    def save(self,manifest,**state):
        state['session_version']=3
        state.update(manifest=str(Path(manifest).resolve()))
        atomic_write(self.path,json.dumps(state,ensure_ascii=False,indent=2).encode('utf-8'))
    def load(self):
        if not self.path.exists():return {'status':'empty'}
        try:
            state=json.loads(self.path.read_text(encoding='utf-8'))
            state['status']='ready' if Path(state['manifest']).is_file() else 'missing'
            return state
        except (OSError,ValueError,KeyError,TypeError) as error:return {'status':'invalid','error':str(error)}
