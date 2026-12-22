"""Blueprint library, typed properties, generated source and diagnostics."""
from pathlib import Path
import copy
from ..compiler_paths import project_compiler
from PySide6.QtCore import Qt,QTimer,QThreadPool,Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QLineEdit,QSplitter,QListWidget,QListWidgetItem,
    QScrollArea,QFormLayout,QComboBox,QCheckBox,QTreeWidget,QTreeWidgetItem,QTabWidget,QMenu,QInputDialog,QFileDialog,QWidgetAction)
from .message_box import EditorMessageBox as QMessageBox
from .blueprint_canvas import BlueprintCanvas,default_properties
from .blueprint_jobs import BlueprintCheckJob
from .script import CodeEditor
from .property_controls import IntegerLineEdit,ChoiceComboBox
from ..blueprint.model import BlueprintDocument,Variable,new_id,semantic_fingerprint
from ..blueprint.registry import DEFINITIONS,node_definition
from ..blueprint.analysis import node_ports
from ..blueprint.templates import make_empty_blueprint,make_adder_blueprint
from ..project import ProjectError
from ..simplex import build_context
from ..inherited_io import resolve_level_io

TYPES=['Int']+[f'U{i}' for i in [1,2,4,8,16,32,64]]+['Bool','Str']

class BlueprintPage(QWidget):
    changed=Signal();source_mode_changed=Signal()
    def __init__(self,parent=None):
        super().__init__(parent);self.level=None;self.workspace=None;self.logic=None;self.context=None;self.updating=False;self.property_fields={};self.jobs={};self.serial=0;self.result=None
        root=QVBoxLayout(self);root.setContentsMargins(0,0,0,0);bar=QHBoxLayout()
        self.mode_label=QLabel('手写 Simplex');bar.addWidget(self.mode_label)
        self.template=ChoiceComboBox();self.template.addItems(['空白逻辑','8 位加法示例']);bar.addWidget(self.template)
        self.enable_button=QPushButton('启用蓝图…');self.enable_button.clicked.connect(lambda:self.enable_blueprint());bar.addWidget(self.enable_button)
        self.handwritten_button=QPushButton('转为手写…');self.handwritten_button.clicked.connect(self.confirm_handwritten);bar.addWidget(self.handwritten_button)
        self.check_button=QPushButton('生成并检查');self.check_button.clicked.connect(self.check);bar.addWidget(self.check_button)
        choose=QPushButton('编译器目录…');choose.clicked.connect(self.choose_compiler);bar.addWidget(choose);bar.addStretch();root.addLayout(bar)
        self.status=QLabel('蓝图生成原版 Simplex，运行行为在游戏中验证。');self.status.setWordWrap(True);root.addWidget(self.status)
        split=QSplitter();root.addWidget(split,1);left=QWidget();left.setMaximumWidth(250);left.setMinimumWidth(165);lb=QVBoxLayout(left)
        self.functions=ChoiceComboBox();self.functions.currentIndexChanged.connect(self.switch_function);lb.addWidget(self.functions)
        self.search=QLineEdit();self.search.setPlaceholderText('搜索节点…');self.search.textChanged.connect(self.filter_library);lb.addWidget(self.search)
        self.library=QListWidget();self.library.itemClicked.connect(lambda item:self.canvas.begin_placement(item.data(Qt.UserRole)));lb.addWidget(self.library)
        variables=QPushButton('新建局部变量…');variables.clicked.connect(self.new_variable);lb.addWidget(variables);split.addWidget(left)
        center=QWidget();cb=QVBoxLayout(center);cb.setContentsMargins(0,0,0,0);row=QHBoxLayout()
        self.canvas=BlueprintCanvas();self.canvas.document_changed.connect(self.document_changed);self.canvas.selection_changed.connect(self.show_properties)
        self.canvas.context_menu_requested.connect(self.context_menu);self.canvas.diagnostic.connect(self.status.setText);self.canvas.active_graph_changed.connect(self.active_graph_changed)
        for title,slot in [('适合画布',self.canvas.fit_all),('撤销',self.undo),('重做',self.redo),('删除',self.canvas.delete_selection),('编组',self.canvas.group_selection)]:
            button=QPushButton(title);button.clicked.connect(slot);row.addWidget(button)
        row.addStretch();cb.addLayout(row);vertical=QSplitter(Qt.Vertical);vertical.addWidget(self.canvas)
        tabs=QTabWidget();self.code=CodeEditor();self.code.setReadOnly(True);self.code.cursorPositionChanged.connect(self.code_location)
        self.diagnostics=QTreeWidget();self.diagnostics.setHeaderLabels(['位置','说明']);self.diagnostics.itemActivated.connect(self.jump_diagnostic)
        tabs.addTab(self.code,'生成的 Simplex（只读）');tabs.addTab(self.diagnostics,'诊断');vertical.addWidget(tabs);vertical.setSizes([570,230]);cb.addWidget(vertical);split.addWidget(center)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setMinimumWidth(235);scroll.setMaximumWidth(340)
        self.properties_body=QWidget();self.properties_body.setObjectName('panel');self.form=QFormLayout(self.properties_body);scroll.setWidget(self.properties_body);split.addWidget(scroll);split.setSizes([190,810,280])
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.setInterval(180);self.timer.timeout.connect(self.update_preview)
    def load_document(self,level,workspace):
        self.capture_view();self.timer.stop();self.level=level;self.workspace=workspace;self.logic=level.logic if level else None
        self.functions.blockSignals(True);self.functions.clear();self.context=None
        if self.logic and isinstance(self.logic.blueprint,BlueprintDocument):
            self.functions.addItem('全部函数','')
            for g in sorted(self.logic.blueprint.graphs.values(),key=lambda g:g.function!='get_input'):
                self.functions.addItem('获取测试输入' if g.function=='get_input' else '检查测试输出',g.id)
        stored=workspace.views.get('blueprint_views',{}).get(level.id,{}) if workspace and level else {}
        index=self.functions.findData(stored.get('graph_id'))
        if index>=0:self.functions.setCurrentIndex(index)
        self.functions.blockSignals(False);self.refresh_context();self.switch_function()
        if self.canvas.graph and 'scale' in stored:
            self.canvas.resetTransform();self.canvas.scale(stored['scale'],stored['scale']);self.canvas.centerOn(*stored.get('center',[0,0]))
    def refresh_context(self):
        self.context=None
        if self.logic:
            try:self.context=self.logic.context()
            except (ValueError,OSError) as error:self.status.setText(str(error))
        enabled=bool(self.logic and self.logic.mode=='blueprint' and not self.logic.readonly_reason and self.context)
        self.library.setEnabled(enabled);self.canvas.setEnabled(enabled);self.check_button.setEnabled(enabled);self.functions.setEnabled(enabled)
        self.properties_body.setEnabled(enabled)
        self.enable_button.setEnabled(bool(self.logic and not self.logic.readonly_reason));self.handwritten_button.setEnabled(enabled)
        self.mode_label.setText('蓝图 → Simplex' if enabled else '手写 Simplex / 蓝图未启用')
        if self.logic and self.logic.readonly_reason:self.status.setText(self.logic.readonly_reason)
        self.filter_library()
        if enabled:self.canvas.context=self.context;self.canvas.rebuild();self.timer.start()
    def switch_function(self,*args):
        if self.logic and isinstance(self.logic.blueprint,BlueprintDocument) and self.context and self.functions.currentData() is not None:
            graph_id=self.functions.currentData() or None
            if self.canvas.logic is not self.logic or self.canvas.context is not self.context:
                self.canvas.load_document(self.logic,self.context,graph_id);self.canvas.fit_all()
            else:self.canvas.set_focus_graph(graph_id)
            self.show_properties([])
        else:self.canvas.load_document(None,None);self.show_properties([])
        self.filter_library()
    def active_graph_changed(self,graph_id):
        index=self.functions.findData(graph_id)
        if index>=0:
            self.functions.blockSignals(True);self.functions.setCurrentIndex(index);self.functions.blockSignals(False)
        self.filter_library()
    def filter_library(self,*args):
        self.library.clear();text=self.search.text().strip().lower()
        for kind,d in DEFINITIONS.items():
            if kind in {'entry_input','entry_check'}:continue
            if self.canvas.graph and self.canvas.graph.function=='get_input' and (kind.startswith('ui_') or kind in {'set_error','input_field','output_field','output_is_z','return_result'}):continue
            if self.canvas.graph and self.canvas.graph.function=='check_output' and kind=='return_input':continue
            label=f'{d.category} · {d.title}'
            if text and text not in label.lower() and text not in kind:continue
            item=QListWidgetItem(label);item.setData(Qt.UserRole,kind);self.library.addItem(item)
    def enable_blueprint(self,confirmed=False):
        if not self.logic:return
        try:
            context=self.logic.context();template=make_empty_blueprint(context)
            if self.template.currentIndex()==1:
                ins=[f for f in context.io.inputs if f.width==8];outs=[f for f in context.io.outputs if f.width==8]
                tables=[t for t in context.ui_targets.values() if t.kind=='table' and len(t.columns)>=2 and min(t.columns[:2])>=2]
                if len(ins)!=2 or len(outs)!=1 or not tables:raise ProjectError('加法模板需要两个 8 位输入、一个 8 位输出和至少两行两列的 UI 表格，请先在其他页面建立。')
                template=make_adder_blueprint(context,ins[0].component_id,ins[1].component_id,outs[0].component_id,tables[0].id)
            if not confirmed:
                answer=QMessageBox.question(self,'启用蓝图','将保留当前 test.si 原字节备份，并从所选模板创建蓝图；不会自动还原原脚本。已有活动蓝图也将被所选模板替换。继续？',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
                if answer!=QMessageBox.Yes:return
            self.logic.enable_blueprint(template,confirmed=True);self.load_document(self.level,self.workspace);self.update_preview();self.changed.emit();self.source_mode_changed.emit()
        except (ValueError,OSError) as error:self.status.setText(str(error))
    def confirm_handwritten(self):
        if QMessageBox.question(self,'转为手写','以当前生成代码作为手写脚本，并保留非活动蓝图草稿？',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:self.use_handwritten()
    def use_handwritten(self):
        try:self.logic.use_handwritten();self.refresh_context();self.changed.emit();self.source_mode_changed.emit()
        except (ValueError,OSError) as error:self.status.setText(str(error))
    def document_changed(self):self.timer.start();self.changed.emit()
    def capture_view(self):
        if self.workspace and self.level and self.canvas.graph:
            center=self.canvas.mapToScene(self.canvas.viewport().rect().center())
            self.workspace.views.setdefault('blueprint_views',{})[self.level.id]={'graph_id':self.canvas.focus_graph_id or '','scale':self.canvas.transform().m11(),'center':[center.x(),center.y()]}
    def update_preview(self):
        self.timer.stop()
        if not self.logic or self.logic.mode!='blueprint' or self.logic.readonly_reason:return
        try:self.context=self.logic.context();self.result=self.logic.generate(self.context)
        except (ValueError,OSError) as error:self.status.setText(str(error));return
        self.diagnostics.clear()
        for d in self.result.diagnostics:
            item=QTreeWidgetItem([d.code,d.message]);item.setData(0,Qt.UserRole,(d.graph_id,d.node_id,d.port_id));self.diagnostics.addTopLevelItem(item)
        if self.result.source is not None:
            self.code.blockSignals(True);self.code.setPlainText(self.result.source);self.code.blockSignals(False);self.status.setText('已生成 Simplex；尚未通过本次原版编译检查。')
        else:self.status.setText('蓝图存在错误；生成代码未更新，请查看诊断。')
    def check_identity(self):
        return (str(self.level.project.manifest),self.level.id,semantic_fingerprint(self.logic.blueprint),self.logic.context().fingerprint) if self.level and self.logic and isinstance(self.logic.blueprint,BlueprintDocument) else None
    def check(self):
        self.update_preview()
        if not self.result or self.result.source is None:return
        try:
            token=self.check_identity();game=project_compiler(self.level.project)
            job=BlueprintCheckJob(token,self.logic.history.revision,self.context.fingerprint,self.result.source,build_context(resolve_level_io(self.level).circuit),game)
            self.serial+=1;self.jobs[self.serial]=job;job.signals.finished.connect(self.check_finished);self.check_button.setEnabled(False);self.status.setText('原版编译器正在独立进程中检查…');QThreadPool.globalInstance().start(job)
        except (ValueError,OSError) as error:self.status.setText(str(error))
    def check_finished(self,token,result):
        self.jobs={serial:job for serial,job in self.jobs.items() if job.token!=token}
        try:current=self.check_identity()
        except (ValueError,OSError):return
        if token!=current:
            self.check_button.setEnabled(bool(self.logic and self.logic.mode=='blueprint' and not any(j.token==current for j in self.jobs.values())));return
        self.check_button.setEnabled(True);self.status.setText({'ok':'原版编译通过，已知加载兼容检查通过；实际电路和 UI 行为仍需在游戏中验证。','runtime_incompatible':'原版加载不兼容，请查看诊断。','compiler_missing':'未找到原版编译器。','timeout':'编译超时。','compiler_crash':'编译器进程异常。'}.get(result.status,'原版编译检查：'+result.status))
        if result.status=='ok' and result.diagnostics:self.status.setText('原版编译通过；加载兼容性有警告，请查看诊断。')
        for d in result.diagnostics:
            span=next((s for s in (self.result.spans if self.result else []) if s.start_line<=d.line<=s.end_line),None)
            item=QTreeWidgetItem([f'test.si:{d.line}',d.message]);item.setData(0,Qt.UserRole,(span.graph_id,span.node_id,span.port_id) if span else None);self.diagnostics.addTopLevelItem(item)
    def choose_compiler(self):
        path=QFileDialog.getExistingDirectory(self,'选择含 compile.dll 的原版游戏目录')
        if path and self.level:self.level.project.config['compiler_game']=path;self.level.project.save_config();self.status.setText('编译器：'+path)
    def jump_diagnostic(self,item,column=0):
        value=item.data(0,Qt.UserRole)
        if value and value[0]:self.functions.setCurrentIndex(self.functions.findData(value[0]));self.canvas.focus_node(value[1],value[2])
    def code_location(self):
        if not self.result:return
        line=self.code.textCursor().blockNumber()+1;span=next((s for s in self.result.spans if s.start_line<=line<=s.end_line),None)
        if span:self.functions.setCurrentIndex(self.functions.findData(span.graph_id));self.canvas.focus_node(span.node_id,span.port_id)
    def context_menu(self,position,source):
        menu=QMenu(self);self.node_menu=menu;self.node_menu_search=QLineEdit();self.node_menu_search.setPlaceholderText('搜索节点…')
        search_action=QWidgetAction(menu);search_action.setDefaultWidget(self.node_menu_search);menu.addAction(search_action);actions=[]
        for kind,d in DEFINITIONS.items():
            if kind.startswith('entry_'):continue
            if source:
                item=self.canvas.port_item(*source)
                if item:
                    from ..blueprint.model import Node
                    try:ports=node_ports(Node('preview',kind,default_properties(kind,self.canvas.graph,self.context)),self.canvas.graph,self.context)
                    except ValueError:continue
                    if not any(p.direction!=source[1] and p.type==item.port.type for p in ports):continue
            action=menu.addAction(d.title);actions.append((action,(d.title+kind).lower()))
            def choose(checked=False,k=kind):menu.close();QTimer.singleShot(0,lambda:self.canvas.begin_placement(k,source))
            action.triggered.connect(choose)
        self.node_menu_search.textChanged.connect(lambda text:[a.setVisible(text.lower() in label) for a,label in actions])
        self.node_menu_search.returnPressed.connect(lambda:next((a for a,label in actions if a.isVisible()),search_action).trigger())
        menu.popup(self.canvas.mapToGlobal(self.canvas.mapFromScene(position)));self.node_menu_search.setFocus()
    def new_variable(self):
        if not self.canvas.graph:return
        name,ok=QInputDialog.getText(self,'局部变量','显示名称')
        if not ok:return
        typ,ok=QInputDialog.getItem(self,'局部变量','类型',TYPES,0,False)
        if ok:
            v=Variable(new_id(),name,typ);self.logic.history.apply('新建变量',lambda:self.canvas.graph.variables.update({v.id:v}));self.document_changed();self.show_properties(self.canvas.selected_nodes())
    def show_properties(self,selected):
        self.updating=True
        while self.form.count():
            item=self.form.takeAt(0)
            if item.widget():item.widget().deleteLater()
        self.property_fields={}
        if len(selected)!=1 or not self.canvas.graph:self.updating=False;return
        node=self.canvas.graph.nodes[selected[0]];nid=node.id;self.form.addRow(QLabel(node_definition(node.kind).title))
        disabled=QCheckBox('禁用（仅未使用节点可安全禁用）');disabled.setChecked(node.disabled);disabled.toggled.connect(lambda v:self.set_property(nid,'disabled',v));self.form.addRow(disabled)
        def combo(key,title,options,current):
            field=ChoiceComboBox()
            for label,value in options:field.addItem(label,value)
            index=field.findData(current);field.setCurrentIndex(index);field.currentIndexChanged.connect(lambda i,k=key,f=field:self.set_property(nid,k,f.currentData()))
            self.form.addRow(title,field);self.property_fields[key]=field
        if node.kind in {'const','arithmetic','bitwise','compare','convert','select','reroute'}:
            numeric=['Int']+[f'U{i}' for i in range(1,65)];types=TYPES if node.kind in {'const','select','reroute','compare'} else numeric
            combo('type','数据类型',[(v,v) for v in types],node.properties.get('type','Int'))
        if node.kind in {'convert','to_text'}:combo('from_type','输入类型',[(v,v) for v in TYPES],node.properties.get('from_type','Int'))
        choices={'arithmetic':['+','-','*','/','%'],'bitwise':['&','|','^','<<','>>','~'],'compare':['==','!=','<','<=','>','>='],'boolean':['and','or','not']}
        if node.kind in choices:combo('op','运算',[(v,v) for v in choices[node.kind]],node.properties.get('op',choices[node.kind][0]))
        if node.kind=='return_result':combo('result','返回',[(v,v) for v in ['pass','win','fail']],node.properties.get('result','pass'))
        if node.kind.startswith('local_'):combo('variable','局部变量',[(v.name+' · '+v.type,v.id) for v in self.canvas.graph.variables.values()],node.properties.get('variable'))
        if node.kind in {'branch','merge'}:
            key='merge' if node.kind=='branch' else 'branch';kind=key
            combo(key,'配对节点',[('无（分支直接返回）',None)]+[(node_definition(n.kind).title+' · '+n.id[:6],n.id) for n in self.canvas.graph.nodes.values() if n.kind==kind],node.properties.get(key))
        if node.kind in {'input_field','output_field','output_is_z'}:
            fields=self.context.io.inputs if node.kind=='input_field' else self.context.io.outputs
            opts=[('待选择',{})]+[(f'{f.name} · U{f.width}',{'component_id':f.component_id,'direction':f.direction,'width':f.width}) for f in fields]
            combo('binding','实际接口',opts,node.properties.get('binding',{}))
        elif node.kind.startswith('ui_'):
            opts=[('待选择',{})]
            for target in self.context.ui_targets.values():
                if node.kind=='ui_text' and target.kind not in {'text','table'}:continue
                opts.append((target.id,{'export_id':target.id,'kind':target.kind}))
                if target.kind=='table':
                    for row,cols in enumerate(target.columns):
                        for col in range(cols):opts.append((f'{target.id}[{row}][{col}]',{'export_id':target.id,'kind':target.kind,'row':row,'column':col}))
            combo('binding','UI 目标',opts,node.properties.get('binding',{}))
        try:ports=node_ports(node,self.canvas.graph,self.context)
        except ValueError:ports=[]
        fields=[('value',node.properties.get('type','Int'))] if node.kind=='const' else [(p.name,p.type) for p in ports if p.direction=='in' and p.type!='Exec']
        if node.kind=='comment':fields=[('text','Str')]
        for key,typ in fields:
            if any(e.target==(nid,key) for e in self.canvas.graph.edges):self.form.addRow(key,QLabel('已连接 · '+typ));continue
            value=node.properties.get(key,'' if typ=='Str' else False if typ=='Bool' else 0)
            if typ=='Bool':
                field=QCheckBox();field.setChecked(bool(value));field.toggled.connect(lambda val,k=key:self.set_property(nid,k,val))
            elif typ=='Int' or typ.startswith('U'):
                maximum=(1<<int(typ[1:]))-1 if typ.startswith('U') else (1<<63)-1;minimum=0 if typ.startswith('U') else -(1<<63)
                field=IntegerLineEdit(minimum,maximum,key);field.setText(str(value));field.editingFinished.connect(lambda k=key,f=field:self.numeric_property(nid,k,f))
            else:
                field=QLineEdit(str(value));field.editingFinished.connect(lambda k=key,f=field:self.set_property(nid,k,f.text()))
            self.form.addRow(key+' · '+typ,field);self.property_fields[key]=field
        self.updating=False
    def numeric_property(self,nid,key,field):
        if self.updating:return
        try:self.set_property(nid,key,field.value())
        except ValueError as error:self.status.setText(str(error))
    def set_property(self,nid,key,value):
        if self.updating or nid not in self.canvas.graph.nodes:return
        node=self.canvas.graph.nodes[nid]
        if (node.disabled if key=='disabled' else node.properties.get(key))==value:return
        def edit():
            if key=='disabled':node.disabled=bool(value)
            else:node.properties[key]=copy.deepcopy(value)
            if key=='type' and node.kind=='const':node.properties['value']='' if value=='Str' else False if value=='Bool' else 0
        self.logic.history.apply('修改节点属性',edit);self.canvas.rebuild();self.canvas.focus_node(nid);self.show_properties([nid]);self.document_changed()
    def undo(self):self.canvas.undo();self.show_properties(self.canvas.selected_nodes())
    def redo(self):self.canvas.redo();self.show_properties(self.canvas.selected_nodes())
