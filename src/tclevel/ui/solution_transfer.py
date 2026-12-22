"""Completion-time copying of the player's solution, using native metadata."""
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import QGroupBox,QVBoxLayout,QLabel,QListWidget,QListWidgetItem,QLineEdit

class SolutionTransfer(QGroupBox):
    field_changed=Signal(str,object)
    def __init__(self,parent=None):
        super().__init__('电路继承与通关奖励',parent);self.loading=False
        layout=QVBoxLayout(self)
        note=QLabel('通关后复制玩家实际搭建的电路。带到后续关卡与生成工坊元件可以同时启用。');note.setWordWrap(True);layout.addWidget(note)
        layout.addWidget(QLabel('将完成电路带到以下关卡（可多选）'))
        self.targets=QListWidget();self.targets.setAccessibleName('继承完成电路的关卡');self.targets.setMinimumHeight(90);self.targets.setMaximumHeight(170);layout.addWidget(self.targets)
        self.targets.itemChanged.connect(self.apply_targets)
        layout.addWidget(QLabel('复制到工坊的元件名称'))
        self.foundry=QLineEdit();self.foundry.setPlaceholderText('例如 MyCPU/ALU；留空不生成');self.foundry.setAccessibleName('通关后生成的工坊元件名称');layout.addWidget(self.foundry)
        hint=QLabel('填写工坊名称后，关卡输入／输出自动变为圆形的可转换接口；清空名称后恢复普通端口，保留名称、位宽和接线。通关后由游戏生成工坊元件；已有玩家方案需另行更新旧端口。');hint.setWordWrap(True);layout.addWidget(hint)
        self.foundry.textEdited.connect(lambda text:self.field_changed.emit('copy_solution_to_foundry',text) if not self.loading else None)
    def load(self,document):
        self.loading=True
        try:
            self.targets.clear();self.foundry.clear()
            if not document or document.metadata_error:self.setEnabled(False);return
            self.setEnabled(True);meta=document.metadata;values=meta.get('copy_solution_to_level',[])
            levels={info.id:info.title for info in document.project.levels() if info.id!=document.id}
            for identifier in values:
                if identifier not in levels:levels[identifier]='当前关卡' if identifier==document.id else '未找到关卡'
            for identifier,title in levels.items():
                row=QListWidgetItem(f'{title} / {identifier}');row.setData(Qt.UserRole,identifier)
                row.setFlags(row.flags()|Qt.ItemIsUserCheckable);row.setCheckState(Qt.Checked if identifier in values else Qt.Unchecked);self.targets.addItem(row)
            self.foundry.setText(meta.get('copy_solution_to_foundry',''))
        finally:self.loading=False
    def apply_targets(self,*args):
        if self.loading:return
        values=[self.targets.item(i).data(Qt.UserRole) for i in range(self.targets.count()) if self.targets.item(i).checkState()==Qt.Checked]
        self.field_changed.emit('copy_solution_to_level',values)
