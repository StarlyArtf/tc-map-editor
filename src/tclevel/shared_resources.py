"""Editable project-local shared folders, including folders without meta.txt."""
from pathlib import Path
import os

from .project import ProjectError, within, reject_links, atomic_write
from .workspace import TextDocument


def folder_key(name):
    return os.path.normcase(os.path.normpath(str(name)))


def shared_folder_choices(project,workspace=None):
    """Existing campaign folders and pending references, never external links."""
    from .metadata import MetaDocument
    root=project.campaign;names={}
    def add(name):
        if not isinstance(name,str) or not name:return
        try:
            path=within(root/name,root)
            if path==root:return
            reject_links(path)
            relative=path.relative_to(root).as_posix()
            names.setdefault(folder_key(relative),relative)
        except (ValueError,OSError):pass
    for current,directories,_ in os.walk(root,followlinks=False):
        allowed=[]
        for name in directories:
            path=Path(current)/name
            if name.startswith('.') or path.is_symlink() or path.is_junction():continue
            allowed.append(name);add(path.relative_to(root).as_posix())
        directories[:]=allowed
    documents=getattr(workspace,'documents',{})
    for path in root.iterdir():
        if not path.is_dir() or path.is_symlink() or path.is_junction() or not (path/'meta.txt').is_file():continue
        try:
            doc=documents.get(path.name)
            meta_path=project.resource_file_path(path.name,'meta.txt')
            source=doc.text_document('meta.txt').text if doc else meta_path.read_text(encoding='utf-8-sig')
            add(MetaDocument.parse(source).get('shared_data_folder',''))
        except (ValueError,OSError):pass
    for name in getattr(workspace,'shared_documents',{}):add(name)
    return sorted(names.values(),key=lambda name:(name.casefold(),name))


class SharedProjectPaths:
    def __init__(self, project, folder):
        self.native = project
        self.folder = folder
        self.path = within(project.campaign / folder, project.campaign)
        if self.path == project.campaign:
            raise ProjectError('请选择 campaign 内的共享子目录。')
        reject_links(self.path)

    def __getattr__(self, name):
        return getattr(self.native, name)

    def file_path(self, identifier, relative):
        if identifier != self.folder:
            raise ProjectError('共享文件目录不匹配。')
        return self.native.resource_file_path(self.folder,relative)


class SharedFolderDocument:
    def __init__(self, workspace, folder):
        self.workspace = workspace
        self.id = folder
        self.project = SharedProjectPaths(workspace.project, folder)
        self.path = self.project.path
        self.texts = {}
        self.metadata_error = None

    def files(self):
        return sorted(p.relative_to(self.path).as_posix()
                      for p in self.path.rglob('*') if p.is_file()) if self.path.is_dir() else []

    def text_document(self, relative):
        path = self.project.file_path(self.id, relative)
        key = path.relative_to(self.path).as_posix()
        if key not in self.texts:
            self.texts[key] = TextDocument(path, path.read_bytes() if path.is_file() else b'')
        return self.texts[key]

    def apply_ui_text(self, text):
        self.text_document('ui.txt').set_text(text)

    def refresh_metadata(self):
        from .metadata import MetaDocument
        try:
            self.metadata = MetaDocument.parse(self.text_document('meta.txt').text)
            self.metadata_error = None
        except ValueError as error:
            self.metadata_error = error

    @property
    def dirty(self):
        return any(document.dirty for document in self.texts.values())

    def check_save_conflicts(self):
        for relative, document in self.texts.items():
            if not document.dirty:
                continue
            path = self.project.file_path(self.id, relative)
            current = path.read_bytes() if path.is_file() else None
            expected = document.original if document.existed else None
            if current != expected:
                raise ProjectError(f'共享文件 {self.id}/{relative} 存在外部修改冲突；磁盘文件和未保存内容均已保留。')

    def save(self):
        self.check_save_conflicts()
        for relative, document in self.texts.items():
            if document.dirty:
                atomic_write(self.project.file_path(self.id, relative), document.bytes())
                document.mark_saved()
