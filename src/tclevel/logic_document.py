"""Automatic text/graph synchronization for a level's Simplex logic."""
import copy
import hashlib

from .logic_graph import graph_to_program,program_to_graph,PARSER_VERSION
from .logic_storage import LogicGraphStore
from .project import ProjectError
from .simplex_printer import print_simplex
from .simplex_syntax import parse_simplex,ParseResult


def _digest(data):return hashlib.sha256(data).hexdigest()


def _semantic(value):
    if value is None:return None
    if hasattr(value,'statements'):
        return ('program',tuple(_semantic(node) for node in value.statements))
    if value.kind=='group':return _semantic(value.children[0])
    fields={key:field for key,field in value.fields.items()}
    return (value.kind,fields,tuple(_semantic(node) for node in value.children),tuple(value.roles))


class UnifiedLogicDocument:
    """Own the source, syntax graph and synchronization state for one level."""
    def __init__(self,level):
        self.level=level
        self.source_document=level.text_document('test.si')
        level.retire_legacy_logic()
        self.store=LogicGraphStore(level.project)
        self._baseline=self.source_document.original
        self._synced_source=None;self._synced_comments=()
        self._cached=None
        self._saved_cache_source=None;self._saved_cache_stamp=None
        try:self._cached=self.store.load(level.id)
        except (ValueError,UnicodeError,OSError):self._cached=None
        self.graph=self._cached
        self.program=None
        self.parse_status='stale'
        self.compile_status='unchecked'
        self.conflict_reason=None
        self.layout_dirty=False
        self.last_diagnostics=[]
        self.past=[];self.future=[]
        self.refresh_from_text()
        if self.graph is not None and self.graph is self._cached and self.parse_status=='current':
            self._saved_cache_source=self.serialize_source();self._saved_cache_stamp=self._cache_stamp()

    @property
    def source_text(self):return self.source_document.text

    @property
    def can_edit_graph(self):
        return self.parse_status=='current' and not self.check_external_conflict()

    @property
    def dirty(self):return self.source_document.dirty or self.layout_dirty

    def refresh_from_text(self):
        if self._synced_source==self.source_text and self.parse_status=='current':
            return ParseResult(self.program,self.last_diagnostics,[])
        previous_source=self._synced_source
        if previous_source is not None and previous_source!=self.source_text:
            self.past.append(('编辑 Simplex',copy.deepcopy(self.graph),previous_source));self.future.clear()
        self._synced_source=self.source_text
        result=parse_simplex(self.source_text)
        self.last_diagnostics=list(result.diagnostics)
        if result.program is None or any(item.severity=='error' for item in result.diagnostics):
            self.parse_status='stale';return result
        comments=tuple(token.text for token in result.tokens if token.kind=='COMMENT')
        unchanged=self.program is not None and self._synced_comments==comments and _semantic(self.program)==_semantic(result.program)
        self._synced_comments=comments
        self.program=result.program
        if not unchanged and not (previous_source is None and self._cache_matches_source(result.program)):
            previous=self.graph or self._cached
            self.graph=program_to_graph(result.program,previous=previous)
            if previous:
                from .logic_authoring import children
                from .logic_graph import GraphSection
                for section in previous.sections:
                    reachable=set()
                    def visit(nid):
                        if nid in reachable:return
                        reachable.add(nid)
                        for edge in children(section,nid):visit(edge.target)
                    for root in section.root_links:visit(root.target)
                    drafts=set(section.nodes)-reachable
                    if not drafts:continue
                    target=next((s for s in self.graph.sections if s.id==section.id),None)
                    if target is None:
                        target=GraphSection(section.id,'草稿 · '+section.title,None,top_index=len(self.graph.sections));self.graph.sections.append(target)
                    target.nodes.update({nid:copy.deepcopy(section.nodes[nid]) for nid in drafts})
                    existing_edges={e.id for e in target.edges}
                    target.edges.extend(copy.deepcopy(e) for e in section.edges if e.id not in existing_edges and e.source in drafts and e.target in target.nodes)
        self._synced_source=self.source_text
        self.parse_status='current'
        self.compile_status='unchecked'
        return result

    def _cache_matches_source(self,program):
        if not self._cached or self._cached.parser_version!=PARSER_VERSION or self._cached.source_digest!=_digest(self.serialize_source()):return False
        try:
            cached_program=graph_to_program(self._cached)
            comments=tuple(t.text for t in parse_simplex(print_simplex(cached_program)).tokens if t.kind=='COMMENT')
            return comments==self._synced_comments and _semantic(cached_program)==_semantic(program)
        except (ValueError,KeyError,RecursionError):return False

    def check_external_conflict(self):
        path=self.level.project.file_path(self.level.id,'test.si')
        current=path.read_bytes() if path.is_file() else b''
        conflict=current!=self._baseline
        self.conflict_reason='test.si 已被其他程序修改；请重新载入或明确保留当前版本。' if conflict else None
        return conflict

    def apply_graph_edit(self,label,mutation):
        if self._synced_source!=self.source_text:self.refresh_from_text()
        if self.graph is None or self.parse_status!='current':raise ProjectError('当前文本无法形成有效蓝图，不能从图中覆盖源码。')
        if self.check_external_conflict():raise ProjectError(self.conflict_reason)
        before_graph=copy.deepcopy(self.graph);before_text=self.source_text
        before=_semantic(graph_to_program(self.graph))
        try:
            mutation(self.graph)
            from .logic_authoring import validate_graph,synchronize_metadata
            synchronize_metadata(self.graph)
            validate_graph(self.graph)
            from .logic_validation import validate_semantics
            validate_semantics(self.graph)
            after_program=graph_to_program(self.graph)
            after=_semantic(after_program)
            generated=before_text if after==before else print_simplex(after_program)
            validation=parse_simplex(generated)
            if validation.program is None or any(item.severity=='error' for item in validation.diagnostics):
                message=validation.diagnostics[0].message if validation.diagnostics else '生成的 Simplex 无效。'
                raise ProjectError('蓝图修改不会产生有效 Simplex：'+message)
            if after!=before and _semantic(validation.program)!=after:raise ProjectError('生成的 Simplex 与蓝图含义不一致，修改已回滚。')
        except Exception:
            self.graph=before_graph
            raise
        if self.graph.dump_bytes()==before_graph.dump_bytes():return False
        self.past.append((label,before_graph,before_text));self.future.clear()
        self.source_document.set_text(generated)
        self.program=after_program
        self._synced_source=self.source_text
        self._synced_comments=tuple(token.text for token in validation.tokens if token.kind=='COMMENT')
        self.layout_dirty=True
        self.parse_status='current'
        self.compile_status='unchecked'
        self.last_diagnostics=[]
        return True

    def mark_layout_changed(self):self.layout_dirty=True

    def undo(self):
        if self._synced_source!=self.source_text:self.refresh_from_text()
        if not self.past or self.check_external_conflict():return False
        label,previous_graph,previous_text,*effects=self.past[-1]
        if effects:effects[0].undo()
        self.past.pop();self.future.append((label,copy.deepcopy(self.graph),self.source_text,*effects))
        self.graph=previous_graph;self.source_document.set_text(previous_text);self.program=graph_to_program(self.graph) if self.graph else None
        self._synced_source=self.source_text
        result=parse_simplex(self.source_text);self.last_diagnostics=list(result.diagnostics);self._synced_comments=tuple(token.text for token in result.tokens if token.kind=='COMMENT')
        self.parse_status='current' if result.program and not result.diagnostics else 'stale';self.compile_status='unchecked';self.layout_dirty=True;return True

    def redo(self):
        if self._synced_source!=self.source_text:self.refresh_from_text()
        if not self.future or self.check_external_conflict():return False
        label,next_graph,next_text,*effects=self.future[-1]
        if effects:effects[0].redo()
        self.future.pop();self.past.append((label,copy.deepcopy(self.graph),self.source_text,*effects))
        self.graph=next_graph;self.source_document.set_text(next_text);self.program=graph_to_program(self.graph) if self.graph else None
        self._synced_source=self.source_text
        result=parse_simplex(self.source_text);self.last_diagnostics=list(result.diagnostics);self._synced_comments=tuple(token.text for token in result.tokens if token.kind=='COMMENT')
        self.parse_status='current' if result.program and not result.diagnostics else 'stale';self.compile_status='unchecked';self.layout_dirty=True;return True

    def serialize_source(self):
        return self.source_document.bytes()

    def _cache_stamp(self):
        try:info=self.store.path(self.level.id).stat()
        except FileNotFoundError:return None
        return info.st_ino,info.st_mtime_ns,info.st_ctime_ns,info.st_size

    def save_cache(self):
        self.refresh_from_text()
        source=self.serialize_source()
        if self.graph is None:
            self._baseline=source;self.layout_dirty=False;return
        if (source==self._saved_cache_source and not self.layout_dirty and self._saved_cache_stamp is not None
                and self._saved_cache_stamp==self._cache_stamp()):
            self._baseline=source;return
        if self.parse_status=='current':self.graph.source_digest=_digest(source)
        self.store.save(self.level.id,self.graph)
        self._saved_cache_source=source;self._saved_cache_stamp=self._cache_stamp()
        self._baseline=source
        self.layout_dirty=False
