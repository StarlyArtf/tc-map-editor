"""Resolve native completion-copy I/O without changing authoring documents.

Predecessors are alternative completed solutions, not a union of devices.
Each explicit local input/output direction is authoritative; missing
directions inherit ports, with local permanent IDs shadowing old devices.
Export materializes
only inferred I/O so the native compiler sees the same interface at runtime.
"""
import copy
from dataclasses import dataclass
from weakref import WeakKeyDictionary

from .codec import CircuitData, decode_circuit
from .host_context import describe_io
from .metadata import MetaDocument

IO_KINDS = frozenset((60, 61, 62, 63, 64, 65, 106, 40, 58, 68, 69, 70, 73, 74, 75, 77))
INPUT_KINDS = frozenset((60, 61, 62, 63, 64, 65, 106))
_edge_cache = WeakKeyDictionary()


@dataclass
class ResolvedIO:
    circuit: CircuitData
    inherited_ids: tuple = ()
    sources: tuple = ()


def _signature(circuit):
    io = describe_io(circuit)
    return tuple(sorted((p.direction, p.component_id, p.name, p.width, p.extras)
                        for p in io.inputs + io.outputs))


class IOResolver:
    def __init__(self, project, *, workspace=None, files=None, document=None):
        self.project = project
        self.files = files
        self.documents = dict(getattr(workspace, 'documents', {})) if files is None else {}
        if document is not None and files is None:
            self.documents[document.id] = document
        # Listing level titles reads every meta.txt; the editing path needs
        # only directory IDs and cached inheritance edges.
        self.ids = (sorted({key[0] for key in files}) if files is not None else
                    sorted(p.name for p in project.campaign.iterdir()
                           if p.is_dir() and (p / 'meta.txt').is_file()))
        self.parents = {identifier: [] for identifier in self.ids}
        self.cache = {}
        for identifier in self.ids:
            for target in self._targets(identifier):
                if target in self.parents and identifier not in self.parents[target]:
                    self.parents[target].append(identifier)

    def _targets(self, identifier):
        document = self.documents.get(identifier)
        raw = None
        if self.files is not None or (document is not None and 'meta.txt' in document.texts):
            raw = self._read(identifier, 'meta.txt') or b''
            stamp = ('buffer', raw)
        else:
            # Revalidate through Project.file_path before reading a changed
            # file; unchanged cached metadata needs only a cheap stat.
            path = self.project.campaign / identifier / 'meta.txt'
            stat = path.stat()
            stamp = ('disk', stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino)
        cache = _edge_cache.setdefault(self.project, {})
        previous = cache.get(identifier)
        if previous is not None and previous[0] == stamp:
            return previous[1]
        if raw is None:
            raw = self._read(identifier, 'meta.txt') or b''
        text = raw.decode('utf-8-sig')
        try:
            meta = MetaDocument.parse(text)
        except ValueError as error:
            if 'copy_solution_to_level' not in text:
                targets = ()
            else:
                raise ValueError(f'{identifier}/meta.txt 无法解析电路继承关系：{error}') from error
        else:
            targets = meta.get('copy_solution_to_level', [])
            if not isinstance(targets, list) or not all(isinstance(t, str) for t in targets):
                raise ValueError(f'{identifier} 的 copy_solution_to_level 必须是关卡 ID 列表。')
            targets = tuple(targets)
        cache[identifier] = (stamp, targets)
        return targets

    def _read(self, identifier, name):
        if self.files is not None:
            return self.files.get((identifier, name))
        document = self.documents.get(identifier)
        if document is not None and name in document.texts:
            return document.texts[name].bytes()
        path = self.project.file_path(identifier, name)
        return path.read_bytes() if path.is_file() else None

    def _circuit(self, identifier):
        document = self.documents.get(identifier)
        if document is not None:
            if document.circuit is None:
                raise ValueError(f'{identifier} 的初始电路无法解析：{document.circuit_error}')
            return document.circuit.data
        raw = self._read(identifier, 'circuit.data')
        try:
            return CircuitData() if raw is None else decode_circuit(raw)
        except ValueError as error:
            raise ValueError(f'{identifier}/circuit.data 无法解析继承端口：{error}') from error

    def resolve(self, identifier, *, circuit=None, _path=()):
        if identifier not in self.parents:
            raise ValueError(f'无法找到继承关卡：{identifier}')
        if identifier in _path:
            raise ValueError('电路继承存在循环：' + ' → '.join((*_path, identifier)))
        if circuit is None and identifier in self.cache:
            return self.cache[identifier]
        current = self._circuit(identifier) if circuit is None else circuit
        local_io = describe_io(current)
        local_directions = ({'in'} if local_io.inputs else set()) | ({'out'} if local_io.outputs else set())
        local_ids = {c.permanent_id for c in current.components}
        candidates = []
        sources = set()
        for parent in self.parents[identifier]:
            inherited = self.resolve(parent, _path=(*_path, identifier))
            sources.update((*inherited.sources, parent))
            additions = [c for c in inherited.circuit.components
                         if c.kind in IO_KINDS and c.permanent_id not in local_ids
                         and ('in' if c.kind in INPUT_KINDS else 'out') not in local_directions]
            merged = copy.deepcopy(current)
            merged.components.extend(copy.deepcopy(additions))
            try:
                signature = _signature(merged)
            except ValueError as error:
                raise ValueError(f'{identifier} 从 {parent} 继承的端口存在冲突：{error}') from error
            candidates.append((parent, merged, tuple(c.permanent_id for c in additions), signature))
        if candidates:
            if any(candidate[3] != candidates[0][3] for candidate in candidates[1:]):
                names = '、'.join(candidate[0] for candidate in candidates)
                raise ValueError(f'{identifier} 的继承来源 {names} 提供了不兼容的输入输出端口；请统一端口 ID、名称、位宽和使能类型。')
            _, effective, inherited_ids, _ = candidates[0]
        else:
            _signature(current)
            effective, inherited_ids = copy.deepcopy(current), ()
        result = ResolvedIO(effective, inherited_ids, tuple(sorted(sources)))
        if circuit is None:
            self.cache[identifier] = result
        return result


def resolve_io(project, level_id, *, circuit=None, workspace=None, files=None):
    return IOResolver(project, workspace=workspace, files=files).resolve(level_id, circuit=circuit)


def resolve_level_io(level):
    if level.circuit is None:
        raise ValueError('当前电路无法解析，不能建立脚本上下文。')
    return IOResolver(level.project, workspace=getattr(level, 'workspace', None),
                      document=level).resolve(level.id, circuit=level.circuit.data)
