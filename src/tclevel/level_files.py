"""Immediate file operations within an opened level, including its text buffers."""
from pathlib import Path
import os

from .project import ProjectError,atomic_write,validate_text_filename


FIXED_LEVEL_FILES=frozenset({'meta.txt','circuit.data','test.si','ui.txt'})


def fixed_level_file(relative):
    path=Path(relative)
    return len(path.parts)==1 and path.name.casefold() in FIXED_LEVEL_FILES


class LevelFiles:
    def __init__(self,document):self.document=document;self.project=document.project

    def _path(self,relative):return self.project.file_path(self.document.id,relative)

    def _buffers(self,path):
        return [(name,doc) for name,doc in self.document.texts.items()
                if os.path.normcase(str(doc.path))==os.path.normcase(str(path))]

    def _current(self,path):
        raw=path.read_bytes() if path.is_file() else None
        for _,doc in self._buffers(path):
            if raw!=(doc.original if doc.existed else None):
                raise ProjectError(f'{path.name} 存在外部修改，已保留磁盘文件和未保存内容，请重新打开工程后再操作。')
        return raw

    def _forget(self,path):
        for name,_ in self._buffers(path):self.document.texts.pop(name,None)

    def exists_or_pending(self,relative):
        path=self._path(relative)
        return path.exists() or any(doc.dirty for _,doc in self._buffers(path))

    @staticmethod
    def _write_new(path,raw):
        try:
            with path.open('xb') as output:
                try:output.write(raw)
                except BaseException:
                    output.close();path.unlink();raise
        except FileExistsError as error:raise ProjectError(f'文件已存在：{path.name}') from error

    def create(self,name):
        path=self._path(validate_text_filename(name))
        if any(doc.dirty for _,doc in self._buffers(path)):
            raise ProjectError(f'{name} 已有未保存内容，请先保存或使用其他文件名。')
        self._current(path);self._write_new(path,b'');self._forget(path)
        return str(path.relative_to(self.document.path))

    def validate_import(self,source):
        source=Path(source)
        if not source.is_file():raise ProjectError('请选择一个文件。')
        path=self._path(validate_text_filename(source.name))
        if source.resolve()==path.resolve():raise ProjectError('该文件已经位于当前关卡目录中。')
        raw=source.read_bytes()
        if fixed_level_file(source.name):
            name=source.name.casefold()
            if name=='circuit.data':
                from .codec import decode_circuit
                decode_circuit(raw)
                actual=path.read_bytes() if path.is_file() else None
                if actual!=self.document.circuit_original_bytes:
                    raise ProjectError('circuit.data 存在外部修改，请重新打开工程后再导入。')
            elif name=='meta.txt':
                from .metadata import MetaDocument
                MetaDocument.parse(raw.decode('utf-8-sig')).validate_fields()
            else:raw.decode('utf-8-sig')
        self._current(path)
        return raw

    def import_file(self,source,overwrite=False):
        source=Path(source)
        raw=self.validate_import(source)
        path=self._path(validate_text_filename(source.name))
        if source.resolve()==path.resolve():raise ProjectError('该文件已经位于当前关卡目录中。')
        current=self._current(path)
        if not overwrite and (path.exists() or any(doc.dirty for _,doc in self._buffers(path))):
            raise ProjectError(f'同名文件或未保存内容已存在：{source.name}')
        if current is None:self._write_new(path,raw)
        else:atomic_write(path,raw)
        self._forget(path)
        return str(path.relative_to(self.document.path))

    def rename(self,relative,new_name):
        if fixed_level_file(relative):raise ProjectError('这是关卡依赖的固定文件名，不能重命名。')
        new_name=validate_text_filename(new_name)
        path=self._path(relative);target=self._path(Path(relative).with_name(new_name)).with_name(new_name)
        target_relative=str(target.relative_to(self.document.path))
        if fixed_level_file(target_relative):raise ProjectError('不能改为关卡依赖的固定文件名。')
        raw=self._current(path);buffers=self._buffers(path)
        if raw is None and not buffers:raise ProjectError('文件不存在，请刷新列表。')
        if len([doc for _,doc in buffers if doc.dirty])>1:
            raise ProjectError('此文件有多个未保存缓冲，请先分别保留编辑内容后再重命名。')
        if str(path)==str(target):return target_relative
        if path==target:
            # Windows paths compare without case; preserve case-only renames.
            if path.exists():path.rename(target)
            else:self._write_new(target,b'')
        else:
            if target.exists() or any(doc.dirty for _,doc in self._buffers(target)):
                raise ProjectError(f'同名文件或未保存内容已存在：{new_name}')
            self._current(target)
            self._write_new(target,raw if raw is not None else b'')
            try:
                if raw is not None:path.unlink()
            except OSError:
                target.unlink();raise
        self._forget(target);self._forget(path)
        if buffers:
            text=next((doc for _,doc in buffers if doc.dirty),buffers[0][1])
            text.path=target;text.existed=True
            self.document.texts[target_relative]=text
        return target_relative

    def delete(self,relative):
        if fixed_level_file(relative):raise ProjectError('这是关卡依赖的固定文件，不能从文件菜单删除。')
        path=self._path(relative);raw=self._current(path)
        if raw is None and not self._buffers(path):raise ProjectError('文件不存在，请刷新列表。')
        if raw is not None:path.unlink()
        self._forget(path)
