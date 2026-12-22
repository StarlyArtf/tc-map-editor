"""Keyboard alternative to dragging between canvas pins."""
from PySide6.QtWidgets import QComboBox,QDialog,QDialogButtonBox,QFormLayout,QLabel,QVBoxLayout


class ConnectionDialog(QDialog):
    def __init__(self,title,outputs,inputs,connect,parent=None,compatible=None):
        super().__init__(parent);self.setWindowTitle(title);self.resize(560,220)
        self.endpoints=inputs;self.connect_callback=connect;self.compatible=compatible or (lambda a,b:True)
        root=QVBoxLayout(self);form=QFormLayout();self.outputs=QComboBox();self.inputs=QComboBox()
        self.outputs.setAccessibleName('输出引脚');self.inputs.setAccessibleName('输入引脚')
        form.addRow('输出引脚',self.outputs);form.addRow('输入引脚',self.inputs);root.addLayout(form)
        self.message=QLabel('选择两个引脚后按 Alt+C 连接。');self.message.setWordWrap(True);root.addWidget(self.message)
        buttons=QDialogButtonBox(QDialogButtonBox.Close);self.connect_button=buttons.addButton('连接 (&C)',QDialogButtonBox.ActionRole)
        self.connect_button.clicked.connect(self.connect_selected);buttons.rejected.connect(self.reject);root.addWidget(buttons)
        self.outputs.currentIndexChanged.connect(self.filter_inputs)
        for label,value in outputs:self.outputs.addItem(label,value)
        self.filter_inputs()
    def filter_inputs(self,*_):
        previous=self.inputs.currentData();self.inputs.clear();source=self.outputs.currentData()
        for label,value in self.endpoints:
            if source is not None and self.compatible(source,value):self.inputs.addItem(label,value)
        index=self.inputs.findData(previous)
        if index>=0:self.inputs.setCurrentIndex(index)
        self.connect_button.setEnabled(self.outputs.count()>0 and self.inputs.count()>0)
        self.message.setText('选择两个引脚后按 Alt+C 连接。' if self.connect_button.isEnabled() else '当前没有可连接的引脚，请先添加元件或逻辑节点。')
    def connect_selected(self):
        if not self.connect_button.isEnabled():return
        self.message.clear()
        if self.connect_callback(self.outputs.currentData(),self.inputs.currentData()):self.accept()
        elif not self.message.text():self.message.setText('未连接，请检查引脚类型和已有连线。')
