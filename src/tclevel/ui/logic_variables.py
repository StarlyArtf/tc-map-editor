"""Global and function-scoped variable management UI."""
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import (
    QComboBox,QFormLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,QTreeWidget,
    QTreeWidgetItem,QVBoxLayout,QWidget,
)

from ..logic_authoring import add_variable,available_types,change_variable_type,delete_variable,rename_variable
from ..project import ProjectError


class VariablePanel(QWidget):
    changed=Signal();select_requested=Signal(str);error=Signal(str)

    def __init__(self,parent=None):
        super().__init__(parent);self.logic=None;self.selected=None
        root=QVBoxLayout(self);root.setContentsMargins(6,6,6,6)
        self.tree=QTreeWidget();self.tree.setHeaderHidden(True);self.tree.itemClicked.connect(self._tree_clicked);root.addWidget(self.tree,1)
        form=QFormLayout()
        self.name_input=QLineEdit();form.addRow('名称',self.name_input)
        self.type_combo=QComboBox();self.type_combo.setEditable(False);form.addRow('类型',self.type_combo)
        self.storage_combo=QComboBox();self.storage_combo.addItems(['var','let','const']);form.addRow('存储',self.storage_combo)
        self.scope_combo=QComboBox();self.scope_combo.addItems(['global','local']);self.scope_combo.currentTextChanged.connect(self._scope_changed);form.addRow('作用域',self.scope_combo)
        self.function_combo=QComboBox();form.addRow('函数',self.function_combo);root.addLayout(form)
        row=QHBoxLayout();self.create_button=QPushButton('新建变量');self.create_button.clicked.connect(self.create_variable);row.addWidget(self.create_button)
        self.apply_button=QPushButton('应用修改');self.apply_button.clicked.connect(self.apply_changes);row.addWidget(self.apply_button)
        self.delete_button=QPushButton('删除变量');self.delete_button.clicked.connect(self.delete_current);row.addWidget(self.delete_button);root.addLayout(row)
        self.apply_button.setEnabled(False);self.delete_button.setEnabled(False);self._scope_changed('global')
        self.new_button=QPushButton('清空 / 新变量');self.new_button.clicked.connect(self.start_new);root.addWidget(self.new_button)

    def start_new(self):
        self.selected=None;self.tree.clearSelection();self.name_input.clear();self.storage_combo.setEnabled(True);self.scope_combo.setEnabled(True);self._scope_changed(self.scope_combo.currentText());self.apply_button.setEnabled(False);self.delete_button.setEnabled(False)

    def load(self,logic):self.logic=logic;self.refresh()
    def refresh(self):
        self.tree.clear();self.selected=None
        if not self.logic or not self.logic.graph:return
        types=available_types(self.logic.graph);current_type=self.type_combo.currentText()
        self.type_combo.clear();self.type_combo.addItems(types)
        if current_type:self.type_combo.setCurrentText(current_type)
        functions=[section for section in self.logic.graph.sections if section.function]
        self.function_combo.clear()
        for section in functions:self.function_combo.addItem(section.title,section.id)
        globals_item=QTreeWidgetItem(['全局变量']);self.tree.addTopLevelItem(globals_item)
        by_function={section.id:QTreeWidgetItem([section.title]) for section in functions}
        for item in by_function.values():self.tree.addTopLevelItem(item)
        for symbol in self.logic.graph.variables.values():
            declaration=self.logic.graph.all_nodes().get(symbol.declaration_node_id)
            if declaration and declaration.fields.get('workflow_owner'):continue
            parent=globals_item if symbol.scope=='global' else by_function.get(symbol.owner_function_id)
            if not parent:continue
            item=QTreeWidgetItem([f'{symbol.name} · {symbol.type} · {symbol.storage}']);item.setData(0,Qt.UserRole,symbol.id);parent.addChild(item)
        self.tree.expandAll();self.apply_button.setEnabled(False);self.delete_button.setEnabled(False)
        self.storage_combo.setEnabled(True);self.scope_combo.setEnabled(True);self._scope_changed(self.scope_combo.currentText())

    def _scope_changed(self,scope):self.function_combo.setEnabled(scope=='local')
    def _find_tree(self,variable_id):
        for i in range(self.tree.topLevelItemCount()):
            root=self.tree.topLevelItem(i)
            for j in range(root.childCount()):
                item=root.child(j)
                if item.data(0,Qt.UserRole)==variable_id:return item
        return None
    def _tree_clicked(self,item,column):
        variable_id=item.data(0,Qt.UserRole)
        if variable_id:self.select_variable(variable_id)
    def select_variable(self,variable_id):
        if not self.logic or not self.logic.graph or variable_id not in self.logic.graph.variables:return
        symbol=self.logic.graph.variables[variable_id];self.selected=variable_id
        self.name_input.setText(symbol.name.lstrip('#'));self.type_combo.setCurrentText(symbol.type);self.storage_combo.setCurrentText(symbol.storage);self.scope_combo.setCurrentText(symbol.scope)
        if symbol.owner_function_id:
            index=self.function_combo.findData(symbol.owner_function_id)
            if index>=0:self.function_combo.setCurrentIndex(index)
        self.apply_button.setEnabled(True);self.delete_button.setEnabled(True);self.select_requested.emit(symbol.declaration_node_id)
        self.storage_combo.setEnabled(False);self.scope_combo.setEnabled(False);self.function_combo.setEnabled(False)
        self.storage_combo.setToolTip('已有变量的存储类别不能直接迁移；请新建变量后替换引用。');self.scope_combo.setToolTip('已有变量的作用域不能直接迁移；请新建变量后替换引用。')
    def create_variable(self):
        if not self.logic or not self.logic.graph:return
        scope=self.scope_combo.currentText();section_id=self.function_combo.currentData() if scope=='local' else None
        name=self.name_input.text();type_name=self.type_combo.currentText();storage=self.storage_combo.currentText()
        try:
            result=[]
            changed=self.logic.apply_graph_edit('新建变量',lambda g:result.append(add_variable(g,name,type_name,storage,scope,section_id)))
            if changed:
                self.refresh();self.select_variable(result[0]);self.changed.emit()
        except ProjectError as error:self.error.emit(str(error))
    def apply_changes(self):
        if not self.selected or not self.logic:return
        variable_id=self.selected;name=self.name_input.text();type_name=self.type_combo.currentText();symbol=self.logic.graph.variables.get(variable_id)
        if not symbol:return
        try:
            def mutate(graph):
                if name.lstrip('#')!=symbol.name.lstrip('#'):rename_variable(graph,variable_id,name)
                if type_name!=symbol.type:change_variable_type(graph,variable_id,type_name)
            if self.logic.apply_graph_edit('修改变量',mutate):self.refresh();self.select_variable(variable_id);self.changed.emit()
        except ProjectError as error:self.error.emit(str(error))
    def delete_current(self):
        if not self.selected or not self.logic:return
        variable_id=self.selected
        try:
            if self.logic.apply_graph_edit('删除变量',lambda g:delete_variable(g,variable_id)):
                self.refresh();self.changed.emit()
        except ProjectError as error:self.error.emit(str(error))
