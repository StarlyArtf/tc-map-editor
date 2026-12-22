"""Named controls for native RAM settings, with a lossless advanced view."""
import json
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget,QVBoxLayout,QFormLayout,QCheckBox,QLabel,QLineEdit
from .property_controls import ChoiceComboBox,IntegerLineEdit


class RAMSettingsEditor(QWidget):
    edited=Signal()
    commit_requested=Signal()

    def __init__(self,parent=None):
        super().__init__(parent);self.loading=False;self.original=[]
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.named=QWidget();form=QFormLayout(self.named);form.setContentsMargins(0,0,0,0)
        self.memory_type=ChoiceComboBox();self.memory_type.setAccessibleName('内存类型')
        self.memory_type.addItem('SRAM',0);self.memory_type.addItem('DRAM',1)
        self.memory_type.setToolTip('DRAM 可通过流水线深度分摊读取延迟；SRAM 不使用该深度。')
        form.addRow('内存类型',self.memory_type)
        self.pipeline_depth=IntegerLineEdit(0,32,'流水线深度');self.pipeline_depth.setAccessibleName('流水线深度')
        self.pipeline_depth.setToolTip('0–32；仅 DRAM 生效。深度为 2 时，读取请求在两周期后响应。')
        form.addRow('流水线深度',self.pipeline_depth)
        self.data_editable=QCheckBox('允许玩家编辑数据和程序');self.data_editable.setAccessibleName('允许玩家编辑内存数据和程序')
        self.data_editable.setToolTip('固定 RAM 未勾选此项时，游戏中的内存数据和汇编程序只读；不影响指令集的锁定。')
        form.addRow(self.data_editable);layout.addWidget(self.named)
        self.advanced=QCheckBox('高级：编辑原始设置数组');layout.addWidget(self.advanced)
        self.raw=QLineEdit();self.raw.setAccessibleName('RAM 原始设置数组');layout.addWidget(self.raw)
        self.feedback=QLabel();self.feedback.setWordWrap(True);layout.addWidget(self.feedback)
        self.memory_type.currentIndexChanged.connect(self.named_committed)
        self.pipeline_depth.textEdited.connect(self.input_edited)
        self.pipeline_depth.editingFinished.connect(self.commit_requested)
        self.data_editable.toggled.connect(self.named_committed)
        self.raw.textEdited.connect(self.input_edited);self.raw.editingFinished.connect(self.commit_requested)
        self.advanced.toggled.connect(self.toggle_advanced)
        self.load([])

    def load_named(self,values):
        self.original=list(values)
        padded=values+[0]*max(0,3-len(values))
        while self.memory_type.count()>2:self.memory_type.removeItem(2)
        mode=padded[0];index=mode if mode in (0,1) else -1
        # QVariant lookups coerce integer user data to signed int64. Preserve
        # unknown native uint64 values as text instead of overflowing in Qt.
        if index<0:self.memory_type.addItem(f'未知类型（原值 {mode}）',str(mode));index=self.memory_type.count()-1
        self.memory_type.setCurrentIndex(index);self.pipeline_depth.setValue(padded[1])
        self.data_editable.setChecked(bool(padded[2]))
        self.initial=(mode,self.pipeline_depth.text(),bool(padded[2]))

    def load(self,values):
        self.loading=True
        try:
            self.load_named(values);self.raw.setText(json.dumps(values));self.advanced.setChecked(False)
            self.named.setEnabled(True);self.raw.hide();self.feedback.clear()
        finally:self.loading=False

    def value(self):
        if self.advanced.isChecked():
            try:values=json.loads(self.raw.text())
            except (ValueError,TypeError) as error:raise ValueError('RAM 设置请输入有效的整数数组。') from error
            if not isinstance(values,list) or any(type(n) is not int or not 0<=n<2**64 for n in values):
                raise ValueError('RAM 设置必须是无符号 64 位整数数组。')
            return values
        mode=int(self.memory_type.currentData());depth_text=self.pipeline_depth.text();editable=self.data_editable.isChecked()
        values=list(self.original);changes={}
        if mode!=self.initial[0]:changes[0]=mode
        if depth_text!=self.initial[1]:changes[1]=self.pipeline_depth.value()
        if editable!=self.initial[2]:changes[2]=int(editable)
        if changes:
            values.extend([0]*max(0,3-len(values)))
            for index,value in changes.items():values[index]=value
        return values

    def snapshot(self):
        try:return tuple(self.value())
        except ValueError:return ('invalid',self.advanced.isChecked(),self.raw.text(),self.memory_type.currentData(),self.pipeline_depth.text(),self.data_editable.isChecked())

    def input_edited(self,*_):
        if self.loading:return
        try:self.value();self.feedback.clear()
        except ValueError as error:self.feedback.setText(str(error))
        self.edited.emit()

    def named_committed(self,*_):
        if self.loading:return
        self.input_edited();self.commit_requested.emit()

    def toggle_advanced(self,enabled):
        if self.loading:return
        # The signal arrives after the checkbox changed. Validate the view that
        # is being left before replacing any of its draft controls.
        self.advanced.blockSignals(True);self.advanced.setChecked(not enabled)
        try:values=self.value()
        except ValueError as error:
            self.feedback.setText(str(error));self.advanced.blockSignals(False);return
        self.loading=True
        try:
            if enabled:self.raw.setText(json.dumps(values))
            else:self.load_named(values)
            self.advanced.setChecked(enabled);self.named.setEnabled(not enabled);self.raw.setVisible(enabled);self.feedback.clear()
        finally:self.loading=False;self.advanced.blockSignals(False)
        self.edited.emit()
