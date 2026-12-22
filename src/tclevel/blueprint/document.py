"""Per-level ownership of editable graphs, generated code and source conflicts."""
import copy
from ..project import ProjectError
from ..ui_layout import UILayoutDocument
from .model import BlueprintDocument,UnsupportedBlueprint,dump_blueprint,semantic_fingerprint,GenerationResult,BlueprintDiagnostic
from .history import BlueprintHistory
from .storage import BlueprintStore,read_optional,script_digest
from .context import build_blueprint_context
from .compiler import compile_blueprint
from ..inherited_io import resolve_level_io

class LogicDocument:
    def __init__(self,level):
        self.level=level;self.store=BlueprintStore(level.project);self.readonly_reason=None;self.pending_backup=None;self.generated=None;self._status='stale'
        try:self.blueprint=self.store.load(level.id)
        except (ValueError,UnicodeError) as error:
            raw=self.store.path(level.id).read_bytes();self.blueprint=UnsupportedBlueprint(raw,str(error))
        if isinstance(self.blueprint,UnsupportedBlueprint):self.readonly_reason=self.blueprint.reason
        self._saved=dump_blueprint(self.blueprint) if self.blueprint else None
        self._expected_digest=self.blueprint.generation.get('script_digest') if isinstance(self.blueprint,BlueprintDocument) and self.mode=='blueprint' else script_digest(read_optional(self.store.script_path(level.id)))
        self.history=BlueprintHistory(self.blueprint) if isinstance(self.blueprint,BlueprintDocument) else None
    @property
    def mode(self):return self.blueprint.mode if isinstance(self.blueprint,BlueprintDocument) else 'handwritten'
    @property
    def dirty(self):return bool(isinstance(self.blueprint,BlueprintDocument) and dump_blueprint(self.blueprint)!=self._saved)
    @property
    def generation_status(self):return self._status
    def context(self):
        if self.level.circuit is None:raise ProjectError('电路无法解析，不能建立蓝图上下文。')
        ui=UILayoutDocument.parse(self.level.text_document('ui.txt').text)
        return build_blueprint_context(self.level.id,resolve_level_io(self.level).circuit,ui)
    def enable_blueprint(self,template,confirmed=False):
        if self.readonly_reason:raise ProjectError(self.readonly_reason)
        source=self.level.text_document('test.si')
        if source.dirty:raise ProjectError('test.si 有未保存修改；请先保存或保留副本，再切换来源。')
        if source.bytes() and not confirmed:raise ProjectError('启用蓝图会接管 test.si，请先确认保留原脚本备份。')
        actual=read_optional(self.store.script_path(self.level.id))
        if actual!=source.original:raise ProjectError('test.si 存在外部修改冲突；不能接管过期的源码缓冲。')
        self.pending_backup=actual;self._expected_digest=script_digest(actual)
        self.blueprint=copy.deepcopy(template);self.blueprint.mode='blueprint';self.history=BlueprintHistory(self.blueprint);self._status='stale'
    def generate(self,context):
        if self.readonly_reason or not isinstance(self.blueprint,BlueprintDocument):raise ProjectError(self.readonly_reason or '尚未创建蓝图。')
        self.generated=compile_blueprint(self.blueprint,context);self._status='generated' if self.generated.source is not None else 'invalid'
        return self.generated
    def use_handwritten(self):
        if self.readonly_reason:raise ProjectError(self.readonly_reason)
        if self.mode!='blueprint':return
        self.store.assert_script(self.level.id,self._expected_digest)
        result=self.generate(self.context())
        if result.source is None:raise ProjectError('蓝图无效，不能转换当前生成代码；可先修复或保留原脚本。')
        self.blueprint.mode='handwritten';self.level.text_document('test.si').set_text(result.source);self._status='handwritten'
    def save(self):
        if self.readonly_reason or self.blueprint is None:return
        payload=None
        if self.mode=='blueprint':
            try:result=self.generate(self.context())
            except ValueError as error:
                result=GenerationResult(None,[BlueprintDiagnostic('CONTEXT_ERROR',str(error))]);self.generated=result;self._status='invalid'
            if result.source is not None:
                self.store.assert_script(self.level.id,self._expected_digest);payload=result.source.encode('utf-8')
                self.blueprint.generation={'script_digest':script_digest(payload),'semantic_fingerprint':semantic_fingerprint(self.blueprint),
                    'dependency_fingerprint':result.dependency_fingerprint,'generator_version':1}
        elif self.dirty:self.store.assert_script(self.level.id,self._expected_digest)
        if self.pending_backup is not None:self.store.backup_source(self.level.id,self.pending_backup)
        data=dump_blueprint(self.blueprint)
        if data!=self._saved or payload is not None:
            self.store.commit(self.level.id,data,payload,self._expected_digest);self._saved=data;self.pending_backup=None
            if payload is not None:
                self._expected_digest=script_digest(payload);source=self.level.text_document('test.si');source.text=payload.decode('utf-8');source.original=payload;source.bom=False;source.history.clear();source.future.clear()
        if self.mode=='handwritten':self._expected_digest=script_digest(self.level.text_document('test.si').bytes())
