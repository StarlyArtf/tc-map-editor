"""Native source editor plus asynchronous, compile-only diagnostics."""
from pathlib import Path
from ..compiler_paths import project_compiler
from PySide6.QtCore import Qt,Signal,QObject,QRunnable,QThreadPool
from PySide6.QtGui import QAction,QKeySequence,QTextCursor
from PySide6.QtWidgets import QHBoxLayout,QLabel,QPushButton,QLineEdit,QFileDialog,QInputDialog,QTreeWidget,QTreeWidgetItem
from .file_editor import FileEditor
from .responsive import scrollable_toolbar
from ..simplex import build_context,check_source,CheckResult,Diagnostic
from ..inherited_io import resolve_level_io
from ..script_source import script_for_level
from ..ui_layout import UILayoutDocument

class CheckSignals(QObject):
    finished=Signal(object,object)
class CheckJob(QRunnable):
    def __init__(self,token,source,context,game,file):
        super().__init__();self.token=token;self.source=source;self.context=context;self.game=game;self.file=file;self.signals=CheckSignals()
    def run(self):
        try:result=check_source(self.source,self.context,self.game,self.file,entry=self.file=='test.si')
        except Exception as error:result=CheckResult('compiler_unavailable',[Diagnostic(str(error),file=self.file)])
        self.signals.finished.emit(self.token,result)

class ScriptEditor(FileEditor):
    def __init__(self,parent=None):
        super().__init__(parent,suffixes={'.si'});self.jobs={};self.serial=0;self.game_override=None
        row=QHBoxLayout();new=QPushButton('新建 .si 文件…');new.clicked.connect(self.new_script);row.addWidget(new)
        self.check_button=QPushButton('检查当前脚本');self.check_button.setObjectName('primary');self.check_button.clicked.connect(self.check);row.addWidget(self.check_button)
        choose=QPushButton('选择原版编译器目录…');choose.clicked.connect(self.choose_compiler);row.addWidget(choose);row.addStretch();self.layout().insertWidget(1,scrollable_toolbar(row))
        row=QHBoxLayout();self.find_field=QLineEdit();self.find_field.setPlaceholderText('查找文本');self.find_field.returnPressed.connect(self.find_next);row.addWidget(self.find_field)
        self.replace_field=QLineEdit();self.replace_field.setPlaceholderText('替换为');row.addWidget(self.replace_field)
        for title,slot in [('下一个',self.find_next),('替换当前',self.replace_current),('全部替换',self.replace_all)]:
            item=QPushButton(title);item.clicked.connect(slot);row.addWidget(item)
        self.layout().insertWidget(2,scrollable_toolbar(row))
        self.check_status=QLabel('原版编译器只编译，不执行；宿主为类型检查上下文，运行行为请在游戏中测试。');self.check_status.setWordWrap(True);self.layout().addWidget(self.check_status)
        self.diagnostics=QTreeWidget();self.diagnostics.setHeaderLabels(['位置','诊断']);self.diagnostics.setMaximumHeight(180);self.diagnostics.setColumnWidth(0,160);self.diagnostics.itemActivated.connect(self.jump);self.layout().addWidget(self.diagnostics)
        action=QAction('查找',self);action.setShortcut(QKeySequence.Find);action.setShortcutContext(Qt.WidgetWithChildrenShortcut);action.triggered.connect(self.find_field.setFocus);self.addAction(action)
    def load_document(self,document):
        super().load_document(document);self.diagnostics.clear();self.update_check_state()
    def open_file(self,relative):
        super().open_file(relative)
        if hasattr(self,'check_button'):self.diagnostics.clear();self.update_check_state()
    def text_changed(self):
        if self.updating or not self.current_text or self.editor.isReadOnly():return
        super().text_changed()
        if hasattr(self,'check_button'):self.diagnostics.clear();self.update_check_state()
    def update_check_state(self):
        current=(str(self.level.project.manifest),self.level.id,self.current_relative) if self.level else None
        running=any((token[4],token[1],token[2])==current for token in (job.token for job in self.jobs.values()))
        self.check_button.setEnabled(bool(self.level and self.current_text and not running))
        self.check_status.setText('正在检查语法、原版加载兼容性与编译结果…' if running else '当前文件未检查；检查包含语法、已知加载限制和原版编译，运行行为请在游戏中测试。')
    def new_script(self):
        if not self.level:return
        name,ok=QInputDialog.getText(self,'新建脚本','工程关卡中的文件名',text='second.si')
        if ok:
            try:self.create_script(name)
            except (ValueError,OSError) as error:self.check_status.setText(str(error))
    def create_script(self,name):
        if not self.level or Path(name).suffix.lower()!='.si':raise ValueError('文件名必须以 .si 结尾。')
        file=self.level.project.file_path(self.level.id,name)
        if file.exists() or name in self.level.texts:raise ValueError('文件已存在。')
        doc=self.level.text_document(name);doc.set_text('// Additional Simplex source\n');self.load_document(self.level);self.open_file(name);self.file_changed.emit(name)
    def choose_compiler(self):
        folder=QFileDialog.getExistingDirectory(self,'选择包含原版 compile.dll 的游戏目录')
        if folder and self.level:
            self.game_override=folder;self.level.project.config['compiler_game']=folder;self.level.project.save_config();self.check_status.setText('编译器：'+folder)
    def find_next(self):
        text=self.find_field.text()
        if text and not self.editor.find(text):
            cursor=self.editor.textCursor();cursor.movePosition(QTextCursor.Start);self.editor.setTextCursor(cursor);self.editor.find(text)
    def replace_current(self):
        cursor=self.editor.textCursor()
        if cursor.selectedText()==self.find_field.text():cursor.insertText(self.replace_field.text())
        self.find_next()
    def replace_all(self):
        text=self.find_field.text()
        if text and not self.editor.isReadOnly():
            cursor=self.editor.textCursor();cursor.select(QTextCursor.Document);cursor.insertText(self.editor.toPlainText().replace(text,self.replace_field.text()))
    def check(self):
        if not self.level or not self.current_text or not self.check_button.isEnabled():return
        self.diagnostics.clear()
        if not self.level.circuit:self.check_status.setText('无法生成宿主：当前电路格式不可读取。');return
        try:context=build_context(resolve_level_io(self.level).circuit)
        except (ValueError,OSError) as error:self.show_result(CheckResult('host_unavailable',[Diagnostic(str(error),file=self.current_relative)]));return
        game=self.game_override or project_compiler(self.level.project)
        file=self.current_relative
        try:source=script_for_level(self.level,self.editor.toPlainText(),file=file).source
        except (ValueError,OSError) as error:self.show_result(CheckResult('host_unavailable',[Diagnostic(str(error),file=file)]));return
        self.serial+=1;token=(self.serial,self.level.id,file,source,str(self.level.project.manifest))
        job=CheckJob(token,source,context,game,file);job.signals.finished.connect(self.check_finished);self.jobs[self.serial]=job
        self.check_button.setEnabled(False);self.check_status.setText('正在独立进程中调用原版编译器…');QThreadPool.globalInstance().start(job)
    def check_finished(self,token,result):
        job=self.jobs.pop(token[0],None)
        if not self.level or (str(self.level.project.manifest),self.level.id,self.current_relative)!=(token[4],token[1],token[2]):return
        self.update_check_state()
        if not self.check_button.isEnabled():return
        try:current_context=build_context(resolve_level_io(self.level).circuit)
        except (ValueError,OSError):current_context=None
        if job and job.context!=current_context:
            self.check_status.setText('输入输出或继承关系已变化，请重新检查。');self.diagnostics.clear();return
        self.show_result(result)
        try:current_source=script_for_level(self.level,self.current_text.text,file=self.current_relative).source
        except (ValueError,OSError):current_source=None
        if current_source!=token[3]:self.check_status.setText(self.check_status.text()+' · 脚本或共享来源已变化，请重新检查。')
    def show_result(self,result):
        names={'ok':'原版编译通过，已知加载兼容检查通过','compile_error':'编译错误','runtime_incompatible':'原版加载不兼容','host_unavailable':'宿主信息不可用','compiler_missing':'未找到编译器','compiler_unavailable':'编译器不可用','compiler_crash':'编译器进程异常','timeout':'编译超时','unsupported':'不支持的语法'}
        if result.status=='ok' and result.diagnostics:names['ok']='原版编译通过；加载兼容性有警告，请查看诊断'
        self.check_status.setText(names.get(result.status,result.status)+' · 电路运行结果仍需在游戏中验收。');self.diagnostics.clear()
        for problem in result.diagnostics:
            row=QTreeWidgetItem([f'{problem.file}:{problem.line}',problem.message]);row.setData(0,Qt.UserRole,(problem.file,problem.line));self.diagnostics.addTopLevelItem(row)
    def jump(self,item,column=0):
        file,line=item.data(0,Qt.UserRole);self.open_file(file);cursor=self.editor.textCursor();cursor.movePosition(QTextCursor.Start);cursor.movePosition(QTextCursor.Down,QTextCursor.MoveAnchor,max(0,line-1));self.editor.setTextCursor(cursor);self.editor.setFocus();self.editor.centerCursor()
