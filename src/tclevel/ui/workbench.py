"""Vanilla project workbench. The old preview remains available separately."""
from pathlib import Path
import os
import json
import threading
import time
from ..compiler_paths import project_compiler
from ..game_assets import TEMPLATES,installed_campaign
from ..runtime_paths import session_path
from PySide6.QtCore import Qt,QTimer,QObject,QRunnable,QThreadPool,Signal,Slot,QSize,QPointF
from PySide6.QtGui import QAction,QKeySequence,QColor,QIcon,QPainter,QPen,QPixmap,QTextCursor
from PySide6.QtWidgets import (QApplication,QMainWindow,QDialog,QDialogButtonBox,QWidget,QVBoxLayout,QHBoxLayout,
    QLabel,QPushButton,QLineEdit,QFileDialog,QSplitter,QTreeWidget,QTreeWidgetItem,QTabBar,QTabWidget,
    QComboBox,QListWidget,QListWidgetItem,QFormLayout,QCheckBox,QInputDialog,QProgressDialog,QDockWidget,QListView,
    QScrollArea,QFrame,QMenu,QStackedWidget)
from .theme import STYLE,icon,theme_color
from .message_box import EditorMessageBox as QMessageBox
from .branding import application_icon
from .native_canvas import NativeCircuitView,CELL
from ..project import Project,ProjectError,SessionStore,validate_text_filename,atomic_write
from ..workspace import Workspace
from ..exporting import export_campaign,campaign_export_directory,reference_impact,rename_level,delete_level,apply_unlock_rule
from ..catalog import discover_component_sprites
from ..level_ports import SINGLE_PORT_KINDS,FOUNDRY_PORT_KINDS,FOUNDRY_KIND_MAP,port_display_name
from .properties import LevelProperties
from .file_editor import FileEditor,RenameFileDialog
from ..level_files import LevelFiles,fixed_level_file
from .property_controls import ChoiceComboBox,IntegerLineEdit
from .native_designer import NativeUIDesigner
from .logic_page import LogicPage
from .blueprint_jobs import BlueprintExportJob
from .responsive import scrollable_toolbar,toolbar_separator
from .window_chrome import EditorWindow,EditorDialog,WindowTitleBar,DocumentTabBar
from .editor_tabs import TabMenus
from .editor_settings import EditorAppearance,EditorSettingsDialog
from .canvas_navigation import center_canvas
from .circuit_transfer import CircuitTransferDialog
from .ram_settings import RAMSettingsEditor
from .special_settings import SpecialSettingsEditor,SUPPORTED_KINDS as SPECIAL_SETTINGS_KINDS
from .project_tree_sort import ProjectTreeSort
from .start_page import StartPage


def button(text,slot,primary=False):
    widget=QPushButton(text);widget.clicked.connect(slot)
    if primary:widget.setObjectName('primary')
    return widget


class PaletteList(QListWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.setViewMode(QListView.IconMode);self.setFlow(QListView.LeftToRight)
        self.setWrapping(True);self.setResizeMode(QListView.Adjust);self.setMovement(QListView.Static)
        self.setWordWrap(True);self.setUniformItemSizes(True);self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Reserve the scrollbar gutter: changing result counts must not change
        # the width used to fit two columns and trigger a one/two-column loop.
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.setIconSize(QSize(78,52));self._fit_two_columns()
    def _fit_two_columns(self):
        factor=self.window().property('editorScale') or 1
        width=max(round(80*factor),(self.viewport().width()-4)//2);self.setGridSize(QSize(width,round(104*factor)))
    def resizeEvent(self,event):
        super().resizeEvent(event);self._fit_two_columns()


class ImportSignals(QObject):
    progress=Signal(int,int,str)
    finished=Signal(object,str)

class ProjectImport(QRunnable):
    def __init__(self,source,destination,blank=False,original=False):
        super().__init__();self.source=source;self.destination=destination;self.blank=blank;self.original=original;self.cancelled=threading.Event();self.signals=ImportSignals();self.last_update=0
    def update(self,current,total,relative):
        if self.cancelled.is_set():raise ProjectError('已取消导入，工程目标未创建。')
        now=time.monotonic()
        if current==total or now-self.last_update>=.05:
            self.last_update=now;self.signals.progress.emit(current,total,relative)
    def run(self):
        try:
            self.update(0,0,'正在检查源目录与写入权限…')
            if self.blank:project=Project.create_blank(self.destination,progress=self.update,source=self.source)
            elif self.original:project=Project.create_original(self.destination,progress=self.update,source=self.source)
            else:project=Project.create(self.source,self.destination,progress=self.update)
        except Exception as error:self.signals.finished.emit(None,str(error))
        else:self.signals.finished.emit(project,'')

class ProjectWizard(EditorDialog):
    def __init__(self,parent=None,appearance=None):
        super().__init__(parent,appearance);self.project=None;self.import_job=None;self.import_progress=None;self.close_after_import=False;self.setWindowTitle('创建关卡工程');self.resize(780,430);self.setStyleSheet(STYLE)
        layout=QVBoxLayout(self.content);layout.setContentsMargins(26,24,26,24);layout.setSpacing(14)
        title=QLabel('创建独立关卡工程');title.setObjectName('title');layout.addWidget(title)
        self.creation_mode=ChoiceComboBox();self.creation_mode.addItem('从空白开始',True);self.creation_mode.addItem('从原版关卡创建','builtin');self.creation_mode.addItem('导入其他 campaign',False);self.creation_mode.setAccessibleName('工程创建方式');layout.addWidget(self.creation_mode)
        self.mode_info=QLabel();self.mode_info.setWordWrap(True);layout.addWidget(self.mode_info)
        self.details=QWidget();details=QVBoxLayout(self.details);details.setContentsMargins(0,0,0,0)
        self.source_section=QWidget();source_form=QFormLayout(self.source_section);source_form.setContentsMargins(0,0,0,0)
        self.source_path=QLineEdit();self.source_path.setPlaceholderText('选择要导入的 campaign 文件夹')
        self.source_path.setAccessibleName('要导入的 Campaign 来源')
        row=QHBoxLayout();row.addWidget(self.source_path);row.addWidget(button('浏览…',self.browse_source));source_form.addRow('Campaign 来源',row);details.addWidget(self.source_section)
        form=QFormLayout();self.project_name=QLineEdit();self.project_name.setAccessibleName('工程名称');form.addRow('工程名称',self.project_name)
        self.parent_path=QLineEdit(str(Path.cwd()));self.parent_path.setAccessibleName('工程保存位置')
        row=QHBoxLayout();row.addWidget(self.parent_path);row.addWidget(button('选择位置…',self.browse_destination));form.addRow('保存位置',row)
        self.destination_path=QLineEdit();self.destination_path.setReadOnly(True);self.destination_path.setAccessibleName('工程最终保存路径');form.addRow('将创建文件夹',self.destination_path);details.addLayout(form);layout.addWidget(self.details)
        self.scan_label=QLabel('');self.scan_label.setWordWrap(True);layout.addWidget(self.scan_label)
        self.error_label=QLabel('');self.error_label.setStyleSheet('color:#e3bb7a');self.error_label.setWordWrap(True);layout.addWidget(self.error_label)
        self.source_path.textChanged.connect(self.scan);layout.addStretch()
        row=QHBoxLayout();row.addWidget(button('打开已有工程…',self.open_existing));row.addStretch();row.addWidget(button('取消',self.reject));self.blank_button=button('创建空白工程',lambda:self.create_project(blank=True),True);row.addWidget(self.blank_button);self.create_button=button('导入原版工程',self.create_project,True);row.addWidget(self.create_button);layout.addLayout(row)
        name='MyCampaign';serial=2
        while (Path(self.parent_path.text())/name).exists():name=f'MyCampaign{serial}';serial+=1
        self.project_name.setText(name)
        self.project_name.textChanged.connect(self.update_destination);self.parent_path.textChanged.connect(self.update_destination)
        self.destination_path.textChanged.connect(self.update_creation_state);self.creation_mode.currentIndexChanged.connect(self.update_mode)
        self.bundled=all((TEMPLATES/package/marker).is_file() for package,marker in (
            ('native_campaign','main/meta.txt'),('native_bootstrap','nand_gate/meta.txt'),('native_tools','foundry/meta.txt')))
        self.local_campaign=installed_campaign() if not self.bundled else None
        self.update_destination();self.update_mode()
    def browse_source(self):
        path=QFileDialog.getExistingDirectory(self,'选择要导入的 campaign 文件夹')
        if path:
            root=Path(path)
            if (root/'campaign/main/meta.txt').exists():root=root/'campaign'
            self.source_path.setText(str(root));self.scan()
    def browse_destination(self):
        path=QFileDialog.getExistingDirectory(self,'选择保存位置',self.parent_path.text())
        if path:self.parent_path.setText(path)
    def source_root(self):
        if self.creation_mode.currentData()=='builtin' and self.bundled:return TEMPLATES/'native_campaign'
        root=Path(self.source_path.text().strip()).expanduser()
        return root/'campaign' if (root/'campaign/main/meta.txt').is_file() else root
    def update_destination(self,*_):
        parent=self.parent_path.text().strip();name=self.project_name.text().strip()
        self.destination_path.setText(str(Path(parent).expanduser()/name) if parent and name else '')
        self.update_creation_state()
    def destination_error(self):
        name=self.project_name.text().strip()
        reserved={'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}
        if not name or name in {'.','..'} or any(char in '<>:"/\\|?*' or ord(char)<32 for char in name) or name.endswith('.') or name.split('.')[0].upper() in reserved:return '工程名称不能包含路径分隔符、特殊字符或系统保留名称。'
        if not self.destination_path.text().strip():return '请选择工程保存位置。'
        if Path(self.destination_path.text()).exists():return '目标文件夹已存在，请修改工程名称或选择其他保存位置。'
        return ''
    def update_creation_state(self,*_):
        error=self.destination_error()
        if not error and not self.creation_mode.currentData() and not (self.source_root()/'main/meta.txt').is_file():error='请选择包含原版 campaign 的游戏目录或关卡根目录。'
        self.error_label.setText(error);self.blank_button.setEnabled(not self.import_job and not self.destination_error());self.create_button.setEnabled(not self.import_job and not error)
    def update_mode(self,*_):
        mode=self.creation_mode.currentData();blank=mode is True
        choose=mode is False or (not self.bundled and not self.local_campaign)
        self.source_section.setVisible(choose);self.scan_label.setVisible(choose)
        self.blank_button.setVisible(blank)
        self.create_button.setVisible(not blank)
        self.create_button.setText('从原版创建工程' if mode=='builtin' else '导入 campaign')
        description='使用编辑器自带的空白模板创建独立工程，无需选择游戏目录。' if blank else (
            '使用编辑器自带的原版关卡模板创建完整副本，无需选择游戏目录。' if mode=='builtin' else
            '只选择要导入的 campaign 文件夹并复制到独立工程；不需要填写游戏安装目录。')
        if mode is not False and not self.bundled:
            description+=(' 来源：'+str(self.local_campaign)) if self.local_campaign else ' 请选择游戏安装目录或 campaign 文件夹。'
        self.mode_info.setText(description)
        self.update_creation_state()
    def scan(self,*_):
        root=self.source_root()
        if (root/'main/meta.txt').is_file():self.scan_label.setText(f'发现 {len(list(root.glob("*/meta.txt")))} 个关卡；将完整复制附属文件与共享资源。')
        else:self.scan_label.setText('该目录中没有找到 main/meta.txt。')
        self.update_creation_state()
    def create_project(self,blank=False):
        if self.import_job:return
        error=self.destination_error()
        if error:self.error_label.setText(error);return
        if not blank and not (self.source_root()/'main/meta.txt').is_file():self.error_label.setText('请选择包含原版 campaign 的游戏目录或关卡根目录。');return
        self.error_label.clear();self.close_after_import=False
        original=not blank and self.creation_mode.currentData()=='builtin'
        source=(self.local_campaign if self.local_campaign or self.bundled else self.source_root()) if blank or original else self.source_root()
        job=ProjectImport(source,Path(self.destination_path.text()).expanduser(),blank=blank,original=original);self.import_job=job
        progress=QProgressDialog('正在检查源目录与写入权限…','取消',0,0,self);self.import_progress=progress
        progress.setWindowModality(Qt.WindowModal);progress.setMinimumDuration(0);progress.setAutoClose(False);progress.setAutoReset(False)
        progress.canceled.connect(self.cancel_import);job.signals.progress.connect(self.import_update);job.signals.finished.connect(self.import_finished)
        self.create_button.setEnabled(False);self.blank_button.setEnabled(False);self.details.setEnabled(False);self.creation_mode.setEnabled(False);progress.show()
        QThreadPool.globalInstance().start(job)
    @Slot(int,int,str)
    def import_update(self,current,total,relative):
        progress=self.import_progress
        if not self.import_job or not progress or self.import_job.cancelled.is_set():return
        progress.setRange(0,total);progress.setLabelText(('复制：' if total else '')+relative)
        if total:progress.setValue(current)
    def cancel_import(self):
        if self.import_job:self.import_job.cancelled.set();self.error_label.setText('正在取消导入，请等待当前文件操作结束…')
    @Slot(object,str)
    def import_finished(self,project,error):
        self.import_job=None;progress=self.import_progress;self.import_progress=None
        if progress:progress.close();progress.deleteLater()
        self.details.setEnabled(True);self.creation_mode.setEnabled(True);self.update_creation_state()
        if project is not None:self.project=project;self.accept()
        else:
            self.error_label.setText(error)
            if self.close_after_import:super().reject()
    def reject(self):
        if self.import_job:self.close_after_import=True;self.cancel_import();return
        super().reject()
    def open_existing(self):
        path,_=QFileDialog.getOpenFileName(self,'打开工程','','原版关卡工程 (project.tclevel.json *.tclevel.json)')
        if path:
            try:self.project=Project.open(path);self.accept()
            except (ValueError,OSError) as error:self.error_label.setText(str(error))


class NewTextFileDialog(EditorDialog):
    def __init__(self,project,identifier=None,filename='new_file.txt',parent=None):
        super().__init__(parent);self.project=project;self.setWindowTitle('新建文件');self.resize(520,300);self.setMinimumSize(420,260)
        layout=QVBoxLayout(self.content);layout.setContentsMargins(24,20,24,12);form=QFormLayout();self.level=QComboBox();self.filename=QLineEdit(filename)
        self.filename.setPlaceholderText('例如 notes.txt、script.si、default.isa、program.asm');self.filename.setAccessibleName('文件名（含扩展名）')
        for info in project.levels():self.level.addItem(f'{info.title} · {info.id}',info.id)
        selected=self.level.findData(identifier)
        if selected>=0:self.level.setCurrentIndex(selected)
        form.addRow('所属关卡',self.level);form.addRow('文件名',self.filename);layout.addLayout(form)
        self.location=QLabel();self.location.setWordWrap(True);self.location.setObjectName('muted');layout.addWidget(self.location)
        self.error=QLabel();self.error.setWordWrap(True);layout.addWidget(self.error)
        self.buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);self.buttons.button(QDialogButtonBox.Ok).setText('创建')
        self.buttons.button(QDialogButtonBox.Cancel).setText('取消')
        self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject)
        footer=QWidget();row=QHBoxLayout(footer);row.setContentsMargins(24,10,24,20);row.addStretch();row.addWidget(self.buttons);self.layout().addWidget(footer)
        self.filename.textChanged.connect(self.validate);self.level.currentIndexChanged.connect(self.validate);self.validate()
        self.filename.selectAll();self.filename.setFocus()
    def validate(self,*_):
        message=''
        try:
            name=validate_text_filename(self.filename.text());path=self.project.file_path(self.level.currentData(),name)
            self.location.setText(f'创建位置：{self.level.currentData()} / {name}');self.location.setToolTip(str(path))
            if path.exists():message='同名文件已存在，请修改文件名。'
        except (ValueError,OSError) as error:message=str(error);self.location.clear()
        self.error.setText(message);self.buttons.button(QDialogButtonBox.Ok).setEnabled(not message)


class MainWindow(EditorWindow):
    def __init__(self,settings_path=None):
        super().__init__();self.resize(1530,950);self.setMinimumSize(860,560);self.setStyleSheet(STYLE);self.setWindowIcon(application_icon())
        screen=QApplication.primaryScreen()
        if screen:
            area=screen.availableGeometry();self.resize(min(1530,max(860,area.width()-40)),min(950,max(560,area.height()-70)))
        self.project=None;self.model=None;self.current_document=None;self.open_documents={};self.discard_on_close=False;self.updating=False;self.opening_level=False
        self.palette_icon_cache={};self.inspected_component_id=None;self.component_snapshot=None;self.applying_component=False
        self.export_jobs={};self.export_serial=0;self._closing=False
        self.settings=SessionStore(settings_path or session_path('TCLevelEditor'))
        self.recent_projects_file=self.settings.path.with_name('recent-projects.json')
        self.compact_layout=False;self._last_compact_layout=False
        self._actions();self._menus()
        self.title_bar=WindowTitleBar(self);self.project_title=self.title_bar.project_button;self.setMenuWidget(self.title_bar)
        self.main_menu_action=QAction('主菜单',self);self.main_menu_action.setShortcut('F10');self.main_menu_action.triggered.connect(self.title_bar.menu_button.showMenu);self.addAction(self.main_menu_action)
        root=QWidget();layout=QVBoxLayout(root);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0);self.setCentralWidget(root)
        self.main_stack=QStackedWidget();layout.addWidget(self.main_stack,1)
        self.start_page=StartPage();self.start_page.new_requested.connect(self.choose_project);self.start_page.open_requested.connect(self.open_project);self.start_page.recent_requested.connect(self.open_recent_project)
        self.main_stack.addWidget(self.start_page)
        self.splitter=QSplitter();self.splitter.setHandleWidth(8);self.main_stack.addWidget(self.splitter);self._tree()
        center=QWidget();column=QVBoxLayout(center);column.setContentsMargins(0,0,0,0);column.setSpacing(0)
        self.document_tabs=DocumentTabBar()
        self.document_tabs.currentChanged.connect(self._tab_selected);self.document_tabs.tabCloseRequested.connect(lambda i:self.close_document(self.document_tabs.tabData(i)))
        column.addWidget(self.document_tabs)
        self.pages=QTabWidget();self.pages.setObjectName('workspacePages');self.pages.tabBar().setObjectName('workspaceTabs');self.pages.setDocumentMode(True);column.addWidget(self.pages,1)
        self._circuit_page()
        for name,info in [('关卡属性','原版元数据表单正在接入。'),('底部 UI','原版 UI 文档与坐标校准正在接入。'),('相关文件','工程文件编辑正在接入。'),('蓝图/脚本','蓝图逻辑开发入口\n当前逻辑来源为 Simplex，蓝图系统尚未实现。')]:
            page=QWidget();box=QVBoxLayout(page);label=QLabel(info);label.setAlignment(Qt.AlignCenter);box.addWidget(label);self.pages.addTab(page,name)
        self.properties=LevelProperties();self.properties.changed.connect(self.metadata_changed);self.properties.pending_changed.connect(self.changed);self.properties.diagnostic.connect(lambda message,line:self.show_error(message,f'meta.txt:{line}'));self._replace_page(1,self.properties,'关卡属性')
        self.file_editor=FileEditor(default_files=('default.isa','new_program.asm'),shared_resources=True);self.file_editor.file_changed.connect(lambda path:self.file_changed(path,self.file_editor));self._replace_page(3,self.file_editor,'相关文件')
        self.shared_resources_dialog=None
        self.file_editor.shared_resources_requested.connect(lambda:self.open_shared_resources())
        self.properties.shared_resources_requested.connect(self.open_shared_resources)
        self.file_editor.file_action_requested.connect(self.related_file_action)
        self.designer=NativeUIDesigner();self.designer.changed.connect(self.layout_changed);self.designer.diagnostic.connect(lambda message,line:self.show_error(message,f'ui.txt:{line}'));self.designer.resource_added.connect(lambda:self.file_editor.load_document(self.current_document));self._replace_page(2,self.designer,'底部 UI')
        self.blueprint=LogicPage();self.blueprint.changed.connect(self.changed);self.blueprint.property_pending_changed.connect(self.changed);self.blueprint.source_mode_changed.connect(self.blueprint_source_changed);self.blueprint.source_location_requested.connect(self.open_source_location);self.blueprint.status.text_changed.connect(lambda message:self.statusBar().showMessage(message,12000));self._replace_page(4,self.blueprint,'蓝图/脚本')
        self.blueprint.shared_source_requested.connect(self.open_shared_resources)
        self.pages.currentChanged.connect(self.page_changed)
        self._problem_dock()
        self.problem_update_timer=QTimer(self);self.problem_update_timer.setSingleShot(True);self.problem_update_timer.setInterval(150)
        self.problem_update_timer.timeout.connect(self.update_live_problems);self._budget_status_message=''
        self.tab_menus=TabMenus(self)
        self.splitter.addWidget(center);self.splitter.setSizes([245,1285]);self.statusBar().showMessage('请选择一个原版关卡工程。')
        self.activity_label=QLabel('就绪');self.activity_label.setObjectName('activityState')
        self.activity_label.setProperty('activityState','ready');self.activity_label.setMaximumWidth(360)
        self.statusBar().addPermanentWidget(self.activity_label);self.statusBar().messageChanged.connect(self.record_activity)
        self.refresh_title()
        self.settings_dialog=None
        self.appearance=EditorAppearance(self,self.settings.path.with_name('editor-settings.json'))
        self._apply_responsive_layout()
        self.show_start_page()
    def record_activity(self,message):
        if not message:return
        state='success' if message.startswith('已') or any(word in message for word in ('通过','完成','成功','已保存','已导出','已导入')) else (
            'warning' if any(word in message for word in ('失败','错误','无法','拒绝','未找到')) else None)
        if state is None:return
        compact=' '.join(message.split());display=compact if len(compact)<=30 else compact[:29]+'…'
        self.activity_label.setText(('✓ ' if state=='success' else '! ')+display)
        self.activity_label.setToolTip(message);self.activity_label.setProperty('activityState',state)
        self.activity_label.style().unpolish(self.activity_label);self.activity_label.style().polish(self.activity_label)
    def _load_recent_entries(self):
        try:
            payload=json.loads(self.recent_projects_file.read_text(encoding='utf-8'))
            entries=payload.get('projects',[]) if isinstance(payload,dict) else []
        except (OSError,ValueError,TypeError):return []
        result=[]
        for entry in entries:
            if not isinstance(entry,dict):continue
            manifest=str(entry.get('manifest',''))
            if manifest:result.append({'manifest':manifest,'name':str(entry.get('name') or Path(manifest).parent.name)})
        return result[:6]
    def show_start_page(self):
        self.start_page.set_recent_projects([dict(entry,exists=Path(entry['manifest']).is_file()) for entry in self._load_recent_entries()])
        for action in (self.compile_action,self.save_action,self.save_all_action,self.export_action,self.undo_action,self.redo_action):action.setEnabled(False)
        self.main_stack.setCurrentWidget(self.start_page);self.refresh_title();self.statusBar().clearMessage()
    def _remember_recent_project(self,project):
        manifest=str(Path(project.manifest).resolve());entry={'manifest':manifest,'name':project.name}
        entries=[item for item in self._load_recent_entries() if os.path.normcase(item['manifest'])!=os.path.normcase(manifest)]
        entries.insert(0,entry)
        try:atomic_write(self.recent_projects_file,json.dumps({'version':1,'projects':entries[:6]},ensure_ascii=False,indent=2).encode('utf-8'))
        except OSError:pass
        self.start_page.set_recent_projects([dict(item,exists=Path(item['manifest']).is_file()) for item in entries[:6]])
    def open_recent_project(self,manifest):
        if not self.confirm_project_change():return
        try:
            self.load_project(Project.open(manifest))
        except (ValueError,OSError) as error:
            self.statusBar().showMessage(f'无法打开最近工程：{error}',12000)
    def _replace_page(self,index,widget,title):
        old=self.pages.widget(index);self.pages.removeTab(index);self.pages.insertTab(index,widget,title);old.deleteLater()
    def open_shared_resources(self,folder=''):
        if not self.model or not self.flush_pending_properties():return
        from .shared_resources import SharedResourcesDialog
        if self.shared_resources_dialog is None:
            self.shared_resources_dialog=SharedResourcesDialog(self.model,self)
            self.shared_resources_dialog.changed.connect(self.shared_resources_changed)
            self.shared_resources_dialog.compile_requested.connect(self.compile_shared_resources)
        dialog=self.shared_resources_dialog
        dialog.refresh_folders()
        if not folder and self.current_document and self.current_document.metadata:
            folder=self.current_document.metadata.get('shared_data_folder','')
        dialog.open_folder(folder or dialog.folders.currentText())
        dialog.show();dialog.raise_();dialog.activateWindow()
    def shared_resources_changed(self):
        self.changed()
        if self.current_document:
            self.blueprint.refresh_io_context();self.blueprint.refresh_compile_feedback('共享资源已修改。')
    def compile_shared_resources(self):
        if self.shared_resources_dialog:self.shared_resources_dialog.hide()
        self.compile_current_script()
    def _actions(self):
        def action(title,slot,shortcut=None):
            result=QAction(title,self);result.triggered.connect(slot)
            if shortcut:result.setShortcut(shortcut)
            return result
        self.new_action=action('创建工程…',self.choose_project,'Ctrl+N');self.open_action=action('打开工程…',self.open_project,'Ctrl+O')
        self.save_action=action('保存当前关卡',self.save_current,'Ctrl+S');self.save_all_action=action('保存全部',self.save_all,'Ctrl+Shift+S')
        self.compile_action=action('编译当前关卡',self.compile_current_script);self.compile_action.setIcon(icon('hammer','#c9cbd1'));self.compile_action.setEnabled(False)
        self.settings_action=action('编辑器设置',self.open_editor_settings);self.settings_action.setIcon(icon('settings','#c9cbd1'))
        self.export_action=action('导出 campaign…',self.export)
        self.undo_action=action('撤销',self.undo,'Ctrl+Z');self.redo_action=action('重做',self.redo,'Ctrl+Y')
        self.problem_action=QAction('工程提示',self);self.problem_action.setCheckable(True);self.problem_action.setChecked(True)
        self.focus_action=QAction('专注编辑模式（隐藏侧栏与源码）',self);self.focus_action.setShortcut('F6');self.focus_action.setCheckable(True);self.focus_action.toggled.connect(self.set_focus_mode);self.focus_panels={}
        self.adaptive_panels_action=QAction('显示工程与工具侧栏',self);self.adaptive_panels_action.setShortcut('F7')
        self.adaptive_panels_action.setCheckable(True);self.adaptive_panels_action.setToolTip('窄窗口默认收起侧栏；按 F7 临时显示工程树、元件库、节点库与属性栏。')
        self.adaptive_panels_action.triggered.connect(self._apply_responsive_layout)
        self.exit_wiring_action=action('退出布线',lambda:self.circuit_view.set_link_mode(False),'Esc')
        self.exit_wiring_action.setEnabled(False);self.addAction(self.exit_wiring_action)
    def _menus(self):
        self.application_menu=QMenu('主菜单',self);self.application_menus=[]
        def add_menu(title):
            menu=QMenu(title,self.application_menu);self.application_menu.addMenu(menu);self.application_menus.append(menu);return menu
        menu=add_menu('工程');menu.addActions([self.new_action,self.open_action,self.save_action,self.save_all_action,self.export_action]);menu.addSeparator();menu.addAction('退出',self.close)
        menu=add_menu('关卡');menu.addAction('新建关卡…',self.new_level);menu.addAction('复制当前关卡…',self.copy_level);menu.addAction('更改目录 ID…',self.rename_current_level);menu.addAction('删除当前关卡…',self.delete_current_level);menu.addAction('恢复已删除关卡…',self.restore_level)
        menu=add_menu('编辑');menu.addActions([self.undo_action,self.redo_action]);menu.addSeparator();menu.addAction('复制元件',lambda:self.circuit_view.copy_selection());menu.addAction('粘贴元件',lambda:self.circuit_view.paste_selection())
        menu=add_menu('视图');menu.addAction('适合电路',lambda:self.circuit_view.fit_all());menu.addAction(self.problem_action);menu.addAction(self.focus_action);menu.addAction(self.adaptive_panels_action)
        menu.addSeparator();menu.addAction(self.settings_action)
    def open_editor_settings(self):
        if self.settings_dialog is None:self.settings_dialog=EditorSettingsDialog(self.appearance,self)
        self.settings_dialog.show();self.settings_dialog.raise_();self.settings_dialog.activateWindow()
    def set_focus_mode(self,enabled):
        panels=[self.tree_panel,self.circuit_sidebar,self.problem_dock,self.blueprint.library_panel,self.blueprint.property_scroll,self.blueprint.source_tabs,self.designer.source_panel]
        if enabled:
            self.focus_panels={widget:not widget.isHidden() for widget in panels}
            self.blueprint.focus_presentation=True;self.designer.focus_presentation=True
            for widget in panels:widget.hide()
            self.statusBar().showMessage('专注编辑模式 · 按 F6 恢复侧栏与源码。',8000)
        else:
            self.blueprint.focus_presentation=False;self.designer.focus_presentation=False
            for widget,visible in self.focus_panels.items():widget.setVisible(visible)
            self.blueprint.property_scroll.setVisible(len(self.blueprint.canvas.selected_nodes())==1)
            self.designer.update_source_visibility()
            self.focus_panels={}
            self._apply_responsive_layout()
    def _apply_responsive_layout(self,*_):
        if not hasattr(self,'tree_panel') or not hasattr(self,'circuit_sidebar'):return
        compact=self.width()<1120
        if compact!=self.compact_layout:
            self.compact_layout=compact
            if compact:self.adaptive_panels_action.setChecked(False)
        if not compact:self.adaptive_panels_action.setChecked(False)
        self.adaptive_panels_action.setEnabled(compact and not self.focus_action.isChecked())
        if self.focus_action.isChecked():return
        show_panels=(not compact) or self.adaptive_panels_action.isChecked()
        self.tree_panel.setVisible(show_panels);self.circuit_sidebar.setVisible(show_panels);self.blueprint.library_panel.setVisible(show_panels);self.designer.property_scroll.setVisible(show_panels)
        self.properties.set_compact_layout(compact)
        if compact and not self._last_compact_layout and not (hasattr(self,'main_stack') and self.main_stack.currentWidget() is self.start_page):
            self.statusBar().showMessage('窗口较窄，工程树与工具侧栏已收起；按 F7 可临时显示。',8000)
        self._last_compact_layout=compact
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'adaptive_panels_action'):QTimer.singleShot(0,self._apply_responsive_layout)
    def _problem_dock(self):
        self.problem_dock=QDockWidget('工程提示',self);self.problem_dock.setObjectName('problemDock')
        self.problem_dock.setAllowedAreas(Qt.BottomDockWidgetArea);self.problem_dock.setFeatures(QDockWidget.DockWidgetClosable)
        self.problem_dock.setMinimumHeight(105)
        panel=QWidget();layout=QVBoxLayout(panel);layout.setContentsMargins(9,7,9,8);layout.setSpacing(5)
        self.problem_hint=QLabel('单击元件库后左键放置；元件库 Enter 在画布中心放置 · 布线 / 擦除工具：左键拖动 · Esc / 右键取消工具，普通模式右键不会删除 · 中键 / 空格+左键平移 · 滚轮缩放 · Delete 删除')
        self.circuit_hint=self.problem_hint.text()
        self.problem_hint.setObjectName('notice');self.problem_hint.setWordWrap(True);layout.addWidget(self.problem_hint)
        self.problems=QTreeWidget();self.problems.setHeaderLabels(['位置','说明']);self.problems.setColumnWidth(0,200);layout.addWidget(self.problems,1)
        self.problems.itemActivated.connect(self.open_budget_problem)
        self.problem_dock.setWidget(panel);self.addDockWidget(Qt.BottomDockWidgetArea,self.problem_dock)
        self.problem_action.toggled.connect(self.problem_dock.setVisible)
        self.problem_dock.visibilityChanged.connect(self.problem_action.setChecked)
        self.resizeDocks([self.problem_dock],[185],Qt.Vertical)
        self.problem_dock.hide()
    def _tree(self):
        panel=QWidget();self.tree_panel=panel;panel.setObjectName('panel');box=QVBoxLayout(panel);panel.setMinimumWidth(180);panel.setMaximumWidth(400)
        heading=QHBoxLayout();title=QLabel('工程关卡');title.setObjectName('section');heading.addWidget(title);heading.addStretch()
        self.tree_sort=ProjectTreeSort(self);heading.addWidget(self.tree_sort.button);box.addLayout(heading)
        self.search=QLineEdit();self.search.setObjectName('projectSearch');self.search.setPlaceholderText('搜索标题或关卡 ID');self.search.textChanged.connect(self.filter_tree);box.addWidget(self.search)
        self.tree=QTreeWidget();self.tree.setObjectName('projectTree');self.tree.setHeaderHidden(True);self.tree.setIndentation(16);self.tree.setIconSize(QSize(14,14));self.tree.setUniformRowHeights(True)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu);self.tree.customContextMenuRequested.connect(self.show_tree_menu)
        self.tree.setToolTip('右键关卡可打开、删除；右键工程或关卡可新建文件、恢复已删除关卡。')
        for signal in [self.tree.itemClicked,self.tree.itemActivated]:signal.connect(lambda item,_:self.open_level(item.data(0,Qt.UserRole)) if item.data(0,Qt.UserRole) else None)
        self.tree.setAccessibleName('工程关卡');self.search.setAccessibleName('搜索工程关卡');box.addWidget(self.tree,1)
        self.level_count=QLabel('');self.level_count.setObjectName('projectCount');box.addWidget(self.level_count);self.splitter.addWidget(panel)
    def create_tree_menu(self,item=None):
        menu=QMenu(self)
        if not self.project:return menu
        identifier=item.data(0,Qt.UserRole) if item else None
        new=QMenu('新建',menu);menu.addMenu(new);menu.new_menu=new;new.addAction('关卡…',self.new_level)
        for title,filename in [('文本文件…','new_file.txt'),('Simplex 脚本…','new_script.si'),('ISA 文件…','default.isa'),('汇编文件…','new_program.asm')]:
            new.addAction(title,lambda checked=False,name=filename,target=identifier:self.new_text_file(filename=name,identifier=target))
        if identifier:
            menu.addAction('打开关卡',lambda:self.open_level(identifier))
            action=menu.addAction('删除关卡…',lambda checked=False,target=identifier,project=self.project:self.delete_level_by_id(target,project))
            reason=self.level_deletion_block(identifier)
            if reason:action.setEnabled(False);action.setToolTip(reason)
        menu.setToolTipsVisible(True)
        menu.addSeparator();menu.addAction('恢复已删除关卡…',self.restore_level);menu.addAction('刷新关卡列表',self.refresh_tree)
        return menu
    def show_tree_menu(self,point):
        item=self.tree.currentItem() if point.x()<0 else self.tree.itemAt(point)
        menu=self.create_tree_menu(item)
        if menu.actions():menu.exec(self.tree.viewport().mapToGlobal(point))
        menu.deleteLater()
    def new_text_file(self,filename='new_file.txt',identifier=None):
        if not self.project:return
        project=self.project
        identifier=identifier or (self.current_document.id if self.current_document else 'main')
        dialog=NewTextFileDialog(self.project,identifier,filename,self)
        if dialog.exec()!=QDialog.Accepted:return
        if self.project is not project:return
        try:self.create_level_text_file(dialog.level.currentData(),dialog.filename.text())
        except (ValueError,OSError) as error:self.show_error(str(error))
    def create_level_text_file(self,identifier,name):
        if not self.flush_pending_properties():return False
        validate_text_filename(name);document=self.model.document(identifier);path=self.project.file_path(identifier,name)
        name=next((relative for relative,doc in document.texts.items() if os.path.normcase(str(doc.path))==os.path.normcase(str(path))),name)
        buffer=document.texts.get(name)
        if buffer and buffer.dirty:raise ProjectError(f'{name} 已有未保存内容，请先保存或改用其他文件名。')
        if buffer and buffer.existed and not path.exists():raise ProjectError(f'{name} 已从磁盘移除，请重新打开工程载入最新文件状态后再创建。')
        self.project.create_text_file(identifier,name)
        if buffer:buffer.mark_saved()
        self.open_level(identifier);self.file_editor.load_document(document)
        self.pages.setCurrentWidget(self.file_editor);self.file_editor.select_file(name);self.changed();return True
    def _related_document_active(self,document):
        return bool(document is not None and document is self.current_document and document.project is self.project)
    def related_file_action(self,action,relative,document):
        if not self._related_document_active(document):return
        try:
            if action=='new':self.new_text_file(identifier=document.id)
            elif action=='import':self.import_related_files(document=document)
            elif action=='rename':self.rename_related_file(relative,document=document)
            elif action=='delete':self.delete_related_file(relative,document=document)
        except (ValueError,OSError) as error:self.show_error(str(error))
    def refresh_related_files(self,selected=None):
        self.file_editor.load_document(self.current_document)
        if selected:self.file_editor.select_file(selected)
        if self.designer.level is self.current_document and self.designer.resources is not None:
            self.designer.rebuild()
        self.changed()
    def rename_related_file(self,relative,new_name=None,document=None):
        document=document or self.current_document
        if not self._related_document_active(document) or not self.flush_pending_properties():return False
        if new_name is None:
            dialog=RenameFileDialog(Path(relative).name,self)
            if dialog.exec()!=QDialog.Accepted:return False
            new_name=dialog.filename.text()
        if not self._related_document_active(document):return False
        renamed=LevelFiles(document).rename(relative,new_name)
        self.file_editor.forget_file_view(relative,renamed);self.refresh_related_files(renamed)
        self.statusBar().showMessage(f'已重命名：{relative} → {renamed}',5000);return True
    def delete_related_file(self,relative,document=None):
        document=document or self.current_document
        if not self._related_document_active(document) or not self.flush_pending_properties():return False
        if fixed_level_file(relative):raise ProjectError('这是关卡依赖的固定文件，不能从文件菜单删除。')
        text=f'从当前工程删除 {document.id}/{relative}？\n此文件的未保存内容也会删除，此操作不能撤销。'
        answer=QMessageBox.question(self,'删除文件',text,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if answer!=QMessageBox.Yes or not self._related_document_active(document):return False
        LevelFiles(document).delete(relative);self.file_editor.forget_file_view(relative);self.refresh_related_files()
        self.statusBar().showMessage(f'已删除：{relative}',5000);return True
    def import_related_files(self,paths=None,document=None):
        document=document or self.current_document
        if not self._related_document_active(document) or not self.flush_pending_properties():return False
        if paths is None:paths,_=QFileDialog.getOpenFileNames(self,'导入文件到当前关卡','','所有文件 (*)')
        imported=0;errors=[]
        for source in paths:
            if not self._related_document_active(document):break
            try:
                source=Path(source);path=self.project.file_path(document.id,validate_text_filename(source.name))
                operations=LevelFiles(document);operations.validate_import(source)
                overwrite=operations.exists_or_pending(source.name)
                if overwrite:
                    text=f'当前工程已存在 {document.id}/{source.name}，是否用导入文件覆盖？\n该文件的未保存内容也会被替换。'
                    answer=QMessageBox.question(self,'覆盖文件',text,QMessageBox.Yes|QMessageBox.No|QMessageBox.Cancel,QMessageBox.No)
                    if answer==QMessageBox.Cancel:break
                    if answer!=QMessageBox.Yes:continue
                if not self._related_document_active(document):break
                core=fixed_level_file(source.name)
                if core and document.dirty:
                    answer=QMessageBox.question(self,'导入关卡文件','替换固定关卡文件需要重新载入此关卡。是否先保存此关卡的未保存修改并继续？',QMessageBox.Save|QMessageBox.Cancel,QMessageBox.Cancel)
                    if answer!=QMessageBox.Save or not self._related_document_active(document):break
                    document.save()
                relative=operations.import_file(source,overwrite=overwrite);imported+=1
                self.file_editor.forget_file_view(relative)
                if core:
                    from ..workspace import LevelDocument
                    self.capture_view();self.designer.capture_view();replacement=LevelDocument(self.project,document.id)
                    self.model.documents[document.id]=replacement;self.open_documents[document.id]=replacement
                    self.current_document=None;self.open_level(document.id);document=replacement
                self.refresh_related_files(relative)
            except (ValueError,OSError) as error:errors.append(f'{Path(source).name}：{error}')
        if errors:self.show_error('\n'.join(errors),'导入文件')
        self.statusBar().showMessage(f'已导入 {imported} 个文件到当前关卡。',5000)
        return imported>0
    def create_circuit_transfer_dialog(self,mode):
        if not self.current_document or not self.model:return None
        if not self.flush_pending_properties():return None
        workspace=self.model;current=self.current_document
        def before_apply():
            if self.model is not workspace or self.current_document is not current:
                raise ProjectError('当前工程或关卡已切换，请重新打开电路导入导出窗口。')
            return self.flush_pending_properties()
        dialog=CircuitTransferDialog(workspace,current,mode,self,before_apply)
        dialog.applied.connect(self.circuit_transferred)
        return dialog
    def open_circuit_transfer(self,mode):
        dialog=self.create_circuit_transfer_dialog(mode)
        if dialog:
            dialog.exec();dialog.deleteLater()
    def circuit_transferred(self,target):
        if target is self.current_document:
            self.inspected_component_id=None;self.component_snapshot=None
            self.circuit_view.scene_model.clearSelection()
            size=target.metadata.get('size',64) if target.metadata else 64
            self.circuit_view.load_document(target.circuit,size)
            self.load_level_pages()
        self.changed()
        self.statusBar().showMessage(f'已替换 {target.title}（{target.id}）的初始电路，请保存工程；可在目标关卡电路页撤销。',12000)
    def _circuit_page(self):
        page=QWidget();layout=QVBoxLayout(page);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0)
        bar=QWidget();bar.setObjectName('workspaceHeader');row=QHBoxLayout(bar)
        row.addWidget(button('适合画布',lambda:self.circuit_view.fit_all()));row.addWidget(button('撤销',self.undo));row.addWidget(button('重做',self.redo));row.addWidget(button('旋转 R',lambda:self.circuit_view.rotate_selected()));row.addWidget(toolbar_separator())
        self.link_button=QPushButton('布线');self.link_button.setCheckable(True);row.addWidget(self.link_button)
        self.erase_button=QPushButton('擦除');self.erase_button.setCheckable(True);self.erase_button.setToolTip('开启后按住左键连续擦除，一次拖动可一步撤销；Esc / 右键退出。');row.addWidget(self.erase_button)
        delete_button=button('删除',lambda:self.circuit_view.delete_selection());delete_button.setProperty('actionRole','danger');row.addWidget(delete_button)
        row.addWidget(toolbar_separator());row.addWidget(button('前置解锁…',self.unlock_rule));row.addWidget(toolbar_separator())
        self.import_circuit_button=button('导入其它关…',lambda:self.open_circuit_transfer('import'));row.addWidget(self.import_circuit_button)
        self.export_circuit_button=button('导出其它关…',lambda:self.open_circuit_transfer('export'));row.addWidget(self.export_circuit_button)
        row.addStretch();self.zoom_label=QLabel('');row.addWidget(self.zoom_label);layout.addWidget(scrollable_toolbar(bar))
        self.wire_mode_notice=QLabel('布线模式 · 按住左键拖动绘制 · 拐点和分支自动分段，单击现有导线拆分 · Esc / 右键取消草稿并退出布线')
        self.wire_mode_notice.setObjectName('wireModeNotice');self.wire_mode_notice.setWordWrap(True);self.wire_mode_notice.hide()
        layout.addWidget(self.wire_mode_notice)
        self.erase_mode_notice=QLabel('擦除模式 · 按住左键连续删除元件和导线 · Ctrl+Z 撤销 · Esc / 右键退出')
        self.erase_mode_notice.setObjectName('wireModeNotice');self.erase_mode_notice.setWordWrap(True);self.erase_mode_notice.hide();layout.addWidget(self.erase_mode_notice)
        split=QSplitter();layout.addWidget(split,1);self.circuit_view=NativeCircuitView();split.addWidget(self.circuit_view)
        self.link_button.toggled.connect(self.circuit_view.set_link_mode)
        self.circuit_view.before_edit=self.flush_component_properties
        self.erase_button.toggled.connect(self.circuit_view.set_erase_mode)
        self.circuit_view.erase_mode_changed.connect(self.erase_button.setChecked);self.circuit_view.erase_mode_changed.connect(self.erase_mode_notice.setVisible)
        self.circuit_view.link_mode_changed.connect(self.link_button.setChecked)
        self.circuit_view.link_mode_changed.connect(self.exit_wiring_action.setEnabled)
        self.link_button.toggled.connect(self.wire_mode_notice.setVisible)
        self.circuit_view.changed.connect(self.changed);self.circuit_view.error.connect(self.show_error);self.circuit_view.level_requested.connect(self.open_level);self.circuit_view.selection_changed.connect(self.inspect_component);self.circuit_view.view_changed.connect(self.capture_view)
        self.circuit_sidebar=QTabWidget();self.circuit_sidebar.setMinimumWidth(260);self.circuit_sidebar.setMaximumWidth(400)
        side=QWidget();self.palette_panel=side;side.setObjectName('panel');box=QVBoxLayout(side);box.setContentsMargins(0,0,0,0)
        title=QLabel('原版元件库');title.setObjectName('section');box.addWidget(title)
        self.palette_group=ChoiceComboBox();self.palette_group.setObjectName('kindSelector');self.palette_group.addItems(['全部原版元件','地图与开发者元件','逻辑与运算','输入 / 输出']);self.palette_group.currentIndexChanged.connect(self.fill_palette);box.addWidget(self.palette_group)
        self.palette_search=QLineEdit();self.palette_search.setPlaceholderText('搜索元件名称或符号…');self.palette_search.setClearButtonEnabled(True);self.palette_search.setAccessibleName('搜索原版元件');self.palette_search.textChanged.connect(self.fill_palette);box.addWidget(self.palette_search)
        self.palette=PaletteList();self.palette.setMinimumHeight(220)
        self.palette.setAccessibleName('原版元件库');self.palette.itemClicked.connect(self.start_component_placement);self.palette.itemActivated.connect(self.place_component_from_keyboard);box.addWidget(self.palette,1)
        self.palette_empty=QLabel('没有匹配的元件，请修改关键词或分类。');self.palette_empty.setWordWrap(True);self.palette_empty.hide();box.addWidget(self.palette_empty)
        self.circuit_sidebar.addTab(side,'元件库')
        self.side_scroll=QScrollArea();self.side_scroll.setWidgetResizable(True);self.side_scroll.setFrameShape(QFrame.NoFrame);self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.component_properties=QWidget();property_box=QVBoxLayout(self.component_properties);property_box.setContentsMargins(0,0,0,0)
        title=QLabel('选中元件 · 原版属性');title.setObjectName('section');property_box.addWidget(title)
        self.component_info=QLabel('选择一个元件。');self.component_info.setWordWrap(True);property_box.addWidget(self.component_info)
        form=QFormLayout();self.component_form=form;self.component_fields={}
        for key,title in [('user_label','脚本端口名称'),('custom_string','标签'),('x','坐标 X'),('y','坐标 Y'),('word_size','位宽')]:
            field=IntegerLineEdit(1,64,title) if key=='word_size' else IntegerLineEdit(-32768,32767,title) if key in {'x','y'} else QLineEdit()
            self.component_fields[key]=field;form.addRow(title,field)
        property_box.addLayout(form)
        self.ram_settings=RAMSettingsEditor();self.ram_settings.hide();property_box.addWidget(self.ram_settings)
        self.ram_settings.edited.connect(self.component_field_edited);self.ram_settings.commit_requested.connect(self.queue_component_commit)
        self.special_settings=SpecialSettingsEditor();self.special_settings.hide();property_box.addWidget(self.special_settings)
        self.special_settings.edited.connect(self.component_field_edited);self.special_settings.commit_requested.connect(self.queue_component_commit)
        self.component_settings_info=QLabel();self.component_settings_info.setWordWrap(True);self.component_settings_info.hide();property_box.addWidget(self.component_settings_info)
        self.component_fixed=QCheckBox('固定元件');property_box.addWidget(self.component_fixed)
        self.component_pending_label=QLabel('属性将在保存或切换选择时自动应用。');self.component_pending_label.setWordWrap(True);property_box.addWidget(self.component_pending_label)
        for field in self.component_fields.values():
            field.textEdited.connect(self.component_field_edited);field.editingFinished.connect(self.queue_component_commit)
        self.component_fixed.toggled.connect(self.component_field_edited)
        self.component_fixed.toggled.connect(self.queue_component_commit);property_box.addStretch()
        self.side_scroll.setWidget(self.component_properties);self.circuit_sidebar.addTab(self.side_scroll,'属性');split.addWidget(self.circuit_sidebar);split.setSizes([1000,300]);self.pages.addTab(page,'电路')
    def load_project(self,project,active_level='main',views=None):
        if self.shared_resources_dialog:
            self.shared_resources_dialog.close();self.shared_resources_dialog.deleteLater();self.shared_resources_dialog=None
        from ..component_budget import ComponentBudgetChecker
        self.budget_checker=ComponentBudgetChecker(project)
        self.problem_update_timer.stop();self.problems.clear();self.statusBar().clearMessage();self._budget_status_message=''
        self.inspected_component_id=None;self.component_snapshot=None
        self.project=project;self.model=Workspace(project);self.open_documents={};self.current_document=None
        if views is not None:self.model.views=views
        self.palette_icon_cache.clear()
        self.circuit_view.set_sprite_directory(discover_component_sprites(project.source,project.config.get('compiler_game') or project.config.get('compiler_dir','')))
        self.document_tabs.blockSignals(True)
        while self.document_tabs.count():self.document_tabs.removeTab(0)
        self.document_tabs.blockSignals(False);self.project_title.setText(project.name)
        self.project_title.setToolTip(f'工程副本：{project.campaign}');self.tree_sort.load_state(self.model.views.get('project_tree_sort','az'));self.refresh_tree()
        identifiers={info.id for info in project.levels()}
        if active_level is None:self.clear_current_document()
        else:self.open_level(active_level if active_level in identifiers else 'main')
        self.refresh_title()
        self.tab_menus.load_state(self.model.views.get('tab_preferences',{}))
        self.problem_update_timer.start()
        self.save_all_action.setEnabled(True);self.export_action.setEnabled(True)
        self.main_stack.setCurrentWidget(self.splitter);self._remember_recent_project(project)
    def refresh_tree(self):
        self.tree.clear()
        if not self.project:return
        root=QTreeWidgetItem([self.project.name]);root.setIcon(0,icon('folder'));self.tree.addTopLevelItem(root)
        for info in self.project.levels():
            doc=self.model.documents.get(info.id);title=doc.title if doc else info.title
            item=QTreeWidgetItem([f'{title}  ·  {info.id}'+(' *' if doc and doc.dirty else '')]);item.setData(0,Qt.UserRole,info.id);item.setIcon(0,icon('node'));root.addChild(item)
        root.setExpanded(True);self.tree_sort.apply();self.level_count.setText(f'{root.childCount()} 个关卡');self.filter_tree(self.search.text())
    def update_tree_labels(self):
        root=self.tree.topLevelItem(0)
        if not root or not self.model:return
        for i in range(root.childCount()):
            item=root.child(i);doc=self.model.documents.get(item.data(0,Qt.UserRole))
            if doc:item.setText(0,f'{doc.title}  ·  {doc.id}'+(' *' if doc.dirty or (doc is self.current_document and (self.properties.has_pending_numbers or (hasattr(self,'blueprint') and self.blueprint.has_pending_properties))) else ''))
        self.filter_tree(self.search.text())
    def filter_tree(self,text):
        root=self.tree.topLevelItem(0)
        if root:
            for i in range(root.childCount()):root.child(i).setHidden(text.lower() not in root.child(i).text(0).lower())
    def open_level(self,identifier):
        if not self.model or not identifier:return
        if not self.flush_pending_properties():
            if self.current_document:
                self.document_tabs.blockSignals(True)
                for i in range(self.document_tabs.count()):
                    if self.document_tabs.tabData(i)==self.current_document.id:self.document_tabs.setCurrentIndex(i)
                self.document_tabs.blockSignals(False)
            return
        if self.current_document and self.current_document.id==identifier:return
        try:document=self.model.document(identifier)
        except (ValueError,OSError) as error:self.show_error(str(error));return
        self.capture_view();self.inspected_component_id=None;self.component_snapshot=None;self.opening_level=True;self.current_document=document
        self.open_documents[identifier]=document
        index=next((i for i in range(self.document_tabs.count()) if self.document_tabs.tabData(i)==identifier),-1)
        if index<0:
            index=self.document_tabs.addTab(document.title);self.document_tabs.setTabData(index,identifier)
        self.document_tabs.blockSignals(True);self.document_tabs.setCurrentIndex(index);self.document_tabs.blockSignals(False)
        size=document.metadata.get('size',64) if document.metadata else 64
        self.circuit_view.load_document(document.circuit,size);self.restore_view(identifier)
        self.opening_level=False
        self.palette_group.setCurrentIndex(1 if identifier=='main' else 0);self.fill_palette()
        if document.circuit_error:self.show_error(document.circuit_error,'circuit.data')
        self.pages.setEnabled(True);self.save_action.setEnabled(True);self.compile_action.setEnabled(True);self.undo_action.setEnabled(True);self.redo_action.setEnabled(True)
        self.refresh_title();self.load_level_pages()
        root=self.tree.topLevelItem(0)
        if root:
            for i in range(root.childCount()):
                if root.child(i).data(0,Qt.UserRole)==identifier:self.tree.setCurrentItem(root.child(i));break
        self.tab_menus.document_opened(identifier)
    def agent_refresh_document(self,document):
        """Refresh shared buffers after an agent transaction on the GUI thread."""
        if self.current_document is not document:return
        self.load_level_pages()
        if document.metadata:
            self.circuit_view.size=document.metadata.get('size',64)
            self.circuit_view.viewport().update()
        self.changed()

    def load_level_pages(self):
        self.blueprint.canvas.inline_editors_enabled=self.pages.currentWidget() is self.blueprint
        self.properties.load_document(self.current_document,self.model);self.file_editor.load_document(self.current_document);self.designer.load_document(self.current_document,self.model)
        self.blueprint.load_document(self.current_document,self.model)
    def blueprint_source_changed(self):
        self.file_editor.refresh_current();self.changed()
    def open_source_location(self,file,line,column=1):
        if not self.current_document or file not in self.current_document.files():
            self.show_error(f'无法在当前关卡中找到诊断文件：{file}','脚本诊断');return
        if self.focus_action.isChecked():self.focus_action.setChecked(False)
        editor=self.file_editor
        self.pages.setCurrentWidget(editor)
        matches=editor.files.findItems(file,Qt.MatchExactly)
        if matches:editor.files.setCurrentItem(matches[0])
        editor.open_file(file);cursor=editor.editor.textCursor();cursor.movePosition(QTextCursor.Start)
        cursor.movePosition(QTextCursor.Down,QTextCursor.MoveAnchor,max(0,line-1));cursor.movePosition(QTextCursor.Right,QTextCursor.MoveAnchor,min(max(0,column-1),len(cursor.block().text())))
        editor.editor.setTextCursor(cursor);editor.editor.setFocus();editor.editor.centerCursor()
    def page_changed(self,index):
        self.blueprint.canvas.inline_editors_enabled=index==4
        if index==2 and self.designer.needs_fit:QTimer.singleShot(0,self.designer.fit)
        if index==4:self.blueprint.refresh_context()
        if index==3:self.file_editor.refresh_current()
        if hasattr(self,'problem_hint'):
            self.problem_hint.setText('蓝图：节点库放置 · 数据/执行引脚连线 · Simplex 与蓝图双向编写 · 标题栏锤子按钮编译 · 中键平移 · 滚轮缩放' if index==4 else self.circuit_hint)
    def layout_changed(self):
        if self.file_editor.current_relative=='ui.txt':self.file_editor.refresh_current()
        self.blueprint.refresh_context()
        self.changed()
    def metadata_changed(self):
        self.file_editor.refresh_current() if self.file_editor.current_relative=='meta.txt' else None
        if self.current_document and self.current_document.metadata and not self.current_document.metadata_error:
            self.circuit_view.size=self.current_document.metadata.get('size',64);self.circuit_view.viewport().update()
        self.normalize_current_foundry_ports();self.changed()
    def file_changed(self,path,source):
        path=path.casefold()
        if path=='meta.txt':self.properties.load_document(self.current_document,self.model)
        if path=='meta.txt':self.normalize_current_foundry_ports()
        if path=='ui.txt':self.designer.reload_source()
        if path=='test.si' and hasattr(self,'blueprint'):self.blueprint.request_source_refresh(self.pages.currentIndex()==4)
        self.changed()
    def _tab_selected(self,index):
        if index>=0:self.open_level(self.document_tabs.tabData(index))
    def close_document(self,identifier):
        if self.current_document and self.current_document.id==identifier and not self.flush_pending_properties():return False
        doc=self.open_documents.get(identifier)
        if not doc:
            index=next((i for i in range(self.document_tabs.count()) if self.document_tabs.tabData(i)==identifier),-1)
            if index>=0:self.document_tabs.removeTab(index)
            if not self.document_tabs.count():self.clear_current_document()
            self.tab_menus.document_closed(identifier)
            self._persist_session()
            return True
        if doc.dirty:
            answer=QMessageBox.question(self,'未保存的关卡',f'保存 {doc.title} 的修改？',QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Save)
            if answer==QMessageBox.Cancel:return False
            if answer==QMessageBox.Save:
                try:doc.save();self.check_component_budgets()
                except (ValueError,OSError) as error:self.show_error(str(error));return False
            elif answer==QMessageBox.Discard:self.model.documents.pop(identifier,None)
        self.capture_view();self.open_documents.pop(identifier,None)
        index=next(i for i in range(self.document_tabs.count()) if self.document_tabs.tabData(i)==identifier)
        self.document_tabs.blockSignals(True);self.document_tabs.removeTab(index);self.document_tabs.blockSignals(False)
        if self.document_tabs.count():self.open_level(self.document_tabs.tabData(self.document_tabs.currentIndex()))
        else:self.clear_current_document()
        self.tab_menus.document_closed(identifier)
        self._persist_session()
        return True
    def clear_current_document(self):
        self.capture_view();self.inspected_component_id=None;self.component_snapshot=None;self.current_document=None
        self.circuit_view.set_link_mode(False);self.circuit_view.load_document(None)
        self.load_level_pages();self.pages.setEnabled(False)
        self.palette.clear();self.component_info.setText('请选择关卡和元件。')
        for field in self.component_fields.values():field.clear()
        self.component_properties.setEnabled(False)
        for action in [self.compile_action,self.save_action,self.undo_action,self.redo_action]:action.setEnabled(False)
        self.tree.clearSelection();self.refresh_title();self.update_tree_labels()
    def fill_palette(self,*args):
        enabled=self.palette.updatesEnabled()
        self.palette.setUpdatesEnabled(False)
        try:self._fill_palette()
        finally:self.palette.setUpdatesEnabled(enabled)
    def _fill_palette(self):
        self.palette.clear()
        if not self.current_document or not self.current_document.circuit:return
        group=self.palette_group.currentIndex()
        query=self.palette_search.text().strip().casefold()
        for item in self.current_document.circuit.catalog.all():
            if not item.creatable:continue
            if item.kind in FOUNDRY_PORT_KINDS:continue
            if group==1 and not (item.developer or item.kind in {1,2,4,7}):continue
            if group==2 and (item.developer or item.kind in {79,81,106}):continue
            if group==3 and item.kind not in (set(range(60,78))-{66})|{40,58,79,80,81,106}:continue
            name=port_display_name(item)
            if query and query not in (name+' '+item.name+' '+item.symbol).casefold():continue
            row=QListWidgetItem(name);row.setData(Qt.UserRole,item.kind)
            note='\n配置通关生成工坊元件后，自动用作元件接口。' if item.kind in FOUNDRY_KIND_MAP else ''
            row.setToolTip(f'{name}\n{item.symbol}{note}')
            row.setIcon(self.palette_icon(item));self.palette.addItem(row)
        self.palette_empty.setVisible(self.palette.count()==0)
    def palette_icon(self,definition):
        key=(definition.kind,definition.symbol,definition.kind in {41,59},self.circuit_view.component_theme())
        if key in self.palette_icon_cache:return self.palette_icon_cache[key]
        canvas=QPixmap(84,58);canvas.fill(Qt.transparent);painter=QPainter(canvas);painter.setRenderHint(QPainter.Antialiasing)
        sprite=self.circuit_view.sprite_pixmap(definition.symbol,key[2])
        if not sprite.isNull():
            scaled=sprite.scaled(78,52,Qt.KeepAspectRatio,Qt.SmoothTransformation)
            painter.drawPixmap((84-scaled.width())//2,(58-scaled.height())//2,scaled)
        else:
            painter.setBrush(theme_color('#263548',self.circuit_view));painter.setPen(QPen(theme_color('#61758e',self.circuit_view),1))
            painter.drawRoundedRect(14,12,56,34,6,6);painter.setBrush(QColor('#7bcee0'));painter.setPen(Qt.NoPen)
            painter.drawEllipse(8,26,7,7);painter.setBrush(QColor('#e5b36e'));painter.drawEllipse(69,26,7,7)
        painter.end();result=QIcon(canvas);self.palette_icon_cache[key]=result;return result
    def refresh_palette_icons(self):
        if not self.current_document or not self.current_document.circuit:return
        catalog=self.current_document.circuit.catalog
        for index in range(self.palette.count()):
            row=self.palette.item(index);definition=catalog.get(row.data(Qt.UserRole))
            if definition:row.setIcon(self.palette_icon(definition))
    def start_component_placement(self,item):
        if not self.current_document or not self.current_document.circuit:return
        if not self.flush_component_properties():return
        self.circuit_view.set_erase_mode(False)
        if self.link_button.isChecked():self.link_button.setChecked(False)
        kind=item.data(Qt.UserRole);attributes={}
        if self.current_document.circuit.port_conversion_enabled:
            if kind in {60,68}:attributes['word_size']=1
            kind=FOUNDRY_KIND_MAP.get(kind,kind)
        if kind in {41,59}:
            names=[level.id for level in self.project.levels() if level.id!='main']
            name,ok=QInputDialog.getItem(self,'关卡节点','关联工程中的关卡',names,0,False)
            if not ok:return
            attributes={'user_label':name,'rotation':3}
        if self.circuit_view.begin_placement(kind,attributes):self.circuit_view.setFocus()
    def place_component_from_keyboard(self,item):
        self.start_component_placement(item)
        view=self.circuit_view
        if view.placement_kind is None:return
        view._move_placement_ghost(view.viewport().rect().center());view.place_placement();view.cancel_placement()
    def inspect_component(self,identities):
        if self.applying_component:return
        if not self.current_document or not self.current_document.circuit:return
        if not self.flush_component_properties():
            self.applying_component=True
            try:self.circuit_view.select_ids([self.inspected_component_id])
            finally:self.applying_component=False
            return
        self.inspected_component_id=None;self.component_snapshot=None
        self.component_properties.setEnabled(len(identities)==1)
        if len(identities)!=1:
            self.component_info.setText('选择一个元件以编辑，或框选多个元件。')
            if not identities:self.circuit_sidebar.setCurrentIndex(0)
            return
        self.circuit_sidebar.setCurrentIndex(1)
        c=self.current_document.circuit.component(identities[0]);definition=self.current_document.circuit.catalog.get(c.kind)
        name=port_display_name(definition) if definition and c.kind in SINGLE_PORT_KINDS else definition.symbol if definition else '未知元件'
        self.component_info.setText(f'{name}\nID {c.permanent_id} · 旋转 {c.rotation}')
        self.component_info.setToolTip(definition.symbol if definition else '')
        for key,field in self.component_fields.items():
            value=getattr(c,key)
            if isinstance(field,IntegerLineEdit):field.setValue(value)
            else:field.setText(value)
        self.component_form.setRowVisible(self.component_fields['custom_string'],c.kind not in {46,101})
        self.ram_settings.setVisible(c.kind==118)
        if c.kind==118:self.ram_settings.load(c.settings)
        self.special_settings.setVisible(c.kind in SPECIAL_SETTINGS_KINDS)
        if c.kind in SPECIAL_SETTINGS_KINDS:self.special_settings.load(c)
        info=''
        if c.kind in {41,59}:
            complete=bool(c.settings and c.settings[0])
            info='完成状态：'+('已完成' if complete else '未完成')+'（游戏运行时更新）'
            if c.kind==41:
                delay=str(c.settings[1]) if complete and len(c.settings)>1 and c.settings[1]<(1<<64)-1 else '未记录'
                info+='\n最低延迟：'+delay+'（只读）'
        elif c.kind==52:info='按住按钮输出 1，松开输出 0。此元件无需手工参数。'
        elif c.kind==93:info='输入：读取下一条、存储设置、设置值（16 位）。输出：事件等待、事件类型（8 位）、事件值（24 位）。'
        elif c.kind==89:info='输入的 8 个位分别控制七段及小数点。'
        self.component_settings_info.setText(info);self.component_settings_info.setVisible(bool(info))
        self.component_fixed.setChecked(c.is_immutable)
        self.inspected_component_id=c.permanent_id;self.component_snapshot=self.component_field_values()
        self.component_pending_label.setText('属性将在保存或切换选择时自动应用。')
    def normalize_current_foundry_ports(self):
        document=self.current_document
        if not document or not document.circuit:return True
        if not self.flush_component_properties():return False
        document.refresh_metadata()
        if document.metadata_error:return True
        try:
            if not document.circuit.normalize_foundry_ports():return True
            identity=self.inspected_component_id;self.component_snapshot=None
            self.circuit_view.rebuild()
            if identity is not None:
                self.circuit_view.select_ids([identity]);self.inspect_component([identity])
            return True
        except ValueError as error:self.show_error(str(error),'工坊接口');return False
    def component_field_values(self):
        ram=() if self.ram_settings.isHidden() else self.ram_settings.snapshot()
        special=() if self.special_settings.isHidden() else self.special_settings.snapshot()
        return tuple(field.text() for field in self.component_fields.values())+(self.component_fixed.isChecked(),ram,special)
    def queue_component_commit(self,*_):
        document=self.current_document;identity=self.inspected_component_id
        if identity is not None:QTimer.singleShot(0,lambda:self.apply_component_properties() if self.current_document is document and self.inspected_component_id==identity else None)
    def component_field_edited(self,*_):
        pending=self.component_snapshot is not None and self.component_field_values()!=self.component_snapshot
        self.component_pending_label.setText('属性待应用；保存或切换选择时会自动应用。' if pending else '属性将在保存或切换选择时自动应用。')
        self.refresh_title()
    def flush_component_properties(self):
        if self.applying_component or self.component_snapshot is None or self.component_field_values()==self.component_snapshot:return True
        return self.apply_component_properties()
    def apply_component_properties(self):
        if not self.current_document or not self.current_document.circuit or self.inspected_component_id is None:return True
        if self.component_snapshot==self.component_field_values():return True
        circuit=self.current_document.circuit
        try:
            c=circuit.component(self.inspected_component_id)
            settings=(self.ram_settings.value() if c.kind==118 else self.special_settings.value()
                      if c.kind in SPECIAL_SETTINGS_KINDS else list(c.settings))
            if not isinstance(settings,list) or any(not isinstance(n,int) or not 0<=n<2**64 for n in settings):raise ValueError('设置必须是无符号 64 位整数数组。')
            custom_string=self.component_fields['custom_string'].text()
            if c.kind in {46,101}:
                expression=self.special_settings.numeric_text()
                custom_string=c.custom_string if expression is None else expression
            x=self.component_fields['x'].value();y=self.component_fields['y'].value();word_size=self.component_fields['word_size'].value()
            dx=x-c.x;dy=y-c.y
            self.applying_component=True;circuit.begin_edit_group()
            try:
                circuit.update(c.permanent_id,user_label=self.component_fields['user_label'].text(),custom_string=custom_string,word_size=word_size,settings=settings,is_immutable=self.component_fixed.isChecked())
                if dx or dy:circuit.move([c.permanent_id],dx,dy)
            finally:circuit.end_edit_group();self.applying_component=False
            if c.kind==118:self.ram_settings.load(settings)
            elif c.kind in SPECIAL_SETTINGS_KINDS:
                self.component_fields['custom_string'].setText(custom_string);self.special_settings.load(c)
            self.component_snapshot=self.component_field_values();self.component_pending_label.setText('属性已应用。')
            document=self.current_document
            # A selection signal may run inside an item's mouse event. Let it finish
            # before rebuilding graphics items (including the event's receiver).
            QTimer.singleShot(0,lambda:self.refresh_component_canvas(document))
            self.changed();return True
        except ValueError as error:self.show_error(str(error),'元件属性');return False
    def refresh_component_canvas(self,document):
        if self._closing or self.current_document is not document:return
        if QApplication.mouseButtons()!=Qt.NoButton or self.circuit_view.drag_origin is not None:
            QTimer.singleShot(30,lambda:self.refresh_component_canvas(document));return
        self.circuit_view.rebuild()
    def changed(self):
        self.refresh_title();self.update_tree_labels()
        if not hasattr(self,'problem_update_timer'):return
        # Operation errors describe the previous edit, not the new document state.
        for index in reversed(range(self.problems.topLevelItemCount())):
            item=self.problems.topLevelItem(index)
            if item.data(0,Qt.UserRole)=='editor_error':
                if self.statusBar().currentMessage()==item.text(1):self.statusBar().clearMessage()
                self.problems.takeTopLevelItem(index)
        if self.model and not self._closing:self.problem_update_timer.start()
    def update_live_problems(self):
        if not self.model or self._closing:return
        self.refresh_document_problems()
        self.check_component_budgets(live=True)
    def refresh_document_problems(self):
        from ..metadata import MetaDocument
        from ..ui_layout import UILayoutDocument
        for index in reversed(range(self.problems.topLevelItemCount())):
            item=self.problems.topLevelItem(index)
            if item.data(0,Qt.UserRole)!='document_error':continue
            previous_message=item.text(1)
            identifier,relative=item.data(0,Qt.UserRole+1)
            try:
                document=self.model.documents.get(identifier)
                if relative=='circuit.data':
                    if document and document.circuit_error:continue
                else:
                    buffer=document.texts.get(relative) if document else None
                    text=buffer.text if buffer else self.project.read_file(identifier,relative).decode('utf-8-sig')
                    if relative=='meta.txt':MetaDocument.parse(text).validate_fields()
                    else:UILayoutDocument.parse(text)
            except FileNotFoundError:pass
            except (ValueError,OSError) as error:
                item.setText(1,str(error))
                if hasattr(error,'line'):item.setText(0,f'{relative}:{error.line}')
                if self.statusBar().currentMessage()==previous_message:self.statusBar().showMessage(str(error),12000)
                continue
            if self.statusBar().currentMessage()==previous_message:self.statusBar().clearMessage()
            self.problems.takeTopLevelItem(index)
    def refresh_title(self):
        pending_numbers=(hasattr(self,'properties') and self.properties.has_pending_numbers) or (hasattr(self,'blueprint') and self.blueprint.has_pending_properties)
        name=self.project.name if self.project else '未打开工程';dirty=bool(self.model and self.model.dirty) or pending_numbers or (self.component_snapshot is not None and self.component_field_values()!=self.component_snapshot)
        self.setWindowTitle(f'{name}{" *" if dirty else ""} — TC 原版关卡编辑器')
        if hasattr(self,'project_title'):self.project_title.setText(name+(' *' if dirty else ''))
        if hasattr(self,'document_tabs'):
            for i in range(self.document_tabs.count()):
                doc=self.open_documents.get(self.document_tabs.tabData(i))
                if doc:self.document_tabs.setTabText(i,doc.title+(' *' if doc.dirty or (doc is self.current_document and pending_numbers) else ''))
    def flush_pending_properties(self):
        if not self.blueprint.flush_property_edits():
            self.pages.setCurrentWidget(self.blueprint);return False
        if not self.properties.flush_pending_numbers():
            self.pages.setCurrentWidget(self.properties);self.statusBar().showMessage(self.properties.error_label.text(),12000);return False
        return self.flush_component_properties()
    def save_current(self):
        if not self.current_document:return False
        if not self.flush_pending_properties():return False
        if not self.normalize_current_foundry_ports():return False
        try:self.capture_view();self.designer.capture_view();self.current_document.save();self.model.save_views();self.save_session();self.changed();self.statusBar().showMessage('当前关卡已保存到工程。',5000);self.check_component_budgets();return True
        except (ValueError,OSError) as error:self.show_error(str(error));return False
    def clear_budget_problems(self):
        for index in reversed(range(self.problems.topLevelItemCount())):
            if self.problems.topLevelItem(index).data(0,Qt.UserRole) in {'component_budget','component_budget_error'}:self.problems.takeTopLevelItem(index)
    def check_component_budgets(self,exporting=False,live=False):
        from ..codec import encode_circuit
        if not self.model:return True
        self.problem_update_timer.stop()
        overrides={}
        try:
            for identifier,document in self.model.documents.items():
                text=document.texts.get('meta.txt')
                if text and text.dirty:overrides[identifier,'meta.txt']=text.bytes()
                if identifier=='main' and document.circuit and document.circuit.dirty:
                    overrides[identifier,'circuit.data']=encode_circuit(document.circuit.data)
            issues=self.budget_checker.check(overrides,force=exporting)
        except (ValueError,OSError) as error:
            self.clear_budget_problems()
            message=('拒绝导出，' if exporting else '' if live else '保存已完成，')+'基础元件检查未完成：'+str(error)
            item=QTreeWidgetItem(['元件预算检查',message]);item.setData(0,Qt.UserRole,'component_budget_error');self.problems.addTopLevelItem(item)
            if not live:
                self.problem_dock.show();self.problem_dock.raise_();self.statusBar().showMessage(message,15000);self._budget_status_message=message
            elif self.statusBar().currentMessage()==self._budget_status_message:
                self.statusBar().showMessage(message,15000);self._budget_status_message=message
            return False
        self.clear_budget_problems()
        for issue in issues:
            item=QTreeWidgetItem([issue.level_id,str(issue)]);item.setData(0,Qt.UserRole,'component_budget')
            item.setToolTip(1,str(issue)+'\n双击定位关卡预算；添加至少一种基础元件、保留前置解锁，或隐藏元件栏。')
            self.problems.addTopLevelItem(item)
        if issues:
            message=('拒绝导出：' if exporting else '' if live else '保存已完成，但')+f'{len(issues)} 个关卡缺少可用基础元件，请查看工程提示。'
            if not live:self.problem_dock.show();self.problem_dock.raise_()
            if not live or self.statusBar().currentMessage()==self._budget_status_message:
                self.statusBar().showMessage(message,15000);self._budget_status_message=message
        elif self._budget_status_message and self.statusBar().currentMessage()==self._budget_status_message:
            self.statusBar().clearMessage();self._budget_status_message=''
        return not issues
    def open_budget_problem(self,item,column=0):
        if item.data(0,Qt.UserRole)!='component_budget':return
        identifier=item.text(0);self.open_level(identifier)
        if self.current_document and self.current_document.id==identifier:
            self.pages.setCurrentWidget(self.properties);self.properties.tabs.setCurrentIndex(1)
    def compile_current_script(self):
        if not self.current_document:return False
        if not self.flush_pending_properties():return False
        self.pages.setCurrentWidget(self.blueprint);self.blueprint.capture_view();self.blueprint.check();return True
    def save_all(self):
        if not self.model:return True
        if not self.flush_pending_properties():return False
        if not self.normalize_current_foundry_ports():return False
        try:self.capture_view();self.designer.capture_view();self.model.save_all();self.save_session();self.changed();self.statusBar().showMessage('全部修改已保存到工程副本。',5000);self.check_component_budgets();return True
        except (ValueError,OSError) as error:self.show_error(str(error));return False
    def undo(self):
        page=self.pages.currentIndex()
        if page==1:self.properties.undo()
        elif page==2:self.designer.undo()
        elif page==3:self.file_editor.undo()
        elif page==4:self.blueprint.undo()
        else:self.circuit_view.undo()
    def redo(self):
        page=self.pages.currentIndex()
        if page==1:self.properties.redo()
        elif page==2:self.designer.redo()
        elif page==3:self.file_editor.redo()
        elif page==4:self.blueprint.redo()
        else:self.circuit_view.redo()
    def show_error(self,message,location='工程'):
        relative=location.split(':',1)[0]
        source=[self.current_document.id,relative] if self.current_document and relative in {'meta.txt','ui.txt','circuit.data'} else None
        for index in reversed(range(self.problems.topLevelItemCount())):
            previous=self.problems.topLevelItem(index)
            if (previous.data(0,Qt.UserRole)=='editor_error'
                    or source is not None and previous.data(0,Qt.UserRole)=='document_error' and previous.data(0,Qt.UserRole+1)==source):
                self.problems.takeTopLevelItem(index)
        item=QTreeWidgetItem([location,message])
        if self.current_document and relative in {'meta.txt','ui.txt','circuit.data'}:
            item.setData(0,Qt.UserRole,'document_error');item.setData(0,Qt.UserRole+1,source)
        else:item.setData(0,Qt.UserRole,'editor_error')
        self.problems.insertTopLevelItem(0,item)
        self.problem_dock.show();self.problem_dock.raise_();self.statusBar().showMessage(message,12000)
    def capture_view(self):
        if hasattr(self,'blueprint'):self.blueprint.capture_view()
        if hasattr(self,'zoom_label'):self.zoom_label.setText(f'{self.circuit_view.transform().m11()*100:.0f}%')
        if self.opening_level or not self.model or not self.current_document:return
        point=self.circuit_view.mapToScene(self.circuit_view.viewport().rect().center())
        self.model.views.setdefault('circuits',{})[self.current_document.id]={'scale':self.circuit_view.transform().m11(),'center':[point.x(),point.y()]}
    def restore_view(self,identifier):
        view=self.model.views.get('circuits',{}).get(identifier)
        if view:
            self.circuit_view.resetTransform();self.circuit_view.scale(view['scale'],view['scale']);center_canvas(self.circuit_view,QPointF(*view['center']))
    def save_session(self):
        if self.project:
            open_levels=[self.document_tabs.tabData(i) for i in range(self.document_tabs.count())]
            self.settings.save(self.project.manifest,active_level=self.current_document.id if self.current_document else None,tab=self.pages.currentIndex(),open_levels=open_levels,tabs_state=self.tab_menus.state())
    def _persist_session(self):
        try:self.save_session()
        except (ValueError,OSError):pass
    def restore_session(self):
        state=self.settings.load()
        if state['status']!='ready':return False
        try:
            active_level=state.get('active_level','main')
            self.load_project(Project.open(state['manifest']),active_level=active_level)
            titles={info.id:info.title for info in self.project.levels()}
            open_levels=[]
            saved_levels=state.get('open_levels',[]) if state.get('session_version',0)>=2 else []
            for identifier in [*saved_levels,active_level]:
                if identifier in titles and identifier not in open_levels:open_levels.append(identifier)
            self.document_tabs.blockSignals(True)
            while self.document_tabs.count():self.document_tabs.removeTab(0)
            selected=0
            for identifier in open_levels:
                index=self.document_tabs.addTab(titles[identifier]);self.document_tabs.setTabData(index,identifier)
                if identifier==active_level:selected=index
            self.document_tabs.setCurrentIndex(selected);self.document_tabs.blockSignals(False)
            tab=state.get('tab',0)
            if state.get('session_version',0)<3:tab={3:4,4:3,5:4}.get(tab,tab)
            self.pages.setCurrentIndex(min(max(tab,0),self.pages.count()-1));self.tab_menus.load_state(state.get('tabs_state',self.model.views.get('tab_preferences',{})));return True
        except (ValueError,OSError) as error:self.show_error(str(error));return False
    def confirm_project_change(self):
        if not self.flush_pending_properties():return False
        if not self.model or not self.model.dirty:return True
        answer=QMessageBox.question(self,'未保存的工程','保存工程中的修改？',QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Save)
        return self.save_all() if answer==QMessageBox.Save else answer==QMessageBox.Discard
    def choose_project(self):
        if not self.confirm_project_change():return
        dialog=ProjectWizard(self)
        if dialog.exec()==QDialog.Accepted:self.load_project(dialog.project)
    def open_project(self):
        if not self.confirm_project_change():return
        path,_=QFileDialog.getOpenFileName(self,'打开原版关卡工程','','工程 (project.tclevel.json *.tclevel.json)')
        if path:
            try:self.load_project(Project.open(path))
            except (ValueError,OSError) as error:self.show_error(str(error))
    def _clean_for_directory_action(self):
        if not self.model:return False
        if not self.flush_pending_properties():return False
        if self.model.dirty:
            answer=QMessageBox.question(self,'保存后管理关卡','目录操作需要先保存当前修改，是否保存？',QMessageBox.Save|QMessageBox.Cancel,QMessageBox.Save)
            return answer==QMessageBox.Save and self.save_all()
        return True
    def new_level(self):
        if not self.project:return
        identifier,ok=QInputDialog.getText(self,'新建关卡','新关卡目录 ID')
        if not ok:return
        if not self.flush_pending_properties():return
        try:self.project.create_level(identifier,identifier);self.refresh_tree();self.open_level(identifier)
        except (ValueError,OSError) as error:self.show_error(str(error))
    def copy_level(self):
        if not self.current_document or not self._clean_for_directory_action():return
        identifier,ok=QInputDialog.getText(self,'复制关卡','新关卡目录 ID',text=self.current_document.id+'_copy')
        if not ok:return
        try:self.project.copy_level(self.current_document.id,identifier);self.refresh_tree();self.open_level(identifier)
        except (ValueError,OSError) as error:self.show_error(str(error))
    def _reload_after_crud(self,active):
        self.load_project(self.project);self.open_level(active if (self.project.campaign/active/'meta.txt').exists() else 'main')
    def rename_current_level(self):
        if not self.current_document or not self._clean_for_directory_action():return
        old=self.current_document.id
        if old.casefold()=='main':self.show_error('不能更改 main 的目录 ID。');return
        identifier,ok=QInputDialog.getText(self,'更改目录 ID','新的关卡目录 ID',text=old)
        if not ok or identifier==old:return
        try:
            impacts=reference_impact(self.project,old)
            if impacts and QMessageBox.question(self,'引用影响','将更新地图和可识别的配置引用：\n'+'\n'.join(item['text'] for item in impacts)+'\n\n脚本引用需手动核对。是否继续？',QMessageBox.Yes|QMessageBox.Cancel,QMessageBox.Cancel)!=QMessageBox.Yes:return
            rename_level(self.project,old,identifier,confirmed=True);self._reload_after_crud(identifier)
        except (ValueError,OSError) as error:self.show_error(str(error))
    def delete_current_level(self):
        if self.current_document:self.delete_level_by_id(self.current_document.id)
    def level_deletion_block(self,identifier):
        if identifier.casefold()=='main':return 'main 是关卡地图入口，不能删除。'
        try:self.project.check_compatibility_id(identifier)
        except ProjectError:return f'{identifier} 是原生兼容入口，不能删除；可以修改标题、电路和脚本。'
        return ''
    def delete_level_by_id(self,identifier,expected_project=None):
        if not self.project or (expected_project is not None and self.project is not expected_project):return
        project=self.project
        try:
            reason=self.level_deletion_block(identifier)
            if reason:self.show_error(reason);return
            project.level_path(identifier)
            if not self._clean_for_directory_action() or self.project is not project:return
            impacts=reference_impact(project,identifier)
            text=f'删除工程中的 {identifier}？\n将移入工程恢复目录，并移除关联地图节点。\n'+'\n'.join(item['text'] for item in impacts)
            if QMessageBox.question(self,'删除关卡',text,QMessageBox.Yes|QMessageBox.Cancel,QMessageBox.Cancel)!=QMessageBox.Yes:return
            if self.project is not project:return
            active=self.current_document.id if self.current_document else None
            tabs=[target for target in self.tab_menus.level_ids() if target!=identifier]
            self.capture_view();self.designer.capture_view();views=self.model.views
            pins=self.tab_menus.pinned_levels-{identifier}
            delete_level(project,identifier,confirmed=True)
            self.load_project(project,active_level=None,views=views)
            self.tab_menus.load_state({'pinned_levels':list(pins)})
            for target in tabs:self.open_level(target)
            if active is not None:self.open_level('main' if active==identifier else active)
            self.tab_menus.persist()
            self.statusBar().showMessage(f'已删除关卡 {identifier}；可在工程树右键菜单中恢复。',10000)
        except (ValueError,OSError) as error:self.show_error(str(error))
    def restore_level(self):
        if not self.project or not self._clean_for_directory_action():return
        folder=self.project.root/'.editor/recovery';records=[]
        if folder.is_dir():
            for record in folder.glob('*/record.json'):
                if (record.parent/'level').is_dir():records.append((record.parent.name,json.loads(record.read_text(encoding='utf-8'))['id']))
        if not records:self.show_error('没有可恢复的已删除关卡。');return
        labels=[f'{identifier} · {token}' for token,identifier in records];choice,ok=QInputDialog.getItem(self,'恢复关卡','恢复记录',labels,0,False)
        if ok:
            token,identifier=records[labels.index(choice)]
            try:self.project.restore_level(token);self._reload_after_crud(identifier)
            except (ValueError,OSError) as error:self.show_error(str(error))
    def unlock_rule(self):
        if not self.current_document or self.current_document.id!='main':self.show_error('请在 main 关卡选择地图中使用前置解锁。');return
        selection=self.circuit_view.selected_ids()
        target=''
        if len(selection)==1:
            c=self.current_document.circuit.component(selection[0])
            if c.kind in {41,59}:target=c.user_label
        identifiers=[level.id for level in self.project.levels() if level.id!='main']
        if not target:
            target,ok=QInputDialog.getItem(self,'前置解锁','目标关卡',identifiers,0,False)
            if not ok:return
        names=['始终开放','单个前置','全部前置','任一前置'];choice,ok=QInputDialog.getItem(self,'前置解锁','规则',names,0,False)
        if not ok:return
        rule=['always','single','all','any'][names.index(choice)];parents=[]
        if rule!='always':
            text,ok=QInputDialog.getText(self,'前置关卡','输入前置关卡 ID，多个用英文逗号分隔')
            if not ok:return
            parents=[value.strip() for value in text.split(',') if value.strip()]
            if any(parent not in identifiers for parent in parents):self.show_error('前置列表包含工程中不存在的关卡。');return
        self.circuit_view.perform(lambda:apply_unlock_rule(self.current_document.circuit,target,rule,parents,
                                                        body_bounds=self.circuit_view.component_body_bounds))
    def export(self):
        if not self.project:return
        path=QFileDialog.getExistingDirectory(self,'选择导出位置（创建或使用 campaign 文件夹）')
        if not path:return
        if not self.save_all():return
        self.start_blueprint_export(campaign_export_directory(path))
    def choose_existing_campaign_action(self,destination):
        text=(f'目标 campaign 文件夹不是空的：\n{destination}\n\n是否清空此文件夹后导出？\n'
              '选择“是”：清空该 campaign 文件夹，再写入本次关卡。\n'
              '选择“否”：保留已有内容，更新同名文件并继续导出。\n'
              '选择“取消”：停止导出。')
        answer=QMessageBox.question(self,'导出到已有 campaign',text,QMessageBox.Yes|QMessageBox.No|QMessageBox.Cancel,QMessageBox.No)
        return 'replace' if answer==QMessageBox.Yes else 'merge' if answer==QMessageBox.No else None
    def start_blueprint_export(self,path,allow_unchecked=False):
        from ..blueprint.export import capture_export_snapshot
        if not self.flush_pending_properties() or not self.check_component_budgets(exporting=True):return
        try:
            snapshot=capture_export_snapshot(self.model);game=project_compiler(self.project)
            self.export_serial+=1;token=(self.export_serial,str(self.project.manifest),str(path));job=BlueprintExportJob(token,snapshot,game,allow_unchecked)
            self.export_jobs[token[0]]=job;job.signals.finished.connect(self.export_prepared);self.statusBar().showMessage('正在后台生成并检查蓝图导出…');QThreadPool.globalInstance().start(job)
        except (ValueError,OSError) as error:self.show_error(str(error),'导出')
    def export_prepared(self,token,plan,error):
        self.export_jobs.pop(token[0],None)
        if self._closing or not self.project or str(self.project.manifest)!=token[1] or token[0]!=self.export_serial:return
        if error:
            if getattr(error,'code',None)=='MISSING_COMPILER':
                answer=QMessageBox.question(self,'未找到原版编译器','要导出未通过原版编译检查的脚本吗？这不代表脚本可在游戏中运行。',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
                if answer==QMessageBox.Yes:self.start_blueprint_export(token[2],allow_unchecked=True)
            else:self.show_error(str(error),'蓝图导出')
            return
        try:
            workspace=self.model;plan.assert_current(workspace)
            def before_publish():
                if self.model is not workspace or not self.project or str(self.project.manifest)!=token[1] or token[0]!=self.export_serial:
                    raise ProjectError('导出准备后工程或导出任务已切换，请重新导出。')
                if not self.flush_pending_properties():raise ProjectError('存在未完成或无效的输入，请修正后重新导出。')
                plan.assert_current(workspace)
            def choose_existing(destination):
                before_publish();return self.choose_existing_campaign_action(destination)
            destination=export_campaign(self.project,token[2],overrides=plan.overrides,before_publish=before_publish,on_existing=choose_existing)
            if destination is None:self.statusBar().showMessage('已取消导出。',5000);return
            self.statusBar().showMessage(f'已导出原版 campaign：{destination}'+('（蓝图未做原版编译检查）' if not plan.checked else ''),15000)
        except (ValueError,OSError) as exception:self.show_error(str(exception),'导出')
    def closeEvent(self,event):
        if self.discard_on_close or self.confirm_project_change():
            self._closing=True
            self.problem_update_timer.stop()
            try:
                if self.model:self.capture_view();self.designer.capture_view();self.model.save_views()
            except (ValueError,OSError):pass
            self._persist_session()
            event.accept()
        else:event.ignore()
