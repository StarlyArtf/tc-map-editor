"""Unified Simplex text and syntax-graph page."""
import hashlib
from pathlib import Path

from ..compiler_paths import compiler_file,project_compiler
from PySide6.QtCore import Qt,QThreadPool,Signal,QTimer
from PySide6.QtGui import QColor,QTextCursor,QShortcut,QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,QComboBox,QFormLayout,QHBoxLayout,QHeaderView,QLabel,QLineEdit,QPushButton,
    QScrollArea,QSplitter,QTableWidget,QTableWidgetItem,QTabWidget,QTreeWidget,QTreeWidgetItem,
    QVBoxLayout,QWidget,QPlainTextEdit,QColorDialog,QApplication,QMenu,QFileDialog,
)

from .logic_canvas import LogicCanvas,node_title
from .logic_variables import VariablePanel
from .blueprint_jobs import BlueprintCheckJob
from .script import CodeEditor
from .connection_dialog import ConnectionDialog
from .responsive import scrollable_toolbar,toolbar_separator
from ..simplex import build_context
from ..inherited_io import resolve_level_io
from ..script_source import script_for_level
from ..host_api import HOST_FUNCTIONS,is_ui_target_function
from ..simplex_syntax import parse_simplex
from ..project import ProjectError
from ..logic_authoring import library_templates,HIDDEN_FIELDS,child,children,add_parameter,add_argument,function_name,_insert,arrange_nodes,add_case,add_elif,available_types,infer_call_parameter_count,parse_type_definition,remove_switch_case,set_array_values,set_call_argument_count,set_scalar_field,set_struct_fields,set_switch_case_value,set_type_definition


class StatusLabel(QLabel):
    text_changed=Signal(str)
    def setText(self,text):
        super().setText(text);self.text_changed.emit(text)


class LogicPage(QWidget):
    changed=Signal();property_pending_changed=Signal();source_mode_changed=Signal();source_location_requested=Signal(str,int,int)
    shared_source_requested=Signal(str)
    def __init__(self,parent=None):
        super().__init__(parent);self.level=None;self.workspace=None;self.logic=None;self.current_node=None;self.property_fields={};self.jobs={};self.updating=False;self.source_refresh_pending=False
        self.code_timer=QTimer(self);self.code_timer.setSingleShot(True);self.code_timer.setInterval(180);self.code_timer.timeout.connect(self.commit_code)
        self.check_records={};self.latest_checks={};self.check_serial=0;self.focus_presentation=False
        self.pending_property=None;self.applying_properties=False;self.property_generation=0
        self.property_timer=QTimer(self);self.property_timer.setSingleShot(True);self.property_timer.timeout.connect(lambda:self.flush_property_edits(commit_editor=False))
        root=QVBoxLayout(self);root.setContentsMargins(0,0,0,0)
        self.shared_banner=QWidget();shared_row=QHBoxLayout(self.shared_banner);shared_row.setContentsMargins(12,6,12,6)
        self.shared_notice=QLabel();self.shared_notice.setWordWrap(True);shared_row.addWidget(self.shared_notice,1)
        self.shared_edit_button=QPushButton('编辑共享脚本');self.shared_edit_button.clicked.connect(lambda:self.shared_source_requested.emit(self.shared_script_folder));shared_row.addWidget(self.shared_edit_button)
        self.shared_script_folder='';self.shared_banner.hide();root.addWidget(self.shared_banner)
        self.mode_label=QLabel('自动双向逻辑',self);self.mode_label.hide()
        self.functions=QComboBox(self);self.functions.currentIndexChanged.connect(self.focus_function);self.functions.hide()
        self.status=StatusLabel('等待关卡…',self);self.status.setWordWrap(True);self.status.hide()
        self.check_button=QPushButton('重新检查',self);self.check_button.clicked.connect(self.check);self.check_button.hide()
        split=QSplitter();root.addWidget(split,1)
        left=QWidget();self.library_panel=left;left.setMaximumWidth(280);lv=QVBoxLayout(left)
        self.search=QLineEdit();self.search.setPlaceholderText('搜索节点名称或 Simplex 语法…');self.search.textChanged.connect(self.filter_tree);lv.addWidget(self.search)
        self.tree=QTreeWidget();self.tree.setHeaderHidden(True);self.tree.itemClicked.connect(lambda item,_:self.select_node(item.data(0,Qt.UserRole)) if item.data(0,Qt.UserRole) else None);left_tabs=QTabWidget();self.library=QTreeWidget();self.library.setHeaderHidden(True);self.library.itemClicked.connect(self.choose_template);left_tabs.addTab(self.library,'节点库');left_tabs.addTab(self.tree,'已有逻辑')
        self.variable_panel=VariablePanel();self.variable_panel.changed.connect(self.variables_changed);self.variable_panel.select_requested.connect(self.select_node);self.variable_panel.error.connect(self.status.setText);left_tabs.addTab(self.variable_panel,'变量');lv.addWidget(left_tabs,1)
        self.refresh_library()
        self.library.itemActivated.connect(self.place_template_from_keyboard);self.tree.itemActivated.connect(lambda item,_:self.select_node(item.data(0,Qt.UserRole)))
        self.library.setAccessibleName('蓝图节点库');self.tree.setAccessibleName('已有蓝图逻辑');self.search.setAccessibleName('搜索蓝图节点')
        hint=QLabel('点击后在画布放置；节点库 Enter 在画布中心放置草稿。\n拖动引脚或使用“键盘连线”接入逻辑。\nDel 删除；Esc / 右键取消，中键平移。');hint.setWordWrap(True);lv.addWidget(hint)
        split.addWidget(left)
        center=QWidget();cv=QVBoxLayout(center);cv.setContentsMargins(0,0,0,0)
        tools=QHBoxLayout();fit=QPushButton('适合画布');fit.clicked.connect(lambda:self.canvas.fit_all());tools.addWidget(fit)
        self.zoom_out_button=QPushButton('−');self.zoom_out_button.setToolTip('缩小蓝图');self.zoom_out_button.setAccessibleName('缩小蓝图');self.zoom_out_button.setFixedWidth(36);tools.addWidget(self.zoom_out_button)
        self.zoom_label=QLabel('100%');self.zoom_label.setObjectName('zoomReadout');self.zoom_label.setAlignment(Qt.AlignCenter);self.zoom_label.setMinimumWidth(48);self.zoom_label.setToolTip('当前蓝图缩放比例');tools.addWidget(self.zoom_label)
        self.zoom_in_button=QPushButton('＋');self.zoom_in_button.setToolTip('放大蓝图');self.zoom_in_button.setAccessibleName('放大蓝图');self.zoom_in_button.setFixedWidth(36);tools.addWidget(self.zoom_in_button);tools.addWidget(toolbar_separator())
        undo=QPushButton('撤销');undo.clicked.connect(self.undo);tools.addWidget(undo)
        self.layout_button=QPushButton('布局模式');self.layout_button.setCheckable(True);self.layout_button.setStyleSheet('QPushButton:checked { background:#2e6172; border-color:#67ced9; }');self.layout_button.toggled.connect(self.request_layout_mode);tools.addWidget(self.layout_button)
        redo=QPushButton('重做');redo.clicked.connect(self.redo);tools.addWidget(redo);arrange=QPushButton('整理节点');arrange.clicked.connect(lambda:self.canvas.edit('整理节点',lambda g:arrange_nodes(g,self.functions.currentData())) and self.canvas.fit_all());tools.addWidget(arrange);tools.addWidget(toolbar_separator());tools.addStretch()
        connection_button=QPushButton('键盘连线…');connection_button.clicked.connect(self.show_keyboard_connections);tools.insertWidget(tools.count()-1,connection_button)
        compiler=QPushButton('编译器')
        menu=QMenu(compiler)
        current=menu.addAction('');current.setEnabled(False)
        menu.aboutToShow.connect(lambda:current.setText(str(compiler_file(project_compiler(self.level.project)) or '未找到编译器') if self.level else '未打开关卡'))
        menu.addAction('选择外部编译器目录…',lambda:self.select_compiler(False))
        menu.addAction('恢复自动选择',lambda:self.select_compiler(True))
        compiler.setMenu(menu);tools.insertWidget(tools.count()-1,compiler)
        cv.addWidget(scrollable_toolbar(tools));vertical=QSplitter(Qt.Vertical);cv.addWidget(vertical,1)
        self.canvas=LogicCanvas();self.canvas.selection_changed.connect(self.show_properties);self.canvas.layout_changed.connect(self.layout_changed);self.canvas.document_changed.connect(self.graph_changed);self.canvas.error.connect(self.status.setText);self.canvas.layout_mode_changed.connect(self.layout_mode_changed);self.canvas.zoom_changed.connect(self.update_zoom_readout);self.zoom_out_button.clicked.connect(lambda:self.canvas.zoom_by(1/1.15));self.zoom_in_button.clicked.connect(lambda:self.canvas.zoom_by(1.15));vertical.addWidget(self.canvas)
        tabs=QTabWidget();self.source_tabs=tabs;self.code=CodeEditor();self.code.setReadOnly(False);self.code.textChanged.connect(self.code_edited);tabs.addTab(self.code,'Simplex（可直接编写，自动同步）')
        self.diagnostics=QTreeWidget();self.diagnostics.setHeaderLabels(['位置','说明']);self.diagnostics.itemActivated.connect(self.jump_diagnostic);tabs.addTab(self.diagnostics,'诊断')
        vertical.addWidget(tabs);vertical.setSizes([550,220]);split.addWidget(center)
        scroll=QScrollArea();self.property_scroll=scroll;scroll.setWidgetResizable(True);scroll.setMinimumWidth(240);scroll.setMaximumWidth(360)
        body=QWidget();self.property_panel=body;body.setObjectName('panel');self.form=QFormLayout(body);scroll.setWidget(body);split.addWidget(scroll);split.setSizes([220,780,280])
        root.addWidget(split,1);self.property_scroll.hide()
        self.cancel_property_shortcut=QShortcut(QKeySequence(Qt.Key_Escape),body);self.cancel_property_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.cancel_property_shortcut.activated.connect(lambda:QTimer.singleShot(0,self.discard_property_edits))

    @property
    def has_pending_properties(self):return self.pending_property is not None

    def update_zoom_readout(self):
        self.zoom_label.setText(f'{self.canvas.transform().m11()*100:.0f}%')

    def queue_property_edit(self,label,mutation,auto=True,delay=0,message=None,key=None):
        if self.applying_properties or not self.logic:return
        baseline=self.pending_property[3] if self.pending_property and self.pending_property[0] is self.logic else self.logic.source_text
        mutations=dict(self.pending_property[4]) if self.pending_property and self.pending_property[0] is self.logic else {}
        mutations[label if key is None else key]=mutation
        self.pending_property=(self.logic,self.current_node,label,baseline,mutations,message);self.status.setText('属性待应用：结束输入或保存时自动应用。');self.property_pending_changed.emit()
        if auto:self.property_timer.start(delay)

    def bind_property_input(self,widget,snapshot):
        logic,generation=self.logic,self.property_generation
        def submit(auto):
            if self.logic is logic and self.property_generation==generation and not self.applying_properties:snapshot(auto)
        if isinstance(widget,QLineEdit):
            widget.textChanged.connect(lambda *_:submit(False));widget.editingFinished.connect(lambda:submit(True))
        elif isinstance(widget,QComboBox):
            if widget.isEditable():
                widget.editTextChanged.connect(lambda *_:submit(False));widget.lineEdit().editingFinished.connect(lambda:submit(True));widget.activated.connect(lambda *_:submit(True))
            else:widget.currentIndexChanged.connect(lambda *_:submit(True))
        elif isinstance(widget,QPlainTextEdit):widget.textChanged.connect(lambda:submit(True))

    def block_old_property_signals(self):
        for widget in self.property_panel.findChildren(QWidget):widget.blockSignals(True)

    def flush_property_edits(self,commit_editor=True):
        if self.applying_properties:return True
        if commit_editor:
            focus=QApplication.focusWidget();parent=focus.parentWidget() if focus else None
            if isinstance(focus,QLineEdit) and parent and self.property_panel.isAncestorOf(focus):
                table=parent.parentWidget()
                if isinstance(table,QTableWidget) and parent is table.viewport():table.itemDelegate().commitData.emit(focus)
        self.property_timer.stop();pending=self.pending_property
        if pending is None:return True
        logic,node_id,label,baseline,mutations,message=pending
        if logic is not self.logic:self.pending_property=None;self.property_pending_changed.emit();return True
        if logic.source_text!=baseline:
            self.status.setText('源码已变化，属性尚未应用；按 Esc 恢复已应用值后继续。');return False
        def schema():
            node=logic.graph.all_nodes().get(node_id)
            definition=parse_type_definition(node.fields.get('text','')) if node and node.kind=='type_decl' else None
            return (node.kind if node else None,definition[0] if definition else None)
        before_schema=schema()
        def mutate(graph):
            for mutation in mutations.values():mutation(graph)
        try:changed=logic.apply_graph_edit(label,mutate)
        except (ProjectError,ValueError,KeyError) as error:
            self.status.setText('尚未应用：'+str(error)+'；修正输入或按 Esc 恢复。');return False
        self.pending_property=None;self.property_pending_changed.emit()
        if changed:
            selected=self.canvas.selected_nodes();self.applying_properties=True
            try:
                self.canvas.rebuild()
                for identity in selected:
                    if identity in self.canvas.node_items:self.canvas.node_items[identity].setSelected(True)
                self.graph_changed()
            finally:self.applying_properties=False
            if schema()!=before_schema:self.show_properties(self.canvas.selected_nodes())
            if message:self.status.setText(message)
        return True

    def discard_property_edits(self):
        self.property_timer.stop();self.pending_property=None;self.property_pending_changed.emit()
        if self.source_refresh_pending:self.commit_code()
        self.show_properties(self.canvas.selected_nodes())

    def queue_scalar_field(self,key,auto=True):
        if not self.current_node or key not in self.property_fields:return
        field=self.property_fields[key];value=field.currentText() if isinstance(field,QComboBox) else field.text();node_id=self.current_node
        self.queue_property_edit('修改语法节点',lambda graph:set_scalar_field(graph,node_id,key,value),auto,key=('scalar',node_id,key))

    def request_layout_mode(self,enabled):
        if enabled:self.capture_view()
        self.canvas.set_layout_mode(enabled)

    def layout_mode_changed(self,enabled):
        self.layout_button.blockSignals(True);self.layout_button.setChecked(enabled);self.layout_button.setText('退出布局模式' if enabled else '布局模式');self.layout_button.blockSignals(False)
        self.library.setEnabled(not enabled);self.code.setReadOnly(enabled);self.property_panel.setEnabled(not enabled)
        self.status.setText('布局模式：拖动分区标题移动，拖动边框手柄调整范围；Esc 返回节点编辑。' if enabled else '节点编辑模式：点击节点库放置，拖动引脚连线。')

    def load_document(self,level,workspace):
        if not self.flush_property_edits():return False
        self.property_generation+=1;self.block_old_property_signals()
        self.capture_view()
        self.set_code('',preserve=False)
        self.level=level;self.workspace=workspace;self.logic=level.unified_logic if level else None
        self.setEnabled(level is not None)
        self.refresh_io_context()
        self.functions.blockSignals(True);self.functions.clear();self.functions.addItem('全部逻辑',None);self.functions.blockSignals(False)
        self.refresh_from_source();self.canvas.fit_all()

    def refresh_from_source(self):
        if not self.flush_property_edits():return
        self.code_timer.stop();self.source_refresh_pending=False
        if not self.logic:
            self.canvas.load_logic(None);self.set_code('');self.code.set_error_lines([]);self.tree.clear();self.variable_panel.load(None);self.show_properties([]);self.diagnostics.clear();self.status.setText('没有可编辑的逻辑。');return
        selected=self.canvas.selected_nodes();function=self.functions.currentData()
        result=self.logic.refresh_from_text()
        self.refresh_io_context()
        self.canvas.load_logic(self.logic);self.canvas.setEnabled(self.logic.can_edit_graph);
        self.set_code(self.logic.source_text)
        self.functions.blockSignals(True);self.functions.clear();self.functions.addItem('全部逻辑',None)
        if self.logic.graph:
            for section in self.logic.graph.sections:self.functions.addItem(section.title,section.id)
        at=self.functions.findData(function)
        if at>=0:self.functions.setCurrentIndex(at)
        self.functions.blockSignals(False)
        self.refresh_tree();self.variable_panel.load(self.logic)
        self.canvas.rebuilding=True
        try:
            for node_id in selected:
                if node_id in self.canvas.node_items:self.canvas.node_items[node_id].setSelected(True)
        finally:self.canvas.rebuilding=False
        self.show_properties(self.canvas.selected_nodes());self.refresh_compile_feedback()
        self.layout_button.setEnabled(self.logic.can_edit_graph)
        if not self.logic.can_edit_graph and self.canvas.layout_mode:self.canvas.set_layout_mode(False)
        self.source_mode_changed.emit()

    def refresh_io_context(self):
        try:
            circuit=resolve_level_io(self.level).circuit if self.level else None
            self.io_context_error=''
        except (ValueError,OSError) as error:
            circuit=None;self.io_context_error=str(error)
        self.canvas.set_type_context(circuit)
        try:
            script=script_for_level(self.level,self.logic.source_text) if self.level and self.logic else None
            self.shared_banner.setVisible(bool(script and script.shared))
            if script and script.shared:
                self.shared_script_folder=script.origin.rsplit('/',1)[0]
                self.shared_notice.setText('本关使用共享脚本：'+script.origin+'。在下方输入内容将创建本关脚本，覆盖共享来源。')
        except (ValueError,OSError) as error:
            self.shared_banner.show();self.shared_notice.setText(str(error));self.shared_script_folder=''

    def refresh_context(self):self.refresh_from_source()
    def update_preview(self):self.refresh_from_source()
    def request_source_refresh(self,visible):
        if not self.logic:return
        self.source_refresh_pending=True;self.canvas.setEnabled(False);self.code_timer.stop()
        self.status.setText('文本已更新；蓝图等待同步。')
        if visible:self.code_timer.start()
    def hideEvent(self,event):
        self.code_timer.stop();self.flush_property_edits();super().hideEvent(event)
    def capture_view(self):
        if self.source_refresh_pending or self.code_timer.isActive():self.commit_code()

    def refresh_tree(self):
        self.tree.clear()
        if not self.logic or not self.logic.graph:return
        text=self.search.text().lower()
        for section in self.logic.graph.sections:
            root=QTreeWidgetItem([section.title]);root.setData(0,Qt.UserRole,None);self.tree.addTopLevelItem(root)
            for node in section.nodes.values():
                from ..logic_authoring import protected_workflow_node
                if protected_workflow_node(section,node.id):continue
                visible=self.canvas.node_items.get(node.id)
                label=f'{visible.title if visible else node_title(node.kind)} · {node.id[:8]}'
                if text and text not in label.lower() and text not in node.kind.lower():continue
                item=QTreeWidgetItem([label]);item.setData(0,Qt.UserRole,node.id);root.addChild(item)
            root.setExpanded(True)

    def refresh_library(self):
        self.library.clear();groups={};text=self.search.text().lower()
        for template in library_templates():
            if text and text not in (template.title+template.key+template.source).lower():continue
            if template.category not in groups:
                groups[template.category]=QTreeWidgetItem([template.category]);self.library.addTopLevelItem(groups[template.category])
            item=QTreeWidgetItem([template.title]);item.setData(0,Qt.UserRole,template.key);item.setToolTip(0,template.source);groups[template.category].addChild(item);groups[template.category].setExpanded(True)

    def choose_template(self,item,column):
        key=item.data(0,Qt.UserRole)
        if key:self.canvas.begin_place(key);self.status.setText('在画布点击放置 '+item.text(0)+'；放置后为未连接节点，需手动拖线；Esc 或右键取消。')
    def place_template_from_keyboard(self,item,column):
        key=item.data(0,Qt.UserRole)
        if key and self.logic and self.logic.can_edit_graph:
            self.canvas.cancel_tools();self.canvas.place_node(key,self.canvas.mapToScene(self.canvas.viewport().rect().center()));self.canvas.setFocus()
    def keyboard_connection_dialog(self):
        endpoints={'in':[],'out':[]}
        for node_id,item in self.canvas.node_items.items():
            for port in item.ports.values():
                pin=port.pin;value=(node_id,pin.kind,pin.direction,pin.role,pin.ordinal,item.section.id)
                label=f'{item.section.title} / {item.title} · {node_id[:6]} · {pin.label or pin.role} · {"执行" if pin.kind=="exec" else pin.type_name or "数据"}'
                endpoints[pin.direction].append((label,value))
        def connect(a,b):
            source=self.canvas.node_items.get(a[0]);target=self.canvas.node_items.get(b[0])
            if not source or not target:return False
            return self.canvas.connect_ports(source.ports[tuple(a[1:5])].pin,target.ports[tuple(b[1:5])].pin)
        dialog=ConnectionDialog('蓝图键盘连线',endpoints['out'],endpoints['in'],connect,self,compatible=lambda a,b:a[1]==b[1] and a[5]==b[5])
        self.canvas.error.connect(dialog.message.setText);return dialog
    def show_keyboard_connections(self):
        if self.logic and self.logic.can_edit_graph and not self.canvas.layout_mode:self.keyboard_connection_dialog().exec()

    def set_code(self,text,preserve=True):
        if self.code.toPlainText()==text:return
        self.updating=True
        try:
            if preserve:self.code.replace_preserving_view(text)
            else:self.code.setPlainText(text)
        finally:self.updating=False

    def code_edited(self):
        if not self.updating and self.logic:
            self.code.set_error_lines([])
            self.logic.source_document.set_text(self.code.toPlainText());self.request_source_refresh(True);self.changed.emit()

    def commit_code(self):
        if not self.logic:return
        self.refresh_from_source();self.changed.emit()

    def graph_changed(self):
        self.set_code(self.logic.source_text);self.refresh_tree();self.variable_panel.load(self.logic);self.show_properties(self.canvas.selected_nodes());self.refresh_compile_feedback('布局模式：拖动分区标题移动，拖动边框手柄调整范围；Esc 返回节点编辑。' if self.canvas.layout_mode else '文本与蓝图已同步；未接入的表达式保留在画布。');self.changed.emit();self.source_mode_changed.emit()

    def variables_changed(self):
        self.canvas.rebuild();self.set_code(self.logic.source_text);self.refresh_tree();self.variable_panel.refresh();self.refresh_compile_feedback('变量已更新。');self.changed.emit();self.source_mode_changed.emit()

    def filter_tree(self,*args):self.refresh_tree();self.refresh_library()

    def focus_function(self,index):
        section_id=self.functions.itemData(index)
        if not section_id or not self.logic or not self.logic.graph:return
        section=next((value for value in self.logic.graph.sections if value.id==section_id),None)
        if section:
            self.canvas.focus_section(section.id)
            item=self.canvas.node_items.get(section.id)
            if item:item.setSelected(True)

    def select_node(self,node_id):
        if not node_id:return
        self.canvas.select_node(node_id);self.canvas.setFocus()

    def show_properties(self,selected):
        if self.applying_properties:return
        if not self.flush_property_edits():
            self.canvas.rebuilding=True
            try:
                self.canvas.scene().clearSelection()
                if self.current_node in self.canvas.node_items:self.canvas.node_items[self.current_node].setSelected(True)
            finally:self.canvas.rebuilding=False
            return
        self.property_generation+=1;self.block_old_property_signals()
        self.property_scroll.setVisible(len(selected)==1 and bool(self.logic and self.logic.graph) and not self.focus_presentation)
        while self.form.rowCount():
            row=self.form.takeRow(0)
            for item in [row.labelItem,row.fieldItem]:
                if item and item.widget():
                    widget=item.widget();widget.hide();widget.setParent(None);widget.deleteLater()
        self.property_fields={};self.current_node=None;self.field_editor=None
        if len(selected)!=1 or not self.logic or not self.logic.graph:return
        node=self.logic.graph.all_nodes().get(selected[0])
        if not node:
            section=next((s for s in self.logic.graph.sections if s.id==selected[0]),None)
            if section:
                name=QLineEdit(section.function or '');typ=QLineEdit(section.fields.get('return_type') or 'None');self.form.addRow('函数名称',name);self.form.addRow('返回类型',typ)
                def commit():
                    def mutate(g):
                        from ..logic_refactoring import rename_function
                        rename_function(g,section.id,name.text(),typ.text())
                    self.canvas.edit('修改函数',mutate)
                name.editingFinished.connect(commit);typ.editingFinished.connect(commit)
                for link in section.root_links:
                    if link.role!='param':continue
                    param=section.nodes[link.target];field=QLineEdit(('$' if param.fields.get('reference') else '')+param.fields['name']+': '+param.fields['type']);self.form.addRow('参数',field)
                    def edit_param(p=param,f=field):
                        parts=f.text().split(':',1)
                        if len(parts)!=2:self.status.setText('参数格式：名称: 类型');return
                        from ..logic_refactoring import update_parameter
                        self.canvas.edit('修改参数',lambda g:update_parameter(g,section.id,p.id,parts[0].strip().lstrip('$'),parts[1].strip(),parts[0].strip().startswith('$')))
                    field.editingFinished.connect(edit_param)
                    remove=QPushButton('删除参数 '+param.fields['name']);self.form.addRow(remove)
                    def remove_param(_,pid=param.id):
                        from ..logic_refactoring import remove_function_parameter
                        self.canvas.edit('删除参数',lambda g:remove_function_parameter(g,section.id,pid))
                    remove.clicked.connect(remove_param)
                new_param=QLineEdit('value: Int');button=QPushButton('添加参数');self.form.addRow(new_param,button)
                def append_param():
                    parts=new_param.text().split(':',1)
                    if len(parts)==2:
                        from ..logic_refactoring import add_function_parameter
                        self.canvas.edit('添加参数',lambda g:add_function_parameter(g,section.id,parts[0].strip().lstrip('$'),parts[1].strip(),parts[0].strip().startswith('$')))
                button.clicked.connect(append_param)
            return
        self.current_node=node.id;self.form.addRow(QLabel(node_title(node.kind)))
        if node.kind!='cycle':
            hint=QLabel('输入结束后自动应用；Esc 可恢复尚未应用的内容。');hint.setWordWrap(True);hint.setObjectName('muted');self.form.addRow(hint)
        section=self.logic.graph.section_for_node(node.id)
        from ..logic_authoring import protected_workflow_node
        if protected_workflow_node(section,node.id):
            self.form.addRow(QLabel('此内部节点由计数循环的起点、终点和步长统一管理。'));return
        if node.fields.get('workflow_key')=='enum_value':
            from ..logic_authoring import enum_choices,set_enum_value
            choices=enum_choices(self.logic.graph);types=QComboBox();types.addItems(list(choices));types.setCurrentText(node.fields.get('type',''))
            value=child(section,node.id,'value');members=QComboBox();members.addItems(choices.get(types.currentText(),[]));members.setCurrentText(value.fields.get('name','') if value else '')
            self.form.addRow('枚举类型',types);self.form.addRow('枚举值',members)
            types.activated.connect(lambda _:self.canvas.edit('选择枚举类型',lambda g:set_enum_value(g,node.id,types.currentText(),choices[types.currentText()][0])))
            members.activated.connect(lambda _:self.canvas.edit('选择枚举值',lambda g:set_enum_value(g,node.id,types.currentText(),members.currentText())))
            return
        effective=child(section,node.id,'expression') if node.kind=='expression_statement' else child(section,node.id,'value') if node.fields.get('call_result') else node
        section=self.logic.graph.section_for_node(node.id)
        if node.fields.get('count_loop'):
            from ..logic_workflows import configure_counted_loop
            metadata=node.fields['count_loop'];self.form.addRow('计数变量',QLabel(metadata['index']+' · Int'))
            controls={}
            for key,label in [('start','起点（含）'),('end','终点（不含）'),('step','正步长')]:
                controls[key]=QLineEdit(str(metadata[key]));self.form.addRow(label,controls[key])
            def commit_range(auto=True):
                values={key:field.text() for key,field in controls.items()}
                def mutate(graph):
                    try:numbers={key:int(value) for key,value in values.items()}
                    except ValueError:raise ValueError('计数范围必须是整数。') from None
                    configure_counted_loop(graph,node.id,**numbers)
                self.queue_property_edit('修改计数范围',mutate,auto)
            for field in controls.values():self.bind_property_input(field,commit_range)
            return
        if node.kind in {'input_read','output_read','output_is_z'}:
            self.io_field_combo=QComboBox();self.io_field_combo.addItems(self.canvas.host_field_names(node.kind));current_field=str(node.fields.get('name',''))
            if current_field and self.io_field_combo.findText(current_field)<0:self.io_field_combo.addItem(current_field)
            self.io_field_combo.setCurrentText(current_field);self.io_field_combo.setToolTip('选择当前关卡中已有的引脚')
            self.form.addRow('输入引脚' if node.kind=='input_read' else '高阻字段' if node.kind=='output_is_z' else '输出引脚',self.io_field_combo)
            self.io_field_combo.activated.connect(lambda _,f=self.io_field_combo,n=node.id:self.schedule_io_field(n,f.currentText()))
        if node.kind=='binary':
            self.node_type_combo=QComboBox();self.node_type_combo.setEditable(True);self.node_type_combo.addItems(['自动推断']+available_types(self.logic.graph));self.node_type_combo.setCurrentText(str(node.fields.get('type') or '自动推断'));self.form.addRow('结果类型',self.node_type_combo)
            self.node_type_combo.activated.connect(lambda _,f=self.node_type_combo,n=node.id:self.schedule_node_result_type(n,f.currentText()))
        if node.kind in {'if','elif'}:
            button=QPushButton('添加 elif 分支');button.clicked.connect(lambda:self.canvas.edit('添加 elif',lambda g:add_elif(g,node.id)));self.form.addRow(button)
        if node.kind=='switch':
            from ..logic_graph import _syntax_from_graph
            from ..simplex_printer import _expression
            cases=[section.nodes[edge.target] for edge in children(section,node.id) if section.nodes[edge.target].kind=='case']
            table=QTableWidget(len(cases),2);table.setObjectName('switch_case_table');table.setHorizontalHeaderLabels(['分支','值']);table.verticalHeader().setVisible(False);table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch);table.setSelectionBehavior(QAbstractItemView.SelectRows);table.setMinimumHeight(min(260,70+len(cases)*32));table.blockSignals(True)
            for row,case in enumerate(cases):
                default=bool(case.fields.get('default'));branch=QTableWidgetItem('default' if default else 'case '+str(row+1));branch.setData(Qt.UserRole,None if default else case.id);table.setItem(row,0,branch)
                if default:value=''
                else:
                    from ..logic_authoring import child as first_child
                    value_node=first_child(section,case.id,'value');value=_expression(_syntax_from_graph(self.logic.graph,section,value_node.id)) if value_node else ''
                value_item=QTableWidgetItem(value)
                if default:value_item.setFlags(value_item.flags() & ~Qt.ItemIsEditable)
                table.setItem(row,1,value_item)
            table.blockSignals(False);table.itemChanged.connect(lambda item,s=node.id:self.schedule_switch_case_edit(s,item));self.switch_case_table=table;self.form.addRow('分支值',table)
            buttons=QWidget();buttons_layout=QHBoxLayout(buttons);buttons_layout.setContentsMargins(0,0,0,0)
            add=QPushButton('添加 case');remove=QPushButton('移除所选 case');buttons_layout.addWidget(add);buttons_layout.addWidget(remove);self.form.addRow(buttons)
            self.switch_add_button=add;self.switch_remove_button=remove
            add.clicked.connect(lambda:QTimer.singleShot(0,lambda s=node.id:self.add_switch_case(s)))
            remove.clicked.connect(lambda:QTimer.singleShot(0,lambda s=node.id,t=table:self.remove_switch_case_row(s,t)))
        structured_type=False
        if node.kind=='type_decl':
            definition=parse_type_definition(node.fields.get('text',''))
            if definition and definition[0] in {'struct','enum'}:
                structured_type=True;definition_kind,definition_name,entries=definition
                self.type_definition_name=QLineEdit(definition_name);self.form.addRow('类型名称',self.type_definition_name)
                if definition_kind=='struct':
                    self.type_definition_table=QTableWidget(len(entries),2);self.type_definition_table.setHorizontalHeaderLabels(['名称','类型']);self.type_definition_table.verticalHeader().setVisible(False);self.type_definition_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
                    type_choices=available_types(self.logic.graph)
                    def definition_type_combo(value):
                        combo=QComboBox();combo.setEditable(True);combo.addItems(type_choices);combo.setCurrentText(value);self.bind_property_input(combo,lambda auto:apply_definition(auto));return combo
                    for row,(field_name,field_type) in enumerate(entries):
                        self.type_definition_table.setItem(row,0,QTableWidgetItem(field_name));self.type_definition_table.setCellWidget(row,1,definition_type_combo(field_type))
                    self.type_definition_table.setMinimumHeight(min(300,70+len(entries)*30));self.form.addRow('结构字段',self.type_definition_table)
                else:
                    self.type_definition_table=QTableWidget(len(entries),1);self.type_definition_table.setHorizontalHeaderLabels(['枚举值']);self.type_definition_table.verticalHeader().setVisible(False);self.type_definition_table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
                    for row,member in enumerate(entries):self.type_definition_table.setItem(row,0,QTableWidgetItem(member))
                    self.type_definition_table.setMinimumHeight(min(300,70+len(entries)*30));self.form.addRow('枚举值',self.type_definition_table)
                buttons=QWidget();buttons_layout=QHBoxLayout(buttons);buttons_layout.setContentsMargins(0,0,0,0)
                self.type_definition_add_button=QPushButton('添加字段' if definition_kind=='struct' else '添加枚举值');self.type_definition_remove_button=QPushButton('移除所选');buttons_layout.addWidget(self.type_definition_add_button);buttons_layout.addWidget(self.type_definition_remove_button);self.form.addRow(buttons)
                self.type_definition_apply_button=QPushButton('应用类型定义');self.form.addRow(self.type_definition_apply_button);self.type_definition_apply_button.hide()
                def add_definition_entry():
                    self.type_definition_table.blockSignals(True)
                    row=self.type_definition_table.rowCount();self.type_definition_table.insertRow(row)
                    if definition_kind=='struct':
                        self.type_definition_table.setItem(row,0,QTableWidgetItem('field'+str(row+1)));self.type_definition_table.setCellWidget(row,1,definition_type_combo('Int'))
                    else:self.type_definition_table.setItem(row,0,QTableWidgetItem('value'+str(row+1)))
                    self.type_definition_table.blockSignals(False);apply_definition()
                self.type_definition_add_button.clicked.connect(add_definition_entry)
                self.type_definition_remove_button.clicked.connect(lambda:self.type_definition_table.removeRow(self.type_definition_table.currentRow()) if self.type_definition_table.currentRow()>=0 else None)
                def apply_definition(auto=True):
                    name=self.type_definition_name.text()
                    if definition_kind=='struct':
                        values=[]
                        for row in range(self.type_definition_table.rowCount()):
                            name_item=self.type_definition_table.item(row,0);type_combo=self.type_definition_table.cellWidget(row,1)
                            values.append((type_combo.currentText() if type_combo else '',name_item.text() if name_item else ''))
                    else:
                        values=[self.type_definition_table.item(row,0).text() if self.type_definition_table.item(row,0) else '' for row in range(self.type_definition_table.rowCount())]
                    def mutate(graph):
                        from ..logic_refactoring import rename_type
                        definition=parse_type_definition(graph.all_nodes()[node.id].fields.get('text',''))
                        if definition and name!=definition[1]:rename_type(graph,definition[1],name)
                        set_type_definition(graph,node.id,name,definition_kind,values)
                    self.queue_property_edit('修改类型定义',mutate,auto)
                self.bind_property_input(self.type_definition_name,apply_definition)
                self.type_definition_table.itemChanged.connect(lambda *_:apply_definition())
                self.type_definition_table.model().rowsRemoved.connect(lambda *_:apply_definition())
                self.type_definition_apply_button.clicked.connect(lambda:self.flush_property_edits())
        if effective and effective.kind=='call':
            callee=child(section,effective.id,'callee')
            called=function_name(section,effective) or ''
            if callee and callee.kind=='identifier' and called!='set_error':
                choices=[s.function for s in self.logic.graph.sections if s.function]+['str',*HOST_FUNCTIONS]
                field=QComboBox();field.setEditable(True);field.addItems(list(dict.fromkeys(choices)));field.setCurrentText(callee.fields.get('name',''));self.form.addRow('调用函数',field)
                self.call_function_combo=field
                field.activated.connect(lambda _,f=field,n=node.id:self.schedule_call_function(n,f.currentText()))
                field.lineEdit().editingFinished.connect(lambda f=field,n=node.id:self.schedule_call_function(n,f.currentText()))
            if is_ui_target_function(called):
                from ..logic_references import ui_arguments
                from ..ui_layout import UILayoutDocument
                from ..logic_authoring import children as edges_for
                import json
                arguments=[e for e in edges_for(section,effective.id) if e.role=='argument']
                if arguments:
                    address_node=section.nodes[arguments[0].target];targets=[]
                    try:
                        layout=UILayoutDocument.parse(self.level.text_document('ui.txt').text)
                        for widget in layout.widgets:
                            if not widget.export_id:continue
                            targets.append(widget.export_id)
                            if widget.kind=='table':targets.extend(f'{widget.export_id}[{r}][{c}]' for r,row in enumerate(widget.rows) for c in range(len(row)))
                    except ValueError:pass
                    picker=QComboBox();picker.setEditable(True);picker.addItems(targets);picker.setCurrentText(address_node.fields.get('value',address_node.fields.get('text','').strip('"`')));self.form.addRow('UI 目标',picker)
                    def choose_ui(_,p=picker,nid=address_node.id):
                        def mutate(g):
                            item=g.all_nodes()[nid];item.kind='string';item.fields['value']=p.currentText();item.fields.pop('text',None);item.fields.pop('ui_binding_unresolved',None)
                        self.canvas.edit('选择 UI 目标',mutate)
                    picker.activated.connect(choose_ui);picker.lineEdit().editingFinished.connect(lambda:choose_ui(0))
                    if address_node.fields.get('ui_binding_unresolved'):self.form.addRow(QLabel('UI 结构已改变，请重新选择目标。'))
            for i,edge in enumerate(e for e in children(section,effective.id) if e.role!='callee'):
                if i==0 and is_ui_target_function(called):continue
                arg=section.nodes[edge.target]
                if arg.kind=='bool':
                    field=QComboBox();field.addItems(['true','false']);field.setCurrentText(str(arg.fields.get('value','false')));self.form.addRow(self.canvas.argument_info(section,effective,edge)[0],field)
                    field.activated.connect(lambda _,a=arg,f=field:self.canvas.edit('修改布尔参数',lambda g:set_scalar_field(g,a.id,'value',f.currentText())))
                    continue
                if arg.kind in {'number','bool','string','identifier'}:
                    key=next((k for k in ['text','value','name'] if k in arg.fields),'text');field=QLineEdit(str(arg.fields.get(key,'')));self.form.addRow(self.canvas.argument_info(section,effective,edge)[0],field)
                    field.editingFinished.connect(lambda a=arg,f=field,k=key:self.canvas.edit('修改参数值',lambda g:set_scalar_field(g,a.id,k,f.text())))
                    if called=='ui_set_color' and i==1 and arg.kind=='number':
                        palette=QPushButton('选择 RGBA 颜色');palette.setToolTip('红、绿、蓝、透明度；数值格式为 0xRRGGBBAA。');self.form.addRow(palette)
                        palette.clicked.connect(lambda _,nid=arg.id:self.choose_ui_color(nid))
            if callee and callee.kind=='member':
                field=QLineEdit(callee.fields.get('name',''));self.form.addRow('方法名称',field)
                field.editingFinished.connect(lambda f=field,nid=callee.id:self.canvas.edit('修改方法',lambda g:set_scalar_field(g,nid,'name',f.text())))
                add=QPushButton('添加实参');self.form.addRow(add)
                def append_argument():
                    from ..logic_authoring import add_argument
                    self.canvas.edit('添加方法实参',lambda g:add_argument(g,effective.id))
                add.clicked.connect(append_argument)
        if node.kind=='member':
            base=child(section,node.id,'target')
            if base and base.kind=='identifier' and base.fields.get('name') in {'input','output'} and self.level.circuit:
                from ..host_context import describe_io
                try:
                    host=describe_io(resolve_level_io(self.level).circuit);items=host.inputs if base.fields['name']=='input' else host.outputs
                    choices=[f.name for f in items]+[f.name+'_'+extra for f in items for extra in f.extras]
                    picker=QComboBox();picker.setEditable(True);picker.addItems(choices);picker.setCurrentText(node.fields.get('name',''));self.form.addRow('电路字段',picker)
                    picker.currentTextChanged.connect(lambda text:self.canvas.edit('选择输入输出',lambda g:g.all_nodes()[node.id].fields.__setitem__('name',text)))
                except ValueError as error:self.form.addRow(QLabel(str(error)))
        if node.kind.endswith('_decl') and node.kind!='const_decl' and not structured_type:
            editor=QPlainTextEdit(node.fields.get('text',''));editor.setMinimumHeight(140);self.form.addRow('声明内容',editor);apply=QPushButton('应用声明');self.form.addRow(apply);apply.hide()
            def apply_declaration(auto=True):
                attached=any(link.target==node.id for link in section.root_links) or any(edge.target==node.id and section.nodes[edge.source].kind=='block' for edge in section.edges)
                text=editor.toPlainText();message=None if attached else '声明已修改，但节点仍是未连接草稿；请先连接白色执行线，代码才会写入源码。'
                self.queue_property_edit('修改声明',lambda g:g.all_nodes()[node.id].fields.__setitem__('text',text),auto,450,message)
            self.bind_property_input(editor,apply_declaration);apply.clicked.connect(lambda:self.flush_property_edits())
        if node.kind=='array':
            from ..logic_graph import _syntax_data_node
            from ..simplex_printer import _expression
            items=node.fields.get('items',[])
            self.array_length_input=QLineEdit(str(len(items)));self.form.addRow('长度',self.array_length_input)
            self.array_fill_mode=QComboBox();self.array_fill_mode.addItems(['全 0','自定义值']);self.form.addRow('初始填充',self.array_fill_mode)
            self.array_fill_value=QLineEdit('0');self.array_fill_value.setPlaceholderText('数字、U8 7、true、文本或其他表达式');self.form.addRow('填充值',self.array_fill_value)
            self.array_fill_mode.currentTextChanged.connect(lambda text:self.array_fill_value.setEnabled(text=='自定义值'));self.array_fill_value.setEnabled(False)
            self.generate_array_button=QPushButton('生成长度表格');self.form.addRow(self.generate_array_button)
            self.array_table=QTableWidget(len(items),2);self.array_table.setHorizontalHeaderLabels(['索引','值']);self.array_table.verticalHeader().setVisible(False);self.array_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch);self.array_table.setSelectionBehavior(QAbstractItemView.SelectRows)
            self.array_table.blockSignals(True)
            for row,item in enumerate(items):
                index_item=QTableWidgetItem(str(row));index_item.setFlags(index_item.flags() & ~Qt.ItemIsEditable);self.array_table.setItem(row,0,index_item)
                self.array_table.setItem(row,1,QTableWidgetItem(_expression(_syntax_data_node(item))))
            self.array_table.blockSignals(False);self.array_table.setMinimumHeight(min(320,70+len(items)*30));self.form.addRow('数组值',self.array_table)
            self.apply_array_button=QPushButton('应用数组');self.form.addRow(self.apply_array_button);self.apply_array_button.hide()
            def generate_array_table():
                try:length=int(self.array_length_input.text())
                except ValueError:self.status.setText('数组长度必须是整数。');return
                if not 0<=length<=4096:self.status.setText('数组长度必须在 0 到 4096 之间。');return
                fill=self.array_fill_value.text() if self.array_fill_mode.currentText()=='自定义值' else '0'
                parsed_fill=parse_simplex('var __array_fill = '+fill)
                if not parsed_fill.program or parsed_fill.diagnostics:self.status.setText('数组填充值表达式无效。');return
                self.array_table.blockSignals(True);self.array_table.setRowCount(length)
                for row in range(length):
                    index_item=QTableWidgetItem(str(row));index_item.setFlags(index_item.flags() & ~Qt.ItemIsEditable);self.array_table.setItem(row,0,index_item);self.array_table.setItem(row,1,QTableWidgetItem(fill))
                self.array_table.blockSignals(False);self.array_table.setMinimumHeight(min(320,70+length*30))
                apply_array()
            self.generate_array_button.clicked.connect(generate_array_table)
            def apply_array(auto=True):
                values=[self.array_table.item(row,1).text() if self.array_table.item(row,1) else '' for row in range(self.array_table.rowCount())]
                self.queue_property_edit('修改数组',lambda graph:set_array_values(graph,node.id,values),auto)
            self.array_table.itemChanged.connect(lambda *_:apply_array())
            self.apply_array_button.clicked.connect(lambda:self.flush_property_edits())
        if node.kind=='struct_literal':
            from ..logic_graph import _syntax_from_graph
            from ..simplex_printer import _expression
            field_nodes=[section.nodes[edge.target] for edge in children(section,node.id) if edge.role=='field' and section.nodes[edge.target].kind=='field']
            self.struct_type_input=QLineEdit(str(node.fields.get('type','')));self.struct_type_input.setPlaceholderText('输入结构类型名称');self.form.addRow('结构类型',self.struct_type_input)
            self.struct_fields_table=QTableWidget(len(field_nodes),3);self.struct_fields_table.setHorizontalHeaderLabels(['类型','名称','值']);self.struct_fields_table.verticalHeader().setVisible(False);self.struct_fields_table.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch);self.struct_fields_table.setSelectionBehavior(QAbstractItemView.SelectRows)
            type_choices=available_types(self.logic.graph)
            def struct_type_combo(value):
                combo=QComboBox();combo.setEditable(True);combo.addItems(type_choices);combo.setCurrentText(value);self.bind_property_input(combo,lambda auto:apply_struct(auto));return combo
            for row,field_node in enumerate(field_nodes):
                value_node=child(section,field_node.id,'value')
                if value_node and value_node.kind in {'cast','type_construct'}:
                    field_type=str(value_node.fields.get('type',''))
                    inner=child(section,value_node.id,'value');value=_expression(_syntax_from_graph(self.logic.graph,section,inner.id)) if inner else ''
                else:
                    field_type=self.canvas.node_type(section,field_node.id) if value_node else 'Int'
                    value=_expression(_syntax_from_graph(self.logic.graph,section,value_node.id)) if value_node else ''
                self.struct_fields_table.setItem(row,0,QTableWidgetItem(field_type));self.struct_fields_table.setCellWidget(row,0,struct_type_combo(field_type))
                self.struct_fields_table.setItem(row,1,QTableWidgetItem(str(field_node.fields.get('name',''))))
                self.struct_fields_table.setItem(row,2,QTableWidgetItem(value))
            self.struct_fields_table.setMinimumHeight(min(300,70+len(field_nodes)*30));self.form.addRow('字段值',self.struct_fields_table)
            buttons=QWidget();buttons_layout=QHBoxLayout(buttons);buttons_layout.setContentsMargins(0,0,0,0)
            self.struct_add_field_button=QPushButton('添加字段');self.struct_remove_field_button=QPushButton('移除所选字段');buttons_layout.addWidget(self.struct_add_field_button);buttons_layout.addWidget(self.struct_remove_field_button);self.form.addRow(buttons)
            self.struct_apply_button=QPushButton('应用结构');self.form.addRow(self.struct_apply_button);self.struct_apply_button.hide()
            def add_struct_field():
                row=self.struct_fields_table.rowCount();self.struct_fields_table.insertRow(row);self.struct_fields_table.setItem(row,0,QTableWidgetItem('Int'));self.struct_fields_table.setCellWidget(row,0,struct_type_combo('Int'));self.struct_fields_table.setItem(row,1,QTableWidgetItem('field'+str(row+1)));self.struct_fields_table.setItem(row,2,QTableWidgetItem('0'))
            self.struct_add_field_button.clicked.connect(add_struct_field)
            self.struct_remove_field_button.clicked.connect(lambda:self.struct_fields_table.removeRow(self.struct_fields_table.currentRow()) if self.struct_fields_table.currentRow()>=0 else None)
            def apply_struct(auto=True):
                type_name=self.struct_type_input.text()
                fields=[]
                for row in range(self.struct_fields_table.rowCount()):
                    type_combo=self.struct_fields_table.cellWidget(row,0);field_type=self.struct_fields_table.item(row,0);name=self.struct_fields_table.item(row,1);value=self.struct_fields_table.item(row,2)
                    fields.append((type_combo.currentText() if type_combo else field_type.text() if field_type else '',name.text() if name else '',value.text() if value else ''))
                self.queue_property_edit('修改结构字段',lambda graph:set_struct_fields(graph,node.id,type_name,fields),auto)
            self.bind_property_input(self.struct_type_input,apply_struct)
            self.struct_fields_table.itemChanged.connect(lambda *_:apply_struct())
            self.struct_fields_table.model().rowsRemoved.connect(lambda *_:apply_struct())
            self.struct_apply_button.clicked.connect(lambda:self.flush_property_edits())
        if node.kind=='raw_expression':
            from ..simplex_printer import _expression
            from ..logic_graph import _syntax_from_graph
            editor=QPlainTextEdit(_expression(_syntax_from_graph(self.logic.graph,section,node.id)));editor.setMaximumHeight(160);self.form.addRow('表达式内容',editor)
            button=QPushButton('应用表达式');self.form.addRow(button);button.hide()
            def replace_expression(auto=True):
                text=editor.toPlainText()
                def mutate(g):
                    parsed=parse_simplex('var __value = '+text)
                    if not parsed.program or parsed.diagnostics:raise ValueError('表达式语法无效。')
                    target=g.section_for_node(node.id);syntax=parsed.program.statements[0].children[0];new_id=_insert(target,syntax,node.x,node.y);new=target.nodes.pop(new_id);new.id=node.id;target.nodes[node.id]=new
                    target.edges[:]=[e for e in target.edges if e.source!=node.id]
                    for edge in target.edges:
                        if edge.source==new_id:edge.source=node.id
                self.queue_property_edit('修改表达式',mutate,auto,450)
            self.bind_property_input(editor,replace_expression);button.clicked.connect(lambda:self.flush_property_edits())
        if effective:
            for edge in children(section,effective.id):
                value=section.nodes[edge.target]
                if effective.kind in {'input_read','output_read','output_is_z'} and edge.role=='target':continue
                if effective.kind=='concat' and edge.role in {'left','right'}:continue
                if effective.kind=='to_text' and edge.role in {'argument','arg'}:continue
                if effective.kind=='call' and edge.role in {'argument','arg'}:continue
                if not value.fields.get('implicit_default') or value.kind not in {'number','bool','string','identifier'} or edge.role=='callee':continue
                key=next((k for k in ['text','value','name'] if k in value.fields),'text');field=QLineEdit(str(value.fields.get(key,'')))
                label={'left':'A','right':'B'}.get(edge.role,'引脚 '+edge.role) if effective.kind in {'binary','concat'} else '引脚 '+edge.role
                self.form.addRow(label,field)
                field.editingFinished.connect(lambda n=value,k=key,f=field:self.canvas.edit('修改引脚值',lambda g:set_scalar_field(g,n.id,k,f.text())))
        for key,value in node.fields.items():
            if key in HIDDEN_FIELDS or (key=='op' and node.kind=='concat') or (key=='name' and node.kind in {'input_read','output_read','output_is_z','cycle'}) or (key=='type' and node.kind in {'var','let','global_var','const_decl','binary','struct_literal'}) or (key=='text' and node.kind.endswith('_decl') and node.kind!='const_decl'):continue
            if isinstance(value,(list,dict)):
                self.form.addRow(key,QLabel(f'结构化数据 · {len(value)} 项'))
                continue
            if key=='op':
                field=QComboBox();field.setEditable(True);field.addItems(['+','-','*','/','%','==','!=','<','<=','>','>=','&&','||','&','|','^','<<','>>'] if node.kind=='binary' else ['=','+=','-=','*=','/=','%='] if node.kind=='assign' else ['!','-','+','~']);field.setCurrentText(str(value))
            elif key=='type' and node.kind in {'cast','type_construct'}:
                field=QComboBox();field.setEditable(True);field.addItems(available_types(self.logic.graph));field.setCurrentText(str(value));self.type_value_combo=field
            elif key=='value' and node.kind in {'bool','test_result'}:
                field=QComboBox();field.addItems(['true','false'] if node.kind=='bool' else ['pass','win','fail']);field.setCurrentText(str(value))
            else:
                field=QLineEdit('' if value is None else str(value))
            label='高阻字段' if key=='name' and node.kind=='output_is_z' else '字段' if key=='name' and node.kind in {'input_read','output_read'} else '运算类型' if key=='op' else key
            self.form.addRow(label,field);self.property_fields[key]=field
            self.bind_property_input(field,lambda auto,k=key:self.queue_scalar_field(k,auto))
            if self.field_editor is None:self.field_editor=field

    def schedule_switch_case_edit(self,switch_id,item):
        table=self.switch_case_table
        if item.column()!=1 or item.tableWidget() is not table or table is None:return
        branch=table.item(item.row(),0);case_id=branch.data(Qt.UserRole) if branch else None
        if not case_id:return
        text=item.text()
        QTimer.singleShot(0,lambda:self.commit_switch_case(switch_id,case_id,text))

    def commit_switch_case(self,switch_id,case_id,text):
        if not self.logic:return
        if not self.canvas.edit('修改 case 值',lambda g:set_switch_case_value(g,case_id,text)):
            self.show_properties([switch_id])
        else:self.canvas.select_node(switch_id)

    def add_switch_case(self,switch_id):
        if self.canvas.edit('添加 case',lambda g:add_case(g,switch_id)):self.canvas.select_node(switch_id)

    def schedule_call_function(self,node_id,name):
        QTimer.singleShot(0,lambda:self.choose_call_function(node_id,name))

    def schedule_node_result_type(self,node_id,type_name):
        QTimer.singleShot(0,lambda:self.set_node_result_type(node_id,type_name))

    def schedule_io_field(self,node_id,name):
        QTimer.singleShot(0,lambda:self.set_io_field(node_id,name))

    def set_io_field(self,node_id,name):
        if not self.logic:return
        if self.canvas.edit('选择输入输出引脚',lambda g:g.all_nodes()[node_id].fields.__setitem__('name',name)):self.canvas.select_node(node_id)

    def set_node_result_type(self,node_id,type_name):
        if not self.logic:return
        def mutate(graph):
            node=graph.all_nodes()[node_id]
            from ..logic_authoring import protected_workflow_node
            if protected_workflow_node(graph.section_for_node(node_id),node_id):raise ProjectError('此内部节点的类型由计数循环统一管理。')
            if type_name=='自动推断':node.fields.pop('type',None)
            else:node.fields['type']=type_name
        if self.canvas.edit('修改结果类型',mutate):self.canvas.select_node(node_id)

    def choose_call_function(self,node_id,name):
        if not self.logic or not name:return
        section=self.logic.graph.section_for_node(node_id)
        node=section.nodes.get(node_id) if section else None
        if node is None:return
        effective=child(section,node.id,'expression') if node.kind=='expression_statement' else child(section,node.id,'value') if node.fields.get('call_result') else node
        callee=child(section,effective.id,'callee') if effective else None
        current_count=sum(1 for edge in children(section,effective.id) if edge.role=='argument') if effective else 0
        if callee and callee.fields.get('name')==name and current_count==infer_call_parameter_count(self.logic.graph,node_id,name):return
        def mutate(graph):
            section=graph.section_for_node(node_id);node=section.nodes[node_id]
            effective=child(section,node.id,'expression') if node.kind=='expression_statement' else child(section,node.id,'value') if node.fields.get('call_result') else node
            callee=child(section,effective.id,'callee') if effective else None
            if not callee:raise ProjectError('函数调用缺少函数名称节点。')
            callee.fields['name']=name
            set_call_argument_count(graph,node_id,infer_call_parameter_count(graph,node_id,name))
            if node.fields.get('call_result'):
                from ..logic_graph import _infer_graph_type
                if _infer_graph_type(graph,section,effective.id,graph.variables)=='None':raise ProjectError('此函数没有返回值，请使用“调用函数”节点。')
        if self.canvas.edit('选择函数',mutate):self.canvas.select_node(node_id)

    def choose_ui_color(self,node_id):
        logic=self.logic;node=logic.graph.all_nodes().get(node_id) if logic and logic.graph else None
        if not node:return
        try:value=int(str(node.fields.get('value','4294967295')),0)&0xffffffff
        except ValueError:value=0xffffffff
        color=QColor(value>>24&255,value>>16&255,value>>8&255,value&255)
        selected=QColorDialog.getColor(color,self,'选择 UI 颜色',QColorDialog.ShowAlphaChannel)
        if selected.isValid() and self.logic is logic and node_id in logic.graph.all_nodes():
            value=(selected.red()<<24)|(selected.green()<<16)|(selected.blue()<<8)|selected.alpha()
            self.canvas.edit('修改 UI 颜色',lambda g:set_scalar_field(g,node_id,'value',f'0x{value:08X}'))

    def apply_array_values(self,node_id,values):
        if not self.logic:return
        if self.canvas.edit('修改数组',lambda g:set_array_values(g,node_id,values)):self.canvas.select_node(node_id)
        else:self.show_properties([node_id])

    def apply_struct_values(self,node_id,type_name,fields):
        if not self.logic:return
        if self.canvas.edit('修改结构字段',lambda g:set_struct_fields(g,node_id,type_name,fields)):self.canvas.select_node(node_id)
        else:self.show_properties([node_id])

    def apply_type_definition(self,node_id,name,kind,entries):
        if not self.logic:return
        def mutate(graph):
            from ..logic_refactoring import rename_type
            node=graph.all_nodes()[node_id];definition=parse_type_definition(node.fields.get('text',''))
            if definition and name!=definition[1]:rename_type(graph,definition[1],name)
            set_type_definition(graph,node_id,name,kind,entries)
        if self.canvas.edit('修改类型定义',mutate):self.canvas.select_node(node_id)
        else:self.show_properties([node_id])

    def remove_switch_case_row(self,switch_id,table):
        row=table.currentRow();branch=table.item(row,0) if row>=0 else None
        case_id=branch.data(Qt.UserRole) if branch else None
        if not case_id:
            self.status.setText('请选择一个非默认 case。');return
        if self.canvas.edit('移除 case',lambda g:remove_switch_case(g,switch_id,case_id)):self.canvas.select_node(switch_id)

    def commit_field(self,key):
        if not self.current_node or key not in self.property_fields or not self.logic:return
        field=self.property_fields[key];value=field.currentText() if isinstance(field,QComboBox) else field.text();node_id=self.current_node
        def mutate(graph):set_scalar_field(graph,node_id,key,value)
        try:changed=self.logic.apply_graph_edit('修改语法节点',mutate)
        except ProjectError as error:
            self.status.setText(str(error));self.canvas.rebuild();self.show_properties([node_id]);return
        if changed:
            self.canvas.rebuild();self.graph_changed()

    def layout_changed(self):self.logic.mark_layout_changed();self.changed.emit()

    def select_compiler(self,automatic):
        if not self.level:return
        project=self.level.project
        folder=None if automatic else QFileDialog.getExistingDirectory(self,'选择原版编译器目录')
        if not automatic:
            if not folder:return
            if not compiler_file(folder):
                self.status.setText('该目录缺少 compile.dll 或 compile_real.dll。')
                return
        previous=project.config.pop('compiler_game',None)
        if folder:project.config['compiler_game']=folder
        try:project.save_config()
        except OSError as error:
            project.config.pop('compiler_game',None)
            if previous:project.config['compiler_game']=previous
            self.status.setText(str(error));return
        self.check_records.clear()
        self.refresh_compile_feedback()
        self.status.setText('当前编译器：'+str(compiler_file(project_compiler(project)) or '未找到'))

    def check(self):
        if not self.check_button.isEnabled():return
        self.capture_view()
        if not self.logic or not self.logic.can_edit_graph:return
        try:
            effective=script_for_level(self.level,self.logic.source_text)
            source=effective.source;host=build_context(resolve_level_io(self.level).circuit)
            game=project_compiler(self.level.project)
            self.check_serial+=1;token=(self.check_serial,self.check_identity(),self.check_token(source,host,game))
            job=BlueprintCheckJob(token,0,'',source,host,game);self.jobs[token]=job
            self.latest_checks[token[1]]=token
            job.signals.finished.connect(self.check_finished);self.check_button.setEnabled(False);self.status.setText('原版编译器正在检查'+('共享脚本 '+effective.origin if effective.shared else '')+'…')
            QThreadPool.globalInstance().start(job)
        except Exception as error:self.status.setText('无法启动编译检查：'+str(error))

    def check_finished(self,token,result):
        job=self.jobs.pop(token,None)
        if job is None or self.latest_checks.get(token[1])!=token:return
        self.check_records[token[1]]=(token[2],result)
        if token[1]==self.check_identity():self.refresh_compile_feedback()

    def check_identity(self):
        return (str(self.level.project.manifest),self.level.id) if self.level else None

    def current_check_fingerprint(self):
        if not self.logic or not self.level:return None
        host=build_context(resolve_level_io(self.level).circuit)
        game=project_compiler(self.level.project)
        return self.check_token(script_for_level(self.level,self.logic.source_text).source,host,game)

    def add_diagnostic(self,file,line,column,message):
        row=QTreeWidgetItem([f'{file}:{line}',message]);row.setData(0,Qt.UserRole,(file,line,column));row.setToolTip(0,'双击或按 Enter 定位源码');self.diagnostics.addTopLevelItem(row)

    def refresh_compile_feedback(self,sync_message='文本与蓝图已同步。'):
        if not self.logic:return
        self.code.set_error_lines([])
        self.diagnostics.clear()
        for diagnostic in self.logic.last_diagnostics:
            self.add_diagnostic('test.si',diagnostic.span.start_line,diagnostic.span.start_column,diagnostic.message)
        editable=self.logic.can_edit_graph
        self.check_button.setEnabled(editable)
        if self.logic.parse_status!='current':
            self.code.set_error_lines(diagnostic.span.start_line for diagnostic in self.logic.last_diagnostics)
            self.logic.compile_status='unchecked';self.status.setText('无法解析 test.si；蓝图保持上一次有效状态并标记为过期。');return
        try:
            current=self.current_check_fingerprint()
        except Exception:current=None
        identity=self.check_identity();running=self.latest_checks.get(identity)
        if running in self.jobs and running[2]==current:
            self.check_button.setEnabled(False);self.status.setText('原版编译器正在检查…');return
        record=self.check_records.get(identity)
        if current is None or not record or record[0]!=current:
            self.logic.compile_status='unchecked';self.status.setText(sync_message+'原版编译未检查。');return
        result=record[1];self.logic.compile_status=result.status
        if result.status in {'compile_error','runtime_incompatible'}:
            self.code.set_error_lines(problem.line for problem in result.diagnostics if problem.file=='test.si' and problem.severity=='error')
        text={'ok':'原版编译通过，已知加载兼容检查通过；游戏运行行为仍需验收。','compile_error':'原版编译错误；双击诊断定位源码。','runtime_incompatible':'原版加载不兼容；双击诊断定位源码。','compiler_missing':'未找到原版 compile.dll；状态为未检查。','timeout':'原版编译超时。','compiler_crash':'原版编译器异常。'}.get(result.status,'原版编译检查：'+result.status)
        if result.status=='ok' and result.diagnostics:text='原版编译通过；加载兼容性有警告，请查看诊断。'
        self.status.setText(sync_message+text)
        for diagnostic in result.diagnostics:self.add_diagnostic(diagnostic.file,diagnostic.line,1,diagnostic.message)

    def jump_diagnostic(self,item,column=0):
        location=item.data(0,Qt.UserRole)
        if not location:return
        file,line,column=location
        if file!='test.si':self.source_location_requested.emit(file,line,column);return
        self.source_tabs.show();self.source_tabs.setCurrentIndex(0)
        cursor=self.code.textCursor();cursor.movePosition(QTextCursor.Start);cursor.movePosition(QTextCursor.Down,QTextCursor.MoveAnchor,max(0,line-1))
        cursor.movePosition(QTextCursor.Right,QTextCursor.MoveAnchor,min(max(0,column-1),len(cursor.block().text())))
        self.code.setTextCursor(cursor);self.code.setFocus();self.code.centerCursor()

    @staticmethod
    def check_token(source,host,game):
        return hashlib.sha256((source+host+game).encode()).hexdigest()

    def undo(self):
        if self.has_pending_properties:self.discard_property_edits();return
        if self.logic and self.logic.undo():self.refresh_from_source();self.changed.emit()

    def redo(self):
        if not self.flush_property_edits():return
        if self.logic and self.logic.redo():self.refresh_from_source();self.changed.emit()
