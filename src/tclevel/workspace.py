"""Per-level native file buffers. Switching views never discards edits."""
from dataclasses import dataclass
import copy
import os
from pathlib import Path
from .codec import CircuitData,decode_circuit,encode_circuit
from .circuit import CircuitDocument
from .metadata import MetaDocument,ParseError
from .project import ProjectError,atomic_write
import json


class TextDocument:
    def __init__(self,path,data=b''):
        self.path=Path(path);self.original=data;self.existed=self.path.is_file();self.bom=data.startswith(b'\xef\xbb\xbf')
        self.text=data.decode('utf-8-sig');self.newline='\r\n' if '\r\n' in self.text else '\n'
        self.history=[];self.future=[];self.readonly_check=None;self.history_effects=[];self.future_effects=[]
    @property
    def dirty(self):return self.bytes()!=self.original
    def bytes(self):return (b'\xef\xbb\xbf' if self.bom else b'')+self.text.encode('utf-8')
    def set_text(self,text,side_effect=None):
        if self.readonly_check and self.readonly_check():raise ProjectError('此脚本由蓝图生成，请在蓝图中编辑或先转为手写。')
        text=text.replace('\r\n','\n').replace('\n',self.newline)
        if text!=self.text:
            if side_effect:side_effect.apply()
            self.history.append(self.text);self.history_effects.append(side_effect);self.future.clear();self.future_effects.clear();self.text=text
    def undo(self):
        if self.readonly_check and self.readonly_check():return
        if self.history:
            effect=self.history_effects[-1] if self.history_effects else None
            if effect:effect.undo()
            self.future.append(self.text);self.future_effects.append(self.history_effects.pop() if self.history_effects else None);self.text=self.history.pop()
    def redo(self):
        if self.readonly_check and self.readonly_check():return
        if self.future:
            effect=self.future_effects[-1] if self.future_effects else None
            if effect:effect.redo()
            self.history.append(self.text);self.history_effects.append(self.future_effects.pop() if self.future_effects else None);self.text=self.future.pop()
    def mark_saved(self):self.original=self.bytes();self.existed=True


class LevelDocument:
    def __init__(self,project,identifier):
        self.project=project;self.id=identifier;self.path=project.level_path(identifier);self.texts={};self._logic=None;self._unified_logic=None
        self.circuit_error=None
        file=self.path/'circuit.data'
        self.circuit_original_bytes=file.read_bytes() if file.exists() else None
        try:self.circuit=CircuitDocument(decode_circuit(file.read_bytes()) if file.exists() else CircuitData())
        except ValueError as error:self.circuit=None;self.circuit_error=str(error)
        self.metadata_error=None;self.metadata=None;self.refresh_metadata()
    def text_document(self,relative):
        relative=str(Path(relative))
        if relative not in self.texts:
            file=self.project.file_path(self.id,relative)
            for document in self.texts.values():
                if os.path.normcase(str(document.path))==os.path.normcase(str(file)):return document
            self.texts[relative]=TextDocument(file,file.read_bytes() if file.exists() else b'')
        return self.texts[relative]
    @property
    def logic(self):
        if self._logic is None:
            from .blueprint.document import LogicDocument
            self._logic=LogicDocument(self)
        return self._logic
    @property
    def unified_logic(self):
        if self._unified_logic is None:
            from .logic_document import UnifiedLogicDocument
            self._unified_logic=UnifiedLogicDocument(self)
        return self._unified_logic
    def refresh_metadata(self):
        try:self.metadata=MetaDocument.parse(self.text_document('meta.txt').text);self.metadata.validate_fields();self.metadata_error=None
        except ParseError as error:self.metadata_error=error
        if self.circuit:self.circuit.port_conversion_enabled=bool(not self.metadata_error and self.metadata and self.metadata.get('copy_solution_to_foundry'))
    def apply_ui_text(self,text,reference_change=None,trusted_visual=False):
        from .logic_references import raw_changes,UnifiedReferencePatch,CompoundPatch
        from .ui_layout import UILayoutDocument
        before_ui=self.text_document('ui.txt').text
        try:UILayoutDocument.parse(before_ui);self._last_valid_ui=before_ui
        except ValueError:before_ui=getattr(self,'_last_valid_ui',self.text_document('ui.txt').original.decode('utf-8-sig'))
        changes=[reference_change] if reference_change else [] if trusted_visual else raw_changes(before_ui,text)
        patches=[]
        if self._unified_logic and changes:patches.append(UnifiedReferencePatch(self._unified_logic,changes,(self.text_document('ui.txt'),self.text_document('ui.txt').text,text)))
        if self.logic.blueprint and not self.logic.readonly_reason:
            from .blueprint.references import rewrite_ui_references
            for change in changes:patches.append(rewrite_ui_references(self.logic.blueprint,change,self.logic.history))
        self.text_document('ui.txt').set_text(text,side_effect=CompoundPatch(patches) if patches else None)
    @property
    def title(self):return self.metadata.get('title',self.id) if self.metadata and not self.metadata_error else self.id
    @property
    def dirty(self):return bool(self.circuit and self.circuit.dirty) or any(doc.dirty for doc in self.texts.values()) or bool(self._logic and self._logic.dirty) or bool(self._unified_logic and self._unified_logic.dirty)
    def set_metadata(self,key,value):
        if self.metadata_error:raise ProjectError('meta.txt 存在解析错误，请先在源码中修正。')
        self.metadata.set(key,value);self.text_document('meta.txt').set_text(self.metadata.render())
        if self.circuit:self.circuit.port_conversion_enabled=bool(self.metadata.get('copy_solution_to_foundry'))
    def retire_legacy_logic(self):
        legacy=self.logic
        if legacy.mode!='blueprint':return
        from .blueprint.model import dump_blueprint
        from .blueprint.storage import read_optional,script_digest
        raw=dump_blueprint(legacy.blueprint)
        backup=legacy.store.folder(self.id)/('legacy-'+script_digest(raw)+'.json')
        if not backup.exists():atomic_write(backup,raw)
        disk=read_optional(legacy.store.script_path(self.id))
        if disk is not None:legacy.store.backup_source(self.id,disk)
        legacy.store.backup_source(self.id,self.text_document('test.si').bytes())
        legacy.blueprint.mode='handwritten';legacy.pending_backup=None
        legacy._expected_digest=script_digest(disk)

    def check_save_conflicts(self):
        """Check every pending write before saving any part of this level."""
        if self._unified_logic and self._unified_logic.check_external_conflict():raise ProjectError(self._unified_logic.conflict_reason)
        pending=[(relative,doc.original if doc.existed else None) for relative,doc in self.texts.items() if doc.dirty]
        if self.circuit and self.circuit.dirty:pending.append(('circuit.data',self.circuit_original_bytes))
        for relative,original in pending:
            path=self.project.file_path(self.id,relative)
            current=path.read_bytes() if path.is_file() else None
            if current!=original:raise ProjectError(f'{self.id}/{relative} 存在外部修改冲突，已保留磁盘文件和未保存内容。请先备份当前编辑内容，再重新打开工程载入外部版本。')

    def prepare_save(self):
        self.refresh_metadata()
        if self.circuit and not self.metadata_error:self.circuit.normalize_foundry_ports()

    def save(self):
        self.prepare_save()
        self.check_save_conflicts()
        source=self.texts.get('test.si')
        if self._unified_logic or (source and source.dirty):self.retire_legacy_logic()
        if self._logic:self._logic.save()
        if self.circuit and self.circuit.dirty:
            self.project.write_file(self.id,'circuit.data',encode_circuit(self.circuit.data));self.circuit_original_bytes=self.project.read_file(self.id,'circuit.data');self.circuit.mark_saved()
        for relative,doc in self.texts.items():
            if doc.dirty:self.project.write_file(self.id,relative,doc.bytes());doc.mark_saved()
        if self._unified_logic:self._unified_logic.save_cache()
    def files(self):return sorted(str(p.relative_to(self.path)) for p in self.path.rglob('*') if p.is_file())


class Workspace:
    def __init__(self,project):
        self.project=project;self.documents={};self.shared_documents={};self.views={}
        file=project.root/'.editor/views.json'
        if file.is_file():
            try:self.views=json.loads(file.read_text(encoding='utf-8'))
            except (ValueError,OSError):pass
    def document(self,identifier):
        if identifier not in self.documents:
            self.documents[identifier]=LevelDocument(self.project,identifier)
            self.documents[identifier].workspace=self
        return self.documents[identifier]
    def shared_document(self,folder):
        from .shared_resources import SharedFolderDocument,SharedProjectPaths
        paths=SharedProjectPaths(self.project,folder)
        if (paths.path/'meta.txt').is_file() and paths.path.parent==self.project.campaign:
            return self.document(paths.path.name)
        folder=paths.path.relative_to(self.project.campaign).as_posix()
        if folder not in self.shared_documents:self.shared_documents[folder]=SharedFolderDocument(self,folder)
        return self.shared_documents[folder]
    @property
    def dirty(self):return any(doc.dirty for doc in (*self.documents.values(),*self.shared_documents.values()))
    def save_all(self):
        documents=[*self.documents.values(),*self.shared_documents.values()]
        # Automatic port conversion can create a new circuit write even for a
        # previously clean board. Include all such writes in conflict preflight.
        for doc in documents:
            prepare=getattr(doc,'prepare_save',None)
            if prepare:prepare()
        for doc in documents:doc.check_save_conflicts()
        for doc in documents:doc.save()
        self.save_views()
    def save_views(self):
        file=self.project.root/'.editor/views.json'
        from .project import within,reject_links
        file=within(file,self.project.root);reject_links(file.parent)
        atomic_write(file,json.dumps(self.views,ensure_ascii=False,indent=2).encode('utf-8'))
