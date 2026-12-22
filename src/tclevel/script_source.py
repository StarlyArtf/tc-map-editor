"""Locate local or shared native scripts without creating placeholder files."""
from dataclasses import dataclass
from pathlib import Path
import os

from .metadata import MetaDocument
from .project import within, reject_links,ProjectError


def campaign_file_key(folder,name):
    path=Path(folder)/name
    if path.is_absolute() or path.drive:raise ProjectError('共享文件路径必须位于 campaign 内。')
    normalized=Path(os.path.normpath(str(path)))
    parts=normalized.parts
    if not parts or parts[0]=='..' or len(parts)<2:raise ProjectError('共享文件路径超出 campaign 或不是文件。')
    return parts[0],'/'.join(parts[1:])


@dataclass(frozen=True)
class ScriptSource:
    source: str
    origin: str
    shared: bool = False


def resolve_script(project, level_id, source=None, *, file='test.si',
                   workspace=None, files=None, document=None):
    documents = dict(getattr(workspace, 'documents', {})) if files is None else {}
    if files is None:documents.update(getattr(workspace, 'shared_documents', {}))
    if document is not None and files is None:
        documents[document.id] = document
    documents={os.path.normcase(os.path.normpath(name)):doc for name,doc in documents.items()}
    snapshot_files = ({os.path.normcase(os.path.normpath('/'.join(key))): value
                       for key,value in files.items()} if files is not None else None)

    def read(folder, name):
        if files is not None:
            key=campaign_file_key(folder,name)
            return snapshot_files.get(os.path.normcase(os.path.normpath('/'.join(key))))
        current = documents.get(os.path.normcase(os.path.normpath(folder)))
        if current is not None and name in current.texts:
            text = current.texts[name]
            # Opening a missing test.si must not turn it into an empty override.
            if text.existed or text.dirty:
                return text.bytes()
        path = within(project.campaign / folder / name, project.campaign)
        reject_links(path.parent)
        reject_links(path)
        return path.read_bytes() if path.is_file() else None

    local = read(level_id, file)
    if source is not None and (source != '' or local is not None):
        return ScriptSource(source, f'{level_id}/{file}')
    if local is not None:
        return ScriptSource(local.decode('utf-8-sig'), f'{level_id}/{file}')
    if file != 'test.si':
        return ScriptSource(source or '', f'{level_id}/{file}')

    folder = level_id
    visited = []
    while True:
        folder=Path(os.path.normpath(folder)).as_posix()
        if os.path.normcase(folder) in {os.path.normcase(item) for item in visited}:
            raise ValueError('共享脚本存在循环：' + ' → '.join((*visited, folder)))
        visited.append(folder)
        if folder != level_id:
            raw = read(folder, file)
            if raw is not None:
                return ScriptSource(raw.decode('utf-8-sig'), f'{folder}/{file}', True)
        raw_meta = read(folder, 'meta.txt')
        meta = MetaDocument.parse(raw_meta.decode('utf-8-sig')) if raw_meta is not None else None
        shared = meta.get('shared_data_folder', '') if meta is not None else ''
        if not shared:
            if len(visited) > 1:
                raise ValueError(f'{level_id} 的共享来源 {folder} 没有可用的 {file}。')
            return ScriptSource(source or '', f'{level_id}/{file}')
        if not isinstance(shared, str):
            raise ValueError(f'{folder} 的 shared_data_folder 必须是目录名称。')
        folder = shared


def script_for_level(level, source=None, *, file='test.si'):
    return resolve_script(level.project, level.id, source, file=file,
                          workspace=getattr(level, 'workspace', None), document=level)
