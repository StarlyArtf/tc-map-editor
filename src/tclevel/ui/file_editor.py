"""Shared editor for native project text files and read-only binary inspection."""
from pathlib import Path
import hashlib
import os
from PySide6.QtCore import Qt,Signal
from PySide6.QtGui import QPixmap,QDesktopServices,QTextCursor
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QSplitter,QListWidget,QLabel,QPushButton,QStackedWidget,QScrollArea,QMenu,QLineEdit,QDialogButtonBox
from .script import CodeEditor
from .responsive import scrollable_toolbar
from .window_chrome import EditorDialog
from ..project import validate_text_filename
from ..level_files import fixed_level_file


class RenameFileDialog(EditorDialog):
    def __init__(self,name,parent=None):
        super().__init__(parent);self.setWindowTitle('重命名文件');self.resize(480,230);self.setMinimumSize(380,200)
        layout=QVBoxLayout(self.content);layout.setContentsMargins(24,20,24,20)
        layout.addWidget(QLabel('文件名（可包含扩展名）'))
        self.filename=QLineEdit(name);self.filename.setAccessibleName('新文件名');layout.addWidget(self.filename)
        self.error=QLabel();self.error.setWordWrap(True);layout.addWidget(self.error)
        self.buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText('重命名');self.buttons.button(QDialogButtonBox.Cancel).setText('取消')
        self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject)
        footer=QWidget();row=QHBoxLayout(footer);row.setContentsMargins(24,10,24,20);row.addStretch();row.addWidget(self.buttons);self.layout().addWidget(footer)
        self.filename.textChanged.connect(self.validate);self.validate()
        self.filename.setSelection(0,len(Path(name).stem));self.filename.setFocus()
    def validate(self,*_):
        error=''
        try:validate_text_filename(self.filename.text())
        except ValueError as exception:error=str(exception)
        self.error.setText(error);self.buttons.button(QDialogButtonBox.Ok).setEnabled(not error)


class FileEditor(QWidget):
    file_changed=Signal(str)
    shared_resources_requested=Signal()
    file_action_requested=Signal(str,str,object)
    def __init__(self,parent=None,suffixes=None,default_files=(),shared_resources=False):
        super().__init__(parent);self.level=None;self.current_relative=None;self.updating=False;self.current_text=None;self.suffixes=suffixes
        self.view_states={};self.last_files={};self.view_key=None;self.default_files=tuple(default_files);self.file_shortcuts={}
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        bar=QHBoxLayout();self.path_label=QLabel('选择工程文件');bar.addWidget(self.path_label,1)
        for name in self.default_files:
            shortcut=QPushButton(name);shortcut.setToolTip(f'编辑当前关卡的 {name}；缺失时可输入内容后保存创建。');shortcut.setEnabled(False)
            shortcut.clicked.connect(lambda _,relative=name:self.select_file(relative));bar.addWidget(shortcut);self.file_shortcuts[name]=shortcut
        reveal=QPushButton('打开目录…');reveal.setToolTip('在 Windows 资源管理器中打开并定位当前关卡文件');reveal.clicked.connect(self.reveal);bar.addWidget(reveal);layout.addWidget(scrollable_toolbar(bar))
        if shared_resources:
            button=QPushButton('共享资源…');button.clicked.connect(self.shared_resources_requested.emit);bar.insertWidget(bar.count()-1,button)
        split=QSplitter();layout.addWidget(split,1);self.files=QListWidget();self.files.setMinimumWidth(160);self.files.setMaximumWidth(320);self.files.currentTextChanged.connect(self.open_file);split.addWidget(self.files)
        self.files.setAccessibleName('关卡相关文件');self.files.setContextMenuPolicy(Qt.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self.show_file_menu)
        self.files.setToolTip('右键可新建、导入、重命名或删除当前关卡的文件。')
        self.stack=QStackedWidget();self.editor=CodeEditor();self.editor.textChanged.connect(self.text_changed);self.stack.addWidget(self.editor)
        self.image=QLabel();self.image.setAlignment(Qt.AlignCenter);image_scroll=QScrollArea();image_scroll.setWidgetResizable(True);image_scroll.setWidget(self.image);self.stack.addWidget(image_scroll);split.addWidget(self.stack);split.setSizes([200,900])
    def load_document(self,document):
        self.capture_view()
        previous=self.last_files.get((str(document.project.manifest),document.id)) if document else None
        self.level=document;self.current_relative=None;self.current_text=None;self.updating=True;self.files.clear()
        for shortcut in self.file_shortcuts.values():shortcut.setEnabled(document is not None)
        names=document.files() if document else []
        unique={os.path.normcase(str(Path(name))):name for name in names}
        for name in document.texts if document else {}:unique.setdefault(os.path.normcase(str(Path(name))),name)
        names=sorted(unique.values())
        if self.suffixes:names=[name for name in names if Path(name).suffix in self.suffixes]
        self.files.addItems(names);self.updating=False
        if names:
            readable=next((name for name in ('test.si','ui.txt','meta.txt','label.txt','default.isa','new_program.asm') if name in names),None)
            if readable is None:
                readable=next((name for name in names if Path(name).suffix.lower() not in {'.data','.png','.jpg','.jpeg','.bmp','.gif','.ico'}),names[0])
            selected=previous if previous in names else readable
            self.files.setCurrentRow(names.index(selected));self.open_file(selected)
        else:
            self.editor.blockSignals(True);self.editor.setPlainText('没有此类型的文件。');self.editor.setReadOnly(True);self.editor.blockSignals(False)
            self.view_key=None;self.path_label.setText('选择工程文件');self.stack.setCurrentIndex(0);self.image.clear()
    def select_file(self,relative):
        if not self.level:return
        matches=self.files.findItems(relative,Qt.MatchExactly)
        if not matches:
            matches=[self.files.item(i) for i in range(self.files.count())
                     if os.path.normcase(str(Path(self.files.item(i).text())))==os.path.normcase(str(Path(relative)))]
        if not matches and relative in self.default_files:
            self.files.addItem(relative);matches=self.files.findItems(relative,Qt.MatchExactly)
        if matches:self.files.setCurrentItem(matches[0]);self.editor.setFocus()
    def create_file_menu(self,item=None):
        menu=QMenu(self);document=self.level;relative=item.text() if item else ''
        def request(action):
            if document is not None and self.level is document:self.file_action_requested.emit(action,relative,document)
        for text,action in [('新建文件…','new'),('导入文件…','import'),('重命名…','rename'),('删除文件…','delete')]:
            if action=='rename':menu.addSeparator()
            entry=menu.addAction(text,lambda checked=False,action=action:request(action))
            entry.setEnabled(document is not None)
            if action in {'rename','delete'}:
                present=bool(document and relative and (document.project.file_path(document.id,relative).is_file()
                             or any(doc.dirty for name,doc in document.texts.items() if name==relative)))
                entry.setEnabled(present and not fixed_level_file(relative))
                if relative and fixed_level_file(relative):entry.setToolTip('游戏依赖此固定文件名；可通过导入文件替换内容。')
        menu.setToolTipsVisible(True);return menu
    def show_file_menu(self,point):
        item=self.files.currentItem() if point.x()<0 else self.files.itemAt(point)
        if item:self.files.setCurrentItem(item)
        menu=self.create_file_menu(item);menu.exec(self.files.viewport().mapToGlobal(point));menu.deleteLater()
    def forget_file_view(self,relative,new_relative=None):
        if not self.level:return
        self.capture_view();prefix=(str(self.level.project.manifest),self.level.id);key=(*prefix,relative)
        state=self.view_states.pop(key,None)
        if new_relative and state is not None:self.view_states[(*prefix,new_relative)]=state
        if self.last_files.get(prefix)==relative:
            if new_relative:self.last_files[prefix]=new_relative
            else:self.last_files.pop(prefix,None)
        if self.view_key==key:self.view_key=None;self.current_relative=None;self.current_text=None
    def capture_view(self):
        if self.view_key is None:return
        cursor=self.editor.textCursor()
        self.view_states[self.view_key]=(cursor.anchor(),cursor.position(),self.editor.verticalScrollBar().value(),self.editor.horizontalScrollBar().value())
    def restore_view(self,key):
        anchor,position,vertical,horizontal=self.view_states.get(key,(0,0,0,0))
        limit=max(0,self.editor.document().characterCount()-1);cursor=self.editor.textCursor()
        cursor.setPosition(min(anchor,limit));cursor.setPosition(min(position,limit),QTextCursor.KeepAnchor);self.editor.setTextCursor(cursor)
        self.editor.verticalScrollBar().setValue(vertical);self.editor.horizontalScrollBar().setValue(horizontal)
    def open_file(self,relative):
        if self.updating or not self.level or not relative:return
        self.capture_view();key=(str(self.level.project.manifest),self.level.id,relative)
        self.last_files[key[:2]]=relative
        self.current_relative=relative;self.path_label.setText(f'{self.level.id} / {relative}');self.current_text=None
        file=self.level.project.file_path(self.level.id,relative);self.updating=True
        if file.suffix.lower() in {'.png','.jpg','.jpeg','.bmp','.webp'}:
            pixmap=QPixmap(str(file));self.image.setPixmap(pixmap);self.stack.setCurrentIndex(1)
        else:
            data=file.read_bytes() if file.exists() else b'';self.stack.setCurrentIndex(0)
            self.editor.setPlaceholderText(f'{relative} 尚不存在；输入内容后按 Ctrl+S 创建。' if not file.exists() else '')
            try:
                if b'\0' in data:raise UnicodeError('binary')
                self.current_text=self.level.text_document(relative);text=self.current_text.text
                locked=False
                self.editor.setReadOnly(bool(locked))
                if locked:
                    generated=self.level.logic.generated
                    if generated and generated.source is not None:text=generated.source
                    self.path_label.setText(f'{self.level.id} / {relative} · 蓝图生成（只读）')
            except UnicodeError:
                text=f'二进制文件 · {len(data)} 字节\nSHA256 {hashlib.sha256(data).hexdigest()}\n\n'+data[:256].hex(' ')
                self.editor.setReadOnly(True)
            if self.view_key!=key or self.editor.toPlainText()!=text:
                self.editor.setPlainText(text);self.restore_view(key)
        self.view_key=key;self.updating=False
    def text_changed(self):
        if self.updating or not self.current_text or self.editor.isReadOnly():return
        if self.current_relative.casefold()=='ui.txt':self.level.apply_ui_text(self.editor.toPlainText())
        else:self.current_text.set_text(self.editor.toPlainText())
        if self.current_relative.casefold()=='meta.txt':self.level.refresh_metadata()
        self.file_changed.emit(self.current_relative)
    def refresh_current(self):
        if self.current_relative:self.open_file(self.current_relative)
    def undo(self):
        if self.current_text:self.current_text.undo();self.refresh_current();self.file_changed.emit(self.current_relative)
    def redo(self):
        if self.current_text:self.current_text.redo();self.refresh_current();self.file_changed.emit(self.current_relative)
    def reveal(self):
        if not self.level:return
        file=self.level.project.file_path(self.level.id,self.current_relative) if self.current_relative else self.level.path
        if not file.exists():file=self.level.path
        if os.name=='nt' and file.is_file():
            import subprocess
            subprocess.Popen(['explorer.exe','/select,',str(file)])
        else:QDesktopServices.openUrl(QUrl.fromLocalFile(str(file.parent if file.is_file() else file)))
