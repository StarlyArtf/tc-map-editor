from __future__ import annotations
import json
import os
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QKeySequence, QUndoStack, QTextCursor
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QDialog,QVBoxLayout,QHBoxLayout,
    QLabel,QPushButton,QLineEdit,QFileDialog,QSplitter,QTreeWidget,QTreeWidgetItem,
    QTabWidget,QStackedWidget,QScrollArea,QFormLayout,QSpinBox,QComboBox,QCheckBox,QGroupBox,
    QTableWidget,QTableWidgetItem,QListWidget,QInputDialog,QFrame,QSizePolicy)
from .theme import STYLE, icon, ACCENT, MUTED
from .branding import application_icon
from .message_box import EditorMessageBox as QMessageBox
from .canvas import CircuitView
from .designer import UIDesigner
from .script import CodeEditor
from .property_controls import SizeSelector, BackgroundSelector, ChoiceComboBox
from ..preview import PreviewProject
from ..runtime_paths import session_path
from .. import __version__


def label(text,kind='muted'):
    widget=QLabel(text);widget.setObjectName(kind);return widget


def button(text,callback,primary=False,icon_name=None):
    widget=QPushButton(text);widget.clicked.connect(callback)
    if primary:widget.setObjectName('primary')
    if icon_name:widget.setIcon(icon(icon_name))
    return widget


class WelcomeDialog(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent);self.project=None
        self.setWindowTitle('开始使用 · TC 关卡编辑器');self.setMinimumSize(860,560)
        self.setStyleSheet(STYLE)
        layout=QHBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0)
        left=QWidget();left.setObjectName('panel');left.setFixedWidth(280)
        column=QVBoxLayout(left);column.setContentsMargins(29,36,29,28)
        column.addWidget(label('TC 关卡编辑器','title'));column.addWidget(label('桌面工作台 / 界面预览'))
        column.addSpacing(35)
        for title,desc in [('工程','组织你的关卡和资源'),('电路','在画布上搭建初始布局'),('底部 UI','设计关卡的显示面板'),('脚本','编写 Simplex 测试逻辑')]:
            column.addWidget(label(title,'section'));desc_label=label(desc);desc_label.setWordWrap(True);column.addWidget(desc_label);column.addSpacing(11)
        column.addStretch();column.addWidget(label('独立窗口 · 面向原版'))
        layout.addWidget(left)
        right=QWidget();form=QVBoxLayout(right);form.setContentsMargins(30,35,30,27);form.setSpacing(14)
        form.addWidget(label('从一个关卡目录开始','title'))
        tip=label('选择游戏的 campaign 根目录，预览关卡列表与编辑流程。');tip.setWordWrap(True);form.addWidget(tip)
        form.addSpacing(8);form.addWidget(label('游戏关卡根目录','section'))
        browse_row=QHBoxLayout();self.path=QLineEdit();self.path.setPlaceholderText('例如：Turing Complete / campaign')
        browse_row.addWidget(self.path);browse_row.addWidget(button('浏览…',self.browse));form.addLayout(browse_row)
        note=label('此版本用于检查界面：扫描目录和文本，不修改游戏文件；电路与 UI 使用示例布局。');note.setWordWrap(True);form.addWidget(note)
        self.result=label('');self.result.setWordWrap(True);form.addWidget(self.result)
        form.addWidget(button('创建预览工程',self.scan,True,'folder'))
        form.addSpacing(18);line=QFrame();line.setFrameShape(QFrame.HLine);line.setStyleSheet('color:#3b485c');form.addWidget(line)
        form.addWidget(label('也可以先体验工作台','section'))
        form.addWidget(button('浏览示例工程',self.example,icon_name='node'))
        form.addWidget(button('打开已保存的预览工程…',self.open_existing,icon_name='folder'))
        form.addStretch();form.addWidget(label('预览工程单独保存为 .tcpreview.json'))
        layout.addWidget(right,1)

    def browse(self):
        path=QFileDialog.getExistingDirectory(self,'选择游戏关卡根目录')
        if path:self.path.setText(path)
    def scan(self):
        try:self.project=PreviewProject.scan(Path(self.path.text()));self.accept()
        except (ValueError,OSError) as error:self.result.setText(str(error))
    def example(self):self.project=PreviewProject.example();self.accept()
    def open_existing(self):
        path,_=QFileDialog.getOpenFileName(self,'打开预览工程','','预览工程 (*.tcpreview.json)')
        if path:
            try:self.project=PreviewProject.load(path);self.accept()
            except (ValueError,OSError,KeyError,TypeError) as error:self.result.setText(str(error))


class EditorWindow(QMainWindow):
    def __init__(self,settings_path=None):
        super().__init__();self.setWindowTitle('TC 关卡编辑器 · 界面预览');self.resize(1530,960);self.setMinimumSize(1060,660)
        screen=QApplication.primaryScreen()
        if screen:
            area=screen.availableGeometry()
            self.resize(min(1530,max(1060,area.width()-40)),min(960,max(660,area.height()-70)))
        self.setWindowIcon(application_icon());self.setStyleSheet(STYLE)
        self.settings_path=Path(settings_path) if settings_path else session_path('TCLevelEditorPreview')
        self.project=None;self.current_level=None;self.updating=False;self.dirty=False;self.discard_on_close=False
        self.undo_stack=QUndoStack(self);self.undo_stack.cleanChanged.connect(lambda *_:None)
        self.make_actions();self.make_menu()
        base=QWidget();root=QVBoxLayout(base);root.setContentsMargins(0,0,0,0);root.setSpacing(0);self.setCentralWidget(base)
        header=QWidget();header.setObjectName('workspaceHeader');h=QHBoxLayout(header);h.setContentsMargins(16,12,16,12);h.setSpacing(12)
        logo=QLabel();logo.setPixmap(application_icon().pixmap(29,29));h.addWidget(logo)
        self.project_title=label('TC 关卡编辑器','title');h.addWidget(self.project_title)
        self.preview_badge=label('界面预览','badge');h.addWidget(self.preview_badge);h.addStretch()
        h.addWidget(button('切换工程',self.choose_project,icon_name='folder'));h.addWidget(button('保存预览工程',self.save_project,True,'save'))
        export_btn=QPushButton('导出关卡');export_btn.setEnabled(False);export_btn.setToolTip('原版文件格式导出将在后续阶段接入。');h.addWidget(export_btn)
        root.addWidget(header)
        self.notice=label('示例工程：可以调整界面中的布局与内容，保存为预览工程；原版电路导入、导出和编译检查尚未接入。','notice');self.notice.setWordWrap(True);root.addWidget(self.notice)
        self.splitter=QSplitter();root.addWidget(self.splitter,1)
        self.make_tree()
        content=QWidget();content_layout=QVBoxLayout(content);content_layout.setContentsMargins(0,0,0,0);content_layout.setSpacing(0)
        docbar=QWidget();docbar.setObjectName('workspaceHeader');docrow=QHBoxLayout(docbar);docrow.setContentsMargins(16,11,16,11)
        self.doc_title=label('关卡选择','title');self.doc_title.setStyleSheet('font-size:16px; font-weight:600;');docrow.addWidget(self.doc_title)
        self.doc_path=label('campaign / main');docrow.addWidget(self.doc_path);docrow.addStretch();self.doc_type=label('地图','badge');docrow.addWidget(self.doc_type);content_layout.addWidget(docbar)
        self.workspace=QTabWidget();self.workspace.setDocumentMode(True);self.workspace.currentChanged.connect(self.tab_changed)
        content_layout.addWidget(self.workspace,1)
        self.make_circuit_page();self.make_properties();self.make_designer();self.make_script_page();self.make_files_page();self.make_blueprint_page()
        self.problems=QTreeWidget();self.problems.setHeaderLabels(['状态','说明']);self.problems.setColumnWidth(0,100);self.problems.setMaximumHeight(95);self.problems.hide();content_layout.addWidget(self.problems)
        self.splitter.addWidget(content);self.splitter.setSizes([250,1280])
        status=self.statusBar();self.state_label=label('就绪');status.addWidget(self.state_label)
        self.coords=label('');status.addPermanentWidget(self.coords);status.addPermanentWidget(label('原版格式后端待接入'))
        self.refresh_status()

    def make_actions(self):
        def action(text,callback,shortcut=None,ico=None):
            a=QAction(icon(ico) if ico else icon('node'),text,self);a.triggered.connect(callback)
            if shortcut:a.setShortcut(QKeySequence(shortcut))
            return a
        self.new_action=action('新建工程…',self.choose_project,'Ctrl+N','folder')
        self.open_action=action('打开预览工程…',self.open_project,'Ctrl+O','folder')
        self.save_action=action('保存预览工程',self.save_project,'Ctrl+S','save')
        self.export_action=action('导出到原版关卡目录…',lambda:None);self.export_action.setEnabled(False)
        self.undo_action=self.undo_stack.createUndoAction(self,'撤销');self.undo_action.setShortcut(QKeySequence.Undo)
        self.redo_action=self.undo_stack.createRedoAction(self,'重做');self.redo_action.setShortcut(QKeySequence.Redo)

    def make_menu(self):
        menu=self.menuBar().addMenu('工程');menu.addActions([self.new_action,self.open_action,self.save_action]);menu.addSeparator();menu.addAction(self.export_action);menu.addSeparator();menu.addAction('退出',self.close)
        menu=self.menuBar().addMenu('关卡');menu.addAction('新建关卡…',self.new_level);menu.addAction('复制当前关卡…',self.duplicate_level);menu.addAction('重命名标题…',self.rename_level);menu.addSeparator();menu.addAction('删除当前关卡…',self.delete_level)
        menu=self.menuBar().addMenu('编辑');menu.addActions([self.undo_action,self.redo_action])
        menu=self.menuBar().addMenu('视图');menu.addAction('适合画布',lambda:self.circuit_view.fit_all());menu.addAction('显示 / 隐藏问题面板',lambda:self.problems.setVisible(not self.problems.isVisible()))
        menu=self.menuBar().addMenu('帮助');menu.addAction('预览版本说明',self.about)

    def make_tree(self):
        panel=QWidget();panel.setObjectName('panel');panel.setMinimumWidth(210);panel.setMaximumWidth(400)
        l=QVBoxLayout(panel);l.setContentsMargins(12,13,12,12);l.setSpacing(9)
        row=QHBoxLayout();row.addWidget(label('工程资源','section'));row.addStretch();add=button('+',self.new_level);add.setFixedWidth(30);row.addWidget(add);l.addLayout(row)
        self.search=QLineEdit();self.search.setPlaceholderText('搜索关卡名称或 ID');self.search.textChanged.connect(self.filter_tree);l.addWidget(self.search)
        self.tree=QTreeWidget();self.tree.setHeaderHidden(True);self.tree.setIndentation(14);self.tree.setContextMenuPolicy(Qt.CustomContextMenu);self.tree.customContextMenuRequested.connect(self.tree_menu);self.tree.itemClicked.connect(self.tree_clicked);l.addWidget(self.tree,1)
        self.level_count=label('');l.addWidget(self.level_count);l.addWidget(button('新建关卡',self.new_level,icon_name='plus'));self.splitter.addWidget(panel)

    def make_circuit_page(self):
        page=QWidget();l=QVBoxLayout(page);l.setContentsMargins(0,0,0,0);l.setSpacing(0)
        bar=QWidget();bar.setObjectName('workspaceHeader');r=QHBoxLayout(bar);r.setContentsMargins(13,8,13,8)
        r.addWidget(label('选择 / 拖动','section'));r.addSpacing(6)
        fit=button('适合画布',lambda:self.circuit_view.fit_all(),icon_name='fit');r.addWidget(fit)
        r.addWidget(button('撤销',lambda:self.undo_stack.undo()));r.addWidget(button('重做',lambda:self.undo_stack.redo()))
        for title,tip in [('连线','真实引脚与布线后端将在后续阶段接入。'),('旋转','元件方向编辑将在电路格式后端接入后提供。')]:
            pending=QPushButton(title);pending.setEnabled(False);pending.setToolTip(tip);r.addWidget(pending)
        self.snap=QCheckBox('网格吸附');self.snap.setChecked(True);self.snap.toggled.connect(lambda v:setattr(self.circuit_view,'snap',v));r.addWidget(self.snap);r.addStretch();self.zoom_label=label('100%');r.addWidget(self.zoom_label);l.addWidget(bar)
        split=QSplitter();l.addWidget(split,1)
        self.circuit_view=CircuitView(self.undo_stack);self.circuit_view.node_selected.connect(self.inspect_node);self.circuit_view.level_requested.connect(self.open_level);self.circuit_view.changed.connect(self.mark_dirty);self.circuit_view.zoom_changed.connect(lambda n:self.zoom_label.setText(f'{n}%'));self.circuit_view.cursor_changed.connect(lambda text:self.coords.setText(text))
        split.addWidget(self.circuit_view)
        side=QWidget();side.setObjectName('panel');side.setMinimumWidth(245);side.setMaximumWidth(330);sl=QVBoxLayout(side);sl.setContentsMargins(14,10,14,13)
        sl.addWidget(label('元件库','section'));self.palette_filter=QComboBox();self.palette_filter.addItems(['地图与开发者元件','普通逻辑元件','输入 / 输出']);self.palette_filter.currentIndexChanged.connect(self.fill_palette);sl.addWidget(self.palette_filter)
        self.palette=QListWidget();self.palette.setMaximumHeight(260);self.palette.itemDoubleClicked.connect(self.add_palette_node);sl.addWidget(self.palette)
        hint=label('双击添加到画布中央');hint.setStyleSheet('font-size:11px; color:#8398b0;');sl.addWidget(hint)
        sl.addSpacing(8);sl.addWidget(label('选中元件','section'));self.inspector_empty=label('在画布上选择一个元件\n以编辑它的预览属性。');self.inspector_empty.setWordWrap(True);sl.addWidget(self.inspector_empty)
        form=QFormLayout();form.setSpacing(10);self.node_fields={}
        for key,name in [('title','显示名称'),('id','元件 / 关卡 ID'),('x','位置 X'),('y','位置 Y')]:
            f=QSpinBox() if key in ('x','y') else QLineEdit()
            if isinstance(f,QSpinBox):f.setRange(-100000,100000);f.editingFinished.connect(lambda k=key:self.edit_node(k))
            else:f.editingFinished.connect(lambda k=key:self.edit_node(k))
            if key=='id':f.setReadOnly(True)
            self.node_fields[key]=f;form.addRow(name,f)
        sl.addLayout(form);sl.addSpacing(9);self.node_hint=label('连线表现为示例解锁关系。\n原版引脚与布线后端后续接入。');self.node_hint.setWordWrap(True);sl.addWidget(self.node_hint);sl.addStretch()
        split.addWidget(side);split.setSizes([920,270]);self.workspace.addTab(page,'电路');self.fill_palette()
        l.addWidget(label('中键 / 空格拖动平移     滚轮缩放     框选多个元件     双击关卡节点打开关卡','notice'))

    def fill_palette(self,*args):
        if not hasattr(self,'palette'):return
        self.palette.clear()
        options=[['关卡节点','常量 ON','AND 解锁门','OR 解锁门','开发者输入','开发者输出','固定输入 / 输出'],
                 ['AND','OR','NOT','XOR','NAND','加法器','多路选择器','寄存器'],['1 位输入','8 位输入','1 位输出','8 位输出','屏幕','键盘']]
        self.palette.addItems(options[self.palette_filter.currentIndex()])
    def palette_names(self):return [self.palette.item(i).text() for i in range(self.palette.count())]
    def add_palette_node(self,item):
        text=item.text()
        if text=='关卡节点':
            ids=[l.id for l in self.project.levels if l.id!='main'];identifier,ok=QInputDialog.getItem(self,'添加关卡节点','关联工程中的关卡',ids,editable=False)
            if ok:
                if identifier in self.circuit_view.nodes:self.message('此关卡已有节点，请先移动已有节点。');return
                self.circuit_view.add_node(self.project.level(identifier).title,'level',identifier)
        else:self.circuit_view.add_node(text,'input' if '输入' in text else 'output' if '输出' in text else 'gate')

    def inspect_node(self,data):
        self.selected_node=data;self.updating=True
        self.inspector_empty.setVisible(data is None)
        for key,field in self.node_fields.items():
            field.setEnabled(data is not None)
            if isinstance(field,QSpinBox):field.setValue(round(data.get(key,0)) if data else 0)
            else:field.setText(str(data.get(key,'')) if data else '')
        self.updating=False
    def edit_node(self,key):
        if self.updating or not getattr(self,'selected_node',None):return
        d=self.selected_node;field=self.node_fields[key]
        if key in ('x','y'):
            x=field.value() if key=='x' else d['x']
            y=field.value() if key=='y' else d['y']
            self.circuit_view.move_node(d['id'],x,y)
        elif key!='id':d[key]=field.text();self.circuit_view.nodes[d['id']].update();self.mark_dirty()

    def make_properties(self):
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.NoFrame);body=QWidget();l=QVBoxLayout(body);l.setContentsMargins(24,18,24,25);l.setSpacing(16)
        l.addWidget(label('关卡基本信息','title'));l.addWidget(label('编辑预览工程中的配置。原版 meta.txt 的保留式写入将在格式层接入。'))
        columns=QHBoxLayout();left=QGroupBox('标识与类型');form=QFormLayout(left);form.setSpacing(13)
        self.prop_id=QLineEdit();self.prop_id.setReadOnly(True);form.addRow('关卡 ID',self.prop_id)
        self.prop_title=QLineEdit();self.prop_title.textEdited.connect(self.update_properties);form.addRow('显示标题',self.prop_title)
        self.prop_kind=ChoiceComboBox();self.prop_kind.setObjectName('kindSelector')
        for name,value in [('组合逻辑','combinational'),('时序逻辑','sequential'),('计算机架构','architecture'),
                           ('其他 / 特殊','misc'),('元件工坊','foundry'),('指令集测试','isa_test'),
                           ('架构预览（内部）','preview_architecture'),('工坊预览（内部）','preview_foundry')]:
            self.prop_kind.addItem(f'{name} ({value})',value)
        self.prop_kind.setToolTip('对应 meta.txt 的 kind，决定原版游戏处理关卡的方式。运算、逻辑门、入门属于分类。')
        self.prop_kind.currentIndexChanged.connect(self.update_properties);form.addRow('关卡类型 kind',self.prop_kind)
        columns.addWidget(left,3)
        right=QGroupBox('画布与测试');f=QFormLayout(right);f.setSpacing(13)
        self.prop_size=SizeSelector();self.prop_size.valueChanged.connect(self.update_properties);f.addRow('编辑区域大小',self.prop_size)
        self.prop_background=BackgroundSelector();self.prop_background.valueChanged.connect(self.update_properties);f.addRow('背景',self.prop_background)
        self.prop_score=QCheckBox('不记录评分');self.prop_score.toggled.connect(self.update_properties);f.addRow('评分设置',self.prop_score);columns.addWidget(right,2);l.addLayout(columns)
        group=QGroupBox('关卡说明');gl=QVBoxLayout(group);self.description=CodeEditor();self.description.setMinimumHeight(150);self.description.textChanged.connect(self.update_properties);gl.addWidget(self.description);l.addWidget(group)
        group=QGroupBox('可用元件预算 · 示例表单');gl=QVBoxLayout(group);self.budget=QTableWidget(5,3);self.budget.setHorizontalHeaderLabels(['元件','允许数量','说明']);self.budget.horizontalHeader().setStretchLastSection(True)
        for row,values in enumerate([['com_add','-1','不限数量'],['com_constant','-1','常量'],['com_mux','-1','多路选择'],['com_cc_input','-1','自定义输入'],['com_cc_output','-1','自定义输出']]):
            for col,value in enumerate(values):self.budget.setItem(row,col,QTableWidgetItem(value))
        self.budget.setMaximumHeight(205);gl.addWidget(self.budget);self.budget.setEditTriggers(QTableWidget.NoEditTriggers);l.addWidget(group);l.addStretch();scroll.setWidget(body);self.workspace.addTab(scroll,'关卡属性')

    def update_properties(self,*args):
        if self.updating or not self.current_level:return
        level=self.current_level;level.title=self.prop_title.text();level.kind=self.prop_kind.currentData();level.size=self.prop_size.value();level.background=self.prop_background.value();level.no_score=self.prop_score.isChecked();level.description=self.description.toPlainText();self.doc_title.setText(level.title);self.mark_dirty()

    def make_designer(self):
        self.designer=UIDesigner();self.designer.changed.connect(self.mark_dirty);self.workspace.addTab(self.designer,'底部 UI')

    def make_script_page(self):
        page=QWidget();l=QVBoxLayout(page);l.setContentsMargins(0,0,0,0);l.setSpacing(0)
        bar=QWidget();bar.setObjectName('workspaceHeader');r=QHBoxLayout(bar);r.setContentsMargins(14,9,14,9);r.addWidget(label('test.si','section'));r.addWidget(label('Simplex'))
        r.addStretch();self.find_input=QLineEdit();self.find_input.setPlaceholderText('查找脚本…');self.find_input.setMaximumWidth(230);self.find_input.returnPressed.connect(self.find_script);r.addWidget(self.find_input);r.addWidget(button('查找',self.find_script));r.addWidget(button('检查脚本',self.check_script,True,'play'));l.addWidget(bar)
        self.script_editor=CodeEditor();self.script_editor.textChanged.connect(self.script_changed);l.addWidget(self.script_editor,1)
        l.addWidget(label('语法着色与编辑已可用；原版编译器尚未接入，检查按钮会显示当前状态。','notice'));self.workspace.addTab(page,'测试脚本')
    def find_script(self):
        term=self.find_input.text()
        if term and not self.script_editor.find(term):
            cursor=self.script_editor.textCursor();cursor.movePosition(QTextCursor.Start);self.script_editor.setTextCursor(cursor);self.script_editor.find(term)
    def script_changed(self):
        if not self.updating and self.current_level:self.current_level.script=self.script_editor.toPlainText();self.mark_dirty()
    def check_script(self):
        self.problems.clear();self.problems.addTopLevelItem(QTreeWidgetItem(['未接入','原版 Simplex 编译器尚未接入；当前版本仅提供脚本编辑和语法着色。']));self.problems.show();self.state_label.setText('编译检查尚未接入')
    def problem_text(self):return '\n'.join(self.problems.topLevelItem(i).text(1) for i in range(self.problems.topLevelItemCount()))

    def make_files_page(self):
        page=QWidget();l=QVBoxLayout(page);l.setContentsMargins(14,14,14,14);l.addWidget(label('关卡相关文件','title'));l.addWidget(label('文本编辑保存到预览工程，不回写原始游戏目录。'))
        split=QSplitter();self.file_list=QListWidget();self.file_list.setMaximumWidth(220);self.file_list.currentTextChanged.connect(self.open_related);split.addWidget(self.file_list)
        self.file_editor=CodeEditor();self.file_editor.textChanged.connect(self.related_changed);split.addWidget(self.file_editor);l.addWidget(split,1);self.workspace.addTab(page,'相关文件')
    def open_related(self,name):
        if not self.current_level:return
        old=self.updating;self.updating=True;self.related_name=name
        self.file_editor.setPlainText(self.current_level.files.get(name,''));self.updating=old
    def related_changed(self):
        if not self.updating and self.current_level and getattr(self,'related_name',''):
            self.current_level.files[self.related_name]=self.file_editor.toPlainText();self.mark_dirty()

    def make_blueprint_page(self):
        page=QWidget();l=QVBoxLayout(page);l.setContentsMargins(60,40,60,40);l.addStretch();l.addWidget(label('蓝图逻辑','title'));l.addWidget(label('预留入口','badge'))
        text=label('未来在这里用节点和连线编写关卡逻辑。\n当前逻辑来源仍是 Simplex 测试脚本，蓝图功能尚未实现。');text.setWordWrap(True);l.addWidget(text);l.addSpacing(22)
        b=button('前往测试脚本',lambda:self.workspace.setCurrentIndex(3),True);b.setMaximumWidth(180);l.addWidget(b);l.addStretch();self.workspace.addTab(page,'蓝图')

    def load_project(self,project):
        self.project=project;self.project_title.setText(project.name);self.dirty=False;self.refresh_tree();self.open_level(project.active_level if any(l.id==project.active_level for l in project.levels) else project.levels[0].id)
        self.dirty=False;self.refresh_status()
        self.notice.setText(('目录预览：仅扫描关卡列表和文本，电路与 UI 为示例布局；所有编辑只保存到预览工程。' if project.source else '示例工程：可以调整布局与内容并保存；原版电路格式导入、导出和编译检查尚未接入。'))

    def refresh_tree(self):
        self.tree.blockSignals(True);self.tree.clear();root=QTreeWidgetItem([self.project.name]);root.setIcon(0,icon('folder'));self.tree.addTopLevelItem(root)
        map_group=QTreeWidgetItem(['关卡选择']);root.addChild(map_group);level_group=QTreeWidgetItem(['游戏关卡']);root.addChild(level_group)
        for level in self.project.levels:
            item=QTreeWidgetItem([level.title]);item.setData(0,Qt.UserRole,level.id);item.setToolTip(0,level.id);item.setIcon(0,icon('node'))
            (map_group if level.id=='main' else level_group).addChild(item)
        self.tree.expandAll();self.tree.blockSignals(False);self.level_count.setText(f'{len(self.project.levels)} 个关卡   /   预览工程')

    def tree_clicked(self,item,column):
        identifier=item.data(0,Qt.UserRole)
        if identifier:self.open_level(identifier)
    def filter_tree(self,text):
        from PySide6.QtWidgets import QTreeWidgetItemIterator
        iterator=QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            item=iterator.value();identifier=item.data(0,Qt.UserRole)
            if identifier:item.setHidden(text.lower() not in (item.text(0)+' '+identifier).lower())
            iterator+=1

    def open_level(self,identifier):
        if not self.project or not any(l.id==identifier for l in self.project.levels):return
        self.updating=True;self.undo_stack.clear();self.current_level=self.project.level(identifier);self.project.active_level=identifier
        level=self.current_level;self.doc_title.setText(level.title);self.doc_path.setText(f'campaign / {identifier}');self.doc_type.setText('关卡地图' if identifier=='main' else level.category)
        self.circuit_view.load_level(level);self.prop_id.setText(level.id);self.prop_title.setText(level.title)
        kind_index=self.prop_kind.findData(level.kind)
        if kind_index<0:
            self.prop_kind.addItem(f'未知类型 ({level.kind})',level.kind);kind_index=self.prop_kind.count()-1
        self.prop_kind.setCurrentIndex(kind_index)
        self.prop_size.set_context(level.id,level.size);self.prop_background.set_context(self.project,level.background);self.prop_score.setChecked(level.no_score);self.description.setPlainText(level.description)
        self.designer.load_level(level);self.script_editor.setPlainText(level.script);self.file_list.clear();self.file_list.addItems(sorted(level.files));self.file_list.setCurrentRow(0)
        self.updating=False;self.problems.hide();self.refresh_status();QTimer.singleShot(50,self.circuit_view.fit_all)
        from PySide6.QtWidgets import QTreeWidgetItemIterator
        it=QTreeWidgetItemIterator(self.tree)
        while it.value():
            if it.value().data(0,Qt.UserRole)==identifier:self.tree.setCurrentItem(it.value());break
            it+=1

    def tab_changed(self,index):
        if index==2:QTimer.singleShot(40,self.designer.fit)
    def mark_dirty(self):
        if self.updating:return
        self.dirty=True;self.refresh_status()
    def refresh_status(self):
        name=self.project.name if self.project else '未打开工程'
        self.setWindowTitle(f'{name}{" *" if self.dirty else ""} — TC 关卡编辑器 · 界面预览 {__version__.removesuffix(".0-preview")}')
        if hasattr(self,'state_label'):self.state_label.setText('预览工程有未保存的更改' if self.dirty else '就绪 · 界面预览')

    def save_project(self):
        if not self.project:return False
        path=self.project.path
        if not path:path,_=QFileDialog.getSaveFileName(self,'保存预览工程','我的关卡工程.tcpreview.json','预览工程 (*.tcpreview.json)')
        if not path:return False
        try:
            self.project.views['tab']=self.workspace.currentIndex();self.project.save(path);self.dirty=False;self.write_session();self.refresh_status();self.statusBar().showMessage('已保存预览工程：'+path,7000);return True
        except (OSError,ValueError) as error:self.message(str(error));return False

    def write_session(self):
        if self.project and self.project.path:
            self.settings_path.parent.mkdir(parents=True,exist_ok=True)
            self.settings_path.write_text(json.dumps({'last_project':self.project.path},ensure_ascii=False),encoding='utf-8')
    def restore_session(self):
        try:
            data=json.loads(self.settings_path.read_text(encoding='utf-8'));self.load_project(PreviewProject.load(data['last_project']));self.workspace.setCurrentIndex(self.project.views.get('tab',0));return True
        except (OSError,ValueError,KeyError,TypeError):return False

    def confirm_unsaved(self):
        if not self.dirty:return True
        result=QMessageBox.question(self,'保存预览工程','当前预览工程有未保存的更改。',QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Save)
        return self.save_project() if result==QMessageBox.Save else result==QMessageBox.Discard
    def choose_project(self):
        if not self.confirm_unsaved():return
        dialog=WelcomeDialog(self)
        if dialog.exec()==QDialog.Accepted:self.load_project(dialog.project)
    def open_project(self):
        if not self.confirm_unsaved():return
        path,_=QFileDialog.getOpenFileName(self,'打开预览工程','','预览工程 (*.tcpreview.json)')
        if path:
            try:self.load_project(PreviewProject.load(path));self.write_session()
            except (OSError,ValueError,KeyError,TypeError) as error:self.message(str(error))
    def new_level(self):
        if not self.project:return
        identifier,ok=QInputDialog.getText(self,'新建预览关卡','关卡 ID（小写字母、数字、下划线）')
        if ok:
            try:self.project.create_level(identifier,'新关卡');self.refresh_tree();self.open_level(identifier);self.mark_dirty()
            except ValueError as error:self.message(str(error))
    def duplicate_level(self):
        if not self.current_level:return
        identifier,ok=QInputDialog.getText(self,'复制预览关卡','新关卡 ID',text=self.current_level.id+'_copy')
        if ok:
            try:self.project.duplicate_level(self.current_level.id,identifier);self.refresh_tree();self.open_level(identifier);self.mark_dirty()
            except ValueError as error:self.message(str(error))
    def rename_level(self):
        if not self.current_level:return
        text,ok=QInputDialog.getText(self,'重命名标题','显示标题',text=self.current_level.title)
        if ok and text.strip():self.current_level.title=text;self.refresh_tree();self.doc_title.setText(text);self.prop_title.setText(text);self.mark_dirty()
    def delete_level(self):
        if not self.current_level:return
        if self.current_level.id=='main':self.message('关卡选择地图 main 不能删除。');return
        if len(self.project.levels)<=1:self.message('预览工程至少需要保留一个关卡。');return
        if QMessageBox.question(self,'删除预览关卡',f'从预览工程移除“{self.current_level.title}”及其地图节点？\n原始游戏文件不受影响。')==QMessageBox.Yes:
            self.project.remove_level(self.current_level.id);self.refresh_tree();self.open_level(self.project.levels[0].id);self.mark_dirty()
    def tree_menu(self,point):
        from PySide6.QtWidgets import QMenu
        item=self.tree.itemAt(point)
        if item and item.data(0,Qt.UserRole):self.open_level(item.data(0,Qt.UserRole))
        menu=QMenu(self);menu.addAction('新建关卡…',self.new_level);menu.addAction('复制当前关卡…',self.duplicate_level);menu.addAction('重命名标题…',self.rename_level);menu.addSeparator();menu.addAction('删除当前关卡…',self.delete_level);menu.exec(self.tree.viewport().mapToGlobal(point))
    def message(self,text):QMessageBox.information(self,'TC 关卡编辑器',text)
    def about(self):self.message(f'界面预览 {__version__}\n\n可检查工程导航、电路画布、属性表单、UI 设计器、脚本编辑和蓝图入口。\n\n原版格式导出、完整源码解析和编译检查尚未接入。')
    def closeEvent(self,event):
        if self.discard_on_close or self.confirm_unsaved():
            try:self.write_session()
            except OSError:pass
            event.accept()
        else:event.ignore()
