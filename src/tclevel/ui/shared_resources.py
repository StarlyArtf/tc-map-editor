"""Visible editing of campaign shared scripts, ISA and other resource files."""
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QWidget

from .file_editor import FileEditor
from .window_chrome import EditorDialog
from .shared_folder_selector import SharedFolderSelector


class SharedResourcesDialog(EditorDialog):
    changed=Signal()
    compile_requested=Signal()

    def __init__(self,workspace,parent=None):
        super().__init__(parent)
        self.workspace=workspace
        self.setWindowTitle('共享资源编辑器')
        self.resize(1080,760)
        self.setMinimumSize(650,450)
        layout=QVBoxLayout(self.content)
        row=QHBoxLayout()
        row.addWidget(QLabel('共享目录'))
        self.folders=SharedFolderSelector(include_local=False);self.folders.setAccessibleName('共享资源目录');row.addWidget(self.folders,1)
        open_button=QPushButton('打开目录');open_button.clicked.connect(lambda:self.open_folder(self.folders.value()));row.addWidget(open_button)
        save=QPushButton('保存共享文件');save.clicked.connect(self.save_current);row.addWidget(save)
        check=QPushButton('检查当前关卡');check.setToolTip('使用主窗口当前关卡的端口检查，结果显示在蓝图/脚本页。');check.clicked.connect(self.compile_requested.emit);row.addWidget(check)
        layout.addLayout(row)
        self.notice=QLabel('共享文件由引用该目录的关卡共同使用；编辑只作用于工程副本。');self.notice.setWordWrap(True);layout.addWidget(self.notice)
        self.files=FileEditor(default_files=('test.si','default.isa','ui.txt'))
        self.files.files.setContextMenuPolicy(Qt.NoContextMenu)
        self.files.file_changed.connect(lambda _:self.changed.emit())
        layout.addWidget(self.files,1)
        self.status=QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        from PySide6.QtGui import QAction,QKeySequence
        action=QAction('保存共享文件',self);action.setShortcut(QKeySequence.Save);action.triggered.connect(self.save_current);self.addAction(action)
        self.refresh_folders()

    def refresh_folders(self):
        self.folders.set_context(self.workspace.project,self.folders.value(),workspace=self.workspace)

    def open_folder(self,folder):
        if not folder.strip():
            self.status.setText('请选择共享目录，例如 symphony。');return False
        try:
            document=self.workspace.shared_document(folder.strip())
            self.files.load_document(document)
            self.folders.set_value(document.id)
            self.files.select_file('test.si')
            self.status.setText(f'正在编辑工程共享目录：{document.path}')
            return True
        except (ValueError,OSError) as error:
            self.status.setText(str(error));return False

    def save_current(self):
        if not self.files.level:return False
        try:
            self.files.level.save();self.status.setText('共享文件已保存到工程副本。');self.changed.emit();return True
        except (ValueError,OSError) as error:
            self.status.setText(str(error));return False
