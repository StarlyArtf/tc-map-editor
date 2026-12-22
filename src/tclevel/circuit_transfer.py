"""Preview and copy complete initial boards between project levels, in memory."""
import copy
from .codec import encode_circuit
from .project import ProjectError


class CircuitTransferPlan:
    def __init__(self,workspace,source_id,target_id):
        if source_id==target_id:raise ProjectError('不能向同一关卡复制电路，请选择其它关卡。')
        levels={info.id for info in workspace.project.levels()}
        if source_id not in levels or target_id not in levels:raise ProjectError('来源或目标关卡已不存在。')
        self.workspace=workspace
        self.source=workspace.document(source_id);self.target=workspace.document(target_id)
        for doc in (self.source,self.target):
            if doc.circuit is None:raise ProjectError(f'{doc.id}/circuit.data 无法读取：{doc.circuit_error}')
        self.source_document=self.source.circuit;self.target_document=self.target.circuit
        self.data=copy.deepcopy(self.source.circuit.data)
        encode_circuit(self.data)
        self.source_signature=copy.deepcopy(self.data.signature())
        self.target_signature=copy.deepcopy(self.target.circuit.data.signature())
        self.source_counts=(len(self.data.components),len(self.data.wires))
        self.target_counts=(len(self.target.circuit.data.components),len(self.target.circuit.data.wires))

    def apply(self):
        for doc,circuit,signature in ((self.source,self.source_document,self.source_signature),
                                      (self.target,self.target_document,self.target_signature)):
            if (not doc.path.is_dir() or self.workspace.documents.get(doc.id) is not doc
                    or doc.circuit is not circuit or circuit.data.signature()!=signature):
                raise ProjectError('预览后电路发生变化，请刷新预览后再复制。')
            path=self.workspace.project.file_path(doc.id,'circuit.data')
            current=path.read_bytes() if path.is_file() else None
            if current!=doc.circuit_original_bytes:
                raise ProjectError(f'{doc.id}/circuit.data 存在外部修改，请重新打开工程后再复制。')
        self.target.circuit.replace_contents(self.data)
