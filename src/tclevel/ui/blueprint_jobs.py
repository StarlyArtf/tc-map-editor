"""Compile-only asynchronous checks with caller-owned stale-result tokens."""
from PySide6.QtCore import QObject,Signal,QRunnable
from ..simplex import check_source,CheckResult,Diagnostic

class BlueprintCheckSignals(QObject):finished=Signal(object,object)

class BlueprintCheckJob(QRunnable):
    def __init__(self,token,revision,dependency_fingerprint,source,host,game):
        super().__init__();self.token=token;self.revision=revision;self.dependency_fingerprint=dependency_fingerprint
        self.source=source;self.host=host;self.game=game;self.signals=BlueprintCheckSignals()
    def run(self):
        try:result=check_source(self.source,self.host,self.game)
        except Exception as error:result=CheckResult('compiler_unavailable',[Diagnostic(str(error))])
        self.signals.finished.emit(self.token,result)

class BlueprintExportSignals(QObject):finished=Signal(object,object,object)

class BlueprintExportJob(QRunnable):
    def __init__(self,token,snapshot,game,allow_unchecked):
        super().__init__();self.token=token;self.snapshot=snapshot;self.game=game;self.allow_unchecked=allow_unchecked;self.signals=BlueprintExportSignals()
    def run(self):
        from ..blueprint.export import prepare_export_snapshot
        try:result=prepare_export_snapshot(self.snapshot,self.game,self.allow_unchecked);error=None
        except Exception as exception:result=None;error=exception
        self.signals.finished.emit(self.token,result,error)
