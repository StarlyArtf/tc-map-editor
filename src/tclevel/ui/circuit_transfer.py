"""Visible, undoable transfers of initial circuits between project levels."""
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QPushButton
from .window_chrome import EditorDialog
from .property_controls import ChoiceComboBox
from ..circuit_transfer import CircuitTransferPlan


class CircuitTransferDialog(EditorDialog):
    applied=Signal(object)

    def __init__(self,workspace,current,mode,parent=None,before_apply=None):
        super().__init__(parent)
        self.workspace=workspace;self.plan=None;self.before_apply=before_apply
        self.setWindowTitle('从其它关导入电路' if mode=='import' else '将电路导出到其它关')
        self.resize(650,480)
        layout=QVBoxLayout(self.content)
        note=QLabel('复制完整的初始电路，包括元件、导线和元件属性；读取编辑器当前内容（含未保存修改）。')
        note.setWordWrap(True);layout.addWidget(note)
        form=QFormLayout();self.source=ChoiceComboBox();self.target=ChoiceComboBox()
        self.source.setAccessibleName('电路来源关卡');self.target.setAccessibleName('电路目标关卡')
        for info in workspace.project.levels():
            doc=workspace.documents.get(info.id);title=doc.title if doc else info.title
            label=f'{title} / {info.id}'
            if mode=='export' or info.id!=current.id:self.source.addItem(label,info.id)
            if mode=='import' or info.id!=current.id:self.target.addItem(label,info.id)
        fixed=self.target if mode=='import' else self.source
        fixed.setCurrentIndex(fixed.findData(current.id));fixed.setEnabled(False)
        form.addRow('来源关卡',self.source);form.addRow('目标关卡',self.target);layout.addLayout(form)
        self.preview=QLabel();self.preview.setTextFormat(Qt.PlainText);self.preview.setWordWrap(True);layout.addWidget(self.preview)
        self.refresh_button=QPushButton('刷新预览');self.refresh_button.clicked.connect(self.refresh_preview);layout.addWidget(self.refresh_button)
        notice=QLabel('此操作将替换目标关卡的整个初始电路；关卡属性、脚本和 UI 保持原样。\n'
                      '确认后仍需保存工程。在目标关卡的电路页可撤销或重做本次替换。\n'
                      '导出 campaign 后，在游戏中新建方案可查看全部预放元件；已有方案只同步固定元件。')
        notice.setWordWrap(True);layout.addWidget(notice)
        self.error=QLabel();self.error.setTextFormat(Qt.PlainText);self.error.setWordWrap(True);layout.addWidget(self.error)
        layout.addStretch()
        row=QHBoxLayout();cancel=QPushButton('取消');cancel.clicked.connect(self.reject);row.addWidget(cancel);row.addStretch()
        self.apply_button=QPushButton('替换目标初始电路');self.apply_button.setObjectName('primary')
        self.apply_button.clicked.connect(self.apply_transfer);row.addWidget(self.apply_button);layout.addLayout(row)
        self.source.currentIndexChanged.connect(self.refresh_preview);self.target.currentIndexChanged.connect(self.refresh_preview)
        self.refresh_preview()

    def refresh_preview(self,*_):
        self.plan=None;self.error.clear();self.apply_button.setEnabled(False)
        try:
            source=self.source.currentData();target=self.target.currentData()
            if not source or not target:raise ValueError('工程中没有可选择的其它关卡。')
            self.plan=CircuitTransferPlan(self.workspace,source,target)
            source_components,source_wires=self.plan.source_counts;target_components,target_wires=self.plan.target_counts
            fixed=sum(c.is_immutable for c in self.plan.data.components)
            self.preview.setText(f'来源：{self.source.currentText()}\n'
                                 f'{source_components} 个元件（固定 {fixed} / 可编辑 {source_components-fixed}），{source_wires} 条导线\n\n'
                                 f'目标：{self.target.currentText()}\n'
                                 f'现有 {target_components} 个元件、{target_wires} 条导线将被整体替换。')
            self.apply_button.setEnabled(True)
        except (ValueError,OSError) as error:
            self.preview.clear();self.error.setText(str(error))

    def apply_transfer(self):
        if not self.plan:return
        try:
            if self.before_apply and not self.before_apply():return
            self.plan.apply()
        except (ValueError,OSError) as error:
            self.error.setText(str(error));self.apply_button.setEnabled(False);return
        self.applied.emit(self.plan.target);self.accept()
