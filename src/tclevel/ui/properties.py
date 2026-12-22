"""Lossless native meta.txt forms; parser failure never overwrites raw buffers."""
from pathlib import Path
from types import SimpleNamespace
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QBoxLayout,QFormLayout,QLabel,QLineEdit,QComboBox,QCheckBox,
    QGroupBox,QScrollArea,QTabWidget,QTableWidget,QTableWidgetItem,QPushButton,QPlainTextEdit,QListWidget,QListWidgetItem,QHeaderView)
from .script import CodeEditor
from .property_controls import SizeSelector,BackgroundSelector,ChoiceComboBox,IntegerLineEdit
from .unlock_components import UnlockComponentList
from .dialogue_formatting import DialogueFormatTools,DialogueTextEdit
from .solution_transfer import SolutionTransfer
from .shared_folder_selector import SharedFolderSelector
from ..metadata import MetaDocument,NativeMap,Symbol,Localized,display_value,format_value
from ..compatibility import default_component_budget


KINDS=[('组合逻辑','combinational'),('时序逻辑','sequential'),('计算机架构','architecture'),('其他 / 特殊','misc'),('元件工坊','foundry'),('指令集测试','isa_test'),('架构预览（内部）','preview_architecture'),('工坊预览（内部）','preview_foundry')]
NUMBERS=[('tests','测试数量'),('cycle_past_fail','失败后继续周期'),('max_gate','最大门数'),('max_delay','最大延迟')]
MAX_NUMERIC=2147483647
BUDGET_NOTE='输入“不限”或非负整数（-1 也表示不限）。修改自动同步至 meta.txt；原版未知元件键会保留。'


class BudgetQuantityEdit(IntegerLineEdit):
    def __init__(self,parent=None):
        super().__init__(-1,MAX_NUMERIC,'允许数量',parent)
        self.setPlaceholderText('不限或非负整数');self.setAccessibleName('允许数量')
        self.setToolTip('输入“不限”或 0–2147483647 的整数；-1 也表示不限。')
    def setValue(self,value):self.setText('不限' if int(value)==-1 else str(int(value)))
    def value(self):
        if self.text().strip()=='不限':return -1
        try:return super().value()
        except ValueError:raise ValueError('允许数量请输入“不限”或 0–2147483647 的整数；-1 也表示不限。') from None


class ResourceContext:
    def __init__(self,workspace):self.workspace=workspace;self.views=workspace.views;self.source=workspace.project.source
    @property
    def levels(self):
        result=[]
        for info in self.workspace.project.levels():
            doc=self.workspace.documents.get(info.id)
            metadata=doc.metadata if doc and doc.metadata else MetaDocument.parse((info.path/'meta.txt').read_bytes().decode('utf-8-sig'))
            result.append(SimpleNamespace(background=metadata.get('background',0)))
        return result


class LevelProperties(QWidget):
    changed=Signal();pending_changed=Signal();diagnostic=Signal(str,int)
    shared_resources_requested=Signal(str)
    def __init__(self,parent=None):
        super().__init__(parent);self.document=None;self.workspace=None;self.updating=False;self.number_texts={}
        layout=QVBoxLayout(self);layout.setContentsMargins(14,10,14,10)
        self.error_label=QLabel('');self.error_label.setWordWrap(True);self.error_label.setStyleSheet('color:#e3bb7a');layout.addWidget(self.error_label)
        self.tabs=QTabWidget();layout.addWidget(self.tabs,1)
        scroll=QScrollArea();scroll.setWidgetResizable(True);self.form_body=QWidget();box=QVBoxLayout(self.form_body);box.setContentsMargins(14,12,14,16)
        self.basic_columns=QBoxLayout(QBoxLayout.LeftToRight);left=QGroupBox('关卡基本信息');form=QFormLayout(left);form.setSpacing(12)
        self.id_field=QLineEdit();self.id_field.setReadOnly(True);form.addRow('目录 ID',self.id_field)
        self.title_field=QLineEdit();self.title_field.textEdited.connect(lambda text:self.set_field('title',text));self.title_field.editingFinished.connect(lambda:self.set_field('title',self.title_field.text()));form.addRow('显示标题',self.title_field)
        self.title_id_field=QLineEdit();self.title_id_field.setReadOnly(True);form.addRow('本地化 ID',self.title_id_field)
        self.kind_field=ChoiceComboBox();self.kind_field.setObjectName('kindSelector')
        for title,kind in KINDS:self.kind_field.addItem(f'{title} ({kind})',kind)
        self.kind_field.currentIndexChanged.connect(lambda:self.set_field('kind',Symbol(self.kind_field.currentData())));form.addRow('关卡类型',self.kind_field)
        self.next_level=ChoiceComboBox();self.next_level.setObjectName('kindSelector');self.next_level.currentIndexChanged.connect(lambda:self.set_field('next_level',self.next_level.currentData()));form.addRow('后续关卡',self.next_level)
        self.numbers={}
        for key,title in NUMBERS:
            field=QLineEdit();field.setPlaceholderText('默认 / 未设置')
            field.editingFinished.connect(lambda k=key,f=field:self.apply_number(k,f))
            field.textChanged.connect(self.number_edited)
            form.addRow(title,field);self.numbers[key]=field
        self.basic_columns.addWidget(left,3,Qt.AlignTop)
        right=QGroupBox('画布与背景');form=QFormLayout(right);form.setSpacing(13)
        self.size_selector=SizeSelector();self.size_selector.valueChanged.connect(lambda value:self.set_field('size',value));form.addRow('编辑区域大小',self.size_selector)
        self.background_selector=BackgroundSelector();self.background_selector.valueChanged.connect(lambda value:self.set_field('background',value));form.addRow('背景',self.background_selector)
        shared=QWidget();shared_row=QHBoxLayout(shared);shared_row.setContentsMargins(0,0,0,0)
        self.shared_folder_field=SharedFolderSelector()
        self.shared_folder_field.valueChanged.connect(self.shared_folder_changed)
        shared_row.addWidget(self.shared_folder_field,1)
        self.open_shared_button=QPushButton('编辑…');self.open_shared_button.setAccessibleName('编辑所选共享目录')
        self.open_shared_button.setEnabled(False);self.open_shared_button.clicked.connect(lambda:self.shared_resources_requested.emit(self.shared_folder_field.value()));shared_row.addWidget(self.open_shared_button)
        form.addRow('共享数据目录',shared)
        self.basic_columns.addWidget(right,2,Qt.AlignTop);box.addLayout(self.basic_columns)
        group=QGroupBox('原版配置开关');flags=QHBoxLayout(group);self.flags={}
        for key,title in [('no_score','不记录评分'),('no_panel','隐藏底部面板'),('no_controls','隐藏控制栏'),('no_state_ui','隐藏状态 UI'),('optional','可选关卡'),('immutable_isa','固定指令集')]:
            field=QCheckBox(title);field.toggled.connect(lambda value,k=key:self.set_field(k,value));self.flags[key]=field;flags.addWidget(field)
        box.addWidget(group)
        self.solution_transfer=SolutionTransfer();self.solution_transfer.field_changed.connect(self.set_field);box.addWidget(self.solution_transfer)
        box.addStretch();scroll.setWidget(self.form_body);self.tabs.addTab(scroll,'基本属性')
        self._budget_page();self._dialogue_page()
        self.source_editor=CodeEditor();self.source_editor.textChanged.connect(self.raw_changed);self.tabs.addTab(self.source_editor,'meta.txt 源码')
    def set_compact_layout(self,enabled):
        self.basic_columns.setDirection(QBoxLayout.TopToBottom if enabled else QBoxLayout.LeftToRight)
        self.basic_columns.setStretch(0,0 if enabled else 3);self.basic_columns.setStretch(1,0 if enabled else 2)
    def _budget_page(self):
        page=QWidget();layout=QVBoxLayout(page);row=QHBoxLayout();self.budget_mode=ChoiceComboBox();self.budget_mode.setObjectName('kindSelector')
        self.budget_mode.addItem('本关清单（覆盖继承）','components_available');self.budget_mode.addItem('继承后调整数量','modify_component_budget');self.budget_mode.currentIndexChanged.connect(self.load_budget);row.addWidget(self.budget_mode,1)
        self.budget_add=QPushButton('添加元件');self.budget_add.clicked.connect(lambda:self.add_budget_row());row.addWidget(self.budget_add)
        self.budget_remove=QPushButton('删除选中行');self.budget_remove.clicked.connect(self.remove_budget_row);row.addWidget(self.budget_remove)
        layout.addLayout(row)
        self.budget_override=QCheckBox('覆盖前置解锁：以本关清单作为基础预算')
        self.budget_override.setAccessibleName('覆盖前置解锁元件')
        self.budget_override.toggled.connect(self.toggle_budget_override);layout.addWidget(self.budget_override)
        self.budget_note=QLabel(BUDGET_NOTE);self.budget_note.setWordWrap(True);layout.addWidget(self.budget_note)
        self.budget_table=QTableWidget(0,2);self.budget_table.setHorizontalHeaderLabels(['原版元件','允许数量']);self.budget_table.horizontalHeader().setStretchLastSection(True);self.budget_table.setColumnWidth(0,430);layout.addWidget(self.budget_table,2)
        self.budget_table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        unlock_header=QHBoxLayout();label=QLabel('完成关卡后解锁的元件 (unlocks_components)');label.setObjectName('section');unlock_header.addWidget(label);unlock_header.addStretch()
        layout.addLayout(unlock_header)
        help=QLabel('Ctrl 多选 · Shift 连选；点击勾选框或按空格批量切换当前分类的选中项。');help.setWordWrap(True);help.setObjectName('muted');layout.addWidget(help)
        self.unlock_search=QLineEdit();self.unlock_search.setPlaceholderText('搜索元件名称或 ID…');self.unlock_search.setAccessibleName('搜索解锁元件');self.unlock_search.setClearButtonEnabled(True);layout.addWidget(self.unlock_search)
        self.unlock_tabs=QTabWidget();self.unlock_lists={};self.unlock_buttons={};self.unlock_empty_labels={}
        self.unlock_categories={'normal':'普通元件','developer':'开发者元件','internal':'内部占位'}
        for category,title in self.unlock_categories.items():
            group=QWidget();box=QVBoxLayout(group);box.setContentsMargins(0,4,0,0);buttons=QHBoxLayout()
            empty=QLabel('没有匹配的元件');empty.setObjectName('muted');buttons.addWidget(empty);self.unlock_empty_labels[category]=empty;buttons.addStretch()
            select=QPushButton('全选');select.setAccessibleName(f'全选{title}');select.setToolTip(f'勾选{title}中当前显示的元件。');select.clicked.connect(lambda checked=False,key=category:self.set_unlocks_checked(Qt.Checked,key));buttons.addWidget(select)
            invert=QPushButton('反选');invert.setAccessibleName(f'反选{title}');invert.setToolTip(f'翻转{title}中当前显示元件的勾选状态。');invert.clicked.connect(lambda checked=False,key=category:self.invert_unlocks(key));buttons.addWidget(invert)
            box.addLayout(buttons);listing=UnlockComponentList();listing.setAccessibleName(f'{title}解锁元件');listing.itemChanged.connect(self.apply_unlocks);listing.checks_changed.connect(self.apply_unlocks);box.addWidget(listing)
            self.unlock_lists[category]=listing;self.unlock_buttons[category]={'all':select,'invert':invert};self.unlock_tabs.addTab(group,title)
        self.unlock_list=self.unlock_lists['normal'];self.select_all_unlocks_button=self.unlock_buttons['normal']['all'];self.invert_unlocks_button=self.unlock_buttons['normal']['invert']
        layout.addWidget(self.unlock_tabs,2)
        self.unlock_search.textChanged.connect(self.filter_unlocks)
        self.tabs.addTab(page,'元件预算')
    def _dialogue_page(self):
        page=QWidget();layout=QVBoxLayout(page);row=QHBoxLayout();self.dialogue_mode=ChoiceComboBox();self.dialogue_mode.setObjectName('kindSelector')
        self.dialogue_mode.addItem('进入关卡的对话 (dialogue)','dialogue');self.dialogue_mode.addItem('完成后的对话 (post_mortem)','post_mortem');self.dialogue_mode.currentIndexChanged.connect(self.load_dialogue);row.addWidget(self.dialogue_mode,1)
        add=QPushButton('添加对话');add.clicked.connect(lambda:self.add_dialogue_row());row.addWidget(add)
        remove=QPushButton('删除选中行');remove.clicked.connect(self.remove_dialogue_row);row.addWidget(remove)
        self.dialogue_preview_button=QPushButton('预览效果…');self.dialogue_preview_button.setAccessibleName('预览关卡对话效果');self.dialogue_preview_button.clicked.connect(self.show_dialogue_preview);self.dialogue_preview_button.setEnabled(False);row.addWidget(self.dialogue_preview_button)
        layout.addLayout(row)
        note=QLabel('已有对话的本地化编号会保留；支持多行文本与原版格式标记。');note.setWordWrap(True);layout.addWidget(note)
        self.dialogue_tools=DialogueFormatTools(self);layout.addWidget(self.dialogue_tools)
        self.dialogue_table=QTableWidget(0,3);self.dialogue_table.setHorizontalHeaderLabels(['角色 / 文本对齐','对话文本','本地化 ID']);self.dialogue_table.setColumnWidth(0,220);self.dialogue_table.setColumnWidth(2,190);self.dialogue_table.horizontalHeader().setStretchLastSection(False);self.dialogue_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch);layout.addWidget(self.dialogue_table);self.tabs.addTab(page,'关卡对话')
    def load_document(self,document,workspace=None):
        changed_document=document is not self.document
        self.document=document;self.number_texts={}
        if workspace:self.workspace=workspace
        self.setEnabled(document is not None)
        if document is None:
            self.solution_transfer.load(None)
            self.dialogue_tools.bind_editor(None)
            self.updating=True;self.id_field.clear();self.title_field.clear();self.source_editor.clear()
            for field in self.numbers.values():field.clear()
            self.budget_table.setRowCount(0);self.dialogue_table.setRowCount(0)
            for listing in self.unlock_lists.values():listing.clear()
            self.filter_unlocks()
            self.error_label.clear();self.updating=False
            return
        self.refresh_form()
        if changed_document and not self.document.metadata_error:
            metadata=self.document.metadata
            field='modify_component_budget' if metadata.get('components_available') is None else 'components_available'
            self.budget_mode.setCurrentIndex(self.budget_mode.findData(field))
        self.sync_source()
    def sync_source(self):
        if not self.document:return
        self.updating=True;cursor=self.source_editor.textCursor();position=cursor.position()
        self.source_editor.setPlainText(self.document.text_document('meta.txt').text)
        cursor=self.source_editor.textCursor();cursor.setPosition(min(position,len(self.source_editor.toPlainText())));self.source_editor.setTextCursor(cursor);self.updating=False
    def refresh_form(self):
        if not self.document:return
        self.updating=True;self.document.refresh_metadata();metadata=self.document.metadata
        error=self.document.metadata_error;self.form_body.setEnabled(not error);self.budget_table.setEnabled(not error);self.budget_override.setEnabled(not error);self.budget_add.setEnabled(not error);self.budget_remove.setEnabled(not error);self.dialogue_table.setEnabled(not error);self.unlock_tabs.setEnabled(not error);self.unlock_search.setEnabled(not error)
        self.solution_transfer.load(self.document)
        self.dialogue_tools.setEnabled(not error and self.dialogue_tools.target() is not None)
        self.dialogue_preview_button.setEnabled(not error and self.dialogue_table.rowCount()>0)
        self.error_label.setText(str(error) if error else '')
        if error:
            for key,field in self.numbers.items():field.clear();self.number_texts[key]=''
            self.diagnostic.emit(str(error),error.line);self.updating=False;return
        self.id_field.setText(self.document.id);self.title_field.setText(str(metadata.get('title',self.document.id)))
        raw_title=metadata.get_raw('title');self.title_id_field.setText(raw_title.key if isinstance(raw_title,Localized) else '无本地化 ID')
        kind=metadata.get('kind','misc');index=self.kind_field.findData(kind)
        if index<0:self.kind_field.addItem(f'未知类型 ({kind})',kind);index=self.kind_field.count()-1
        self.kind_field.setCurrentIndex(index);self.next_level.clear();self.next_level.addItem('无（不自动进入）','')
        for info in self.document.project.levels():self.next_level.addItem(f'{info.title} / {info.id}',info.id)
        value=metadata.get('next_level','');index=self.next_level.findData(value)
        if index<0:self.next_level.addItem(f'未找到：{value}',value);index=self.next_level.count()-1
        self.next_level.setCurrentIndex(index)
        self.size_selector.set_context(self.document.id,metadata.get('size',64))
        self.shared_folder_field.set_context(self.document.project,metadata.get('shared_data_folder',''),workspace=self.workspace,exclude=self.document.id)
        self.open_shared_button.setEnabled(bool(self.shared_folder_field.value()))
        if self.workspace:self.background_selector.set_context(ResourceContext(self.workspace),metadata.get('background',0))
        for key,field in self.numbers.items():
            value=metadata.get(key)
            field.setText('' if value is None else str(value))
            self.number_texts[key]=field.text()
        for key,field in self.flags.items():field.setChecked(bool(metadata.get(key,False)))
        self.load_budget();self.load_dialogue();self.load_unlocks();self.updating=False
    def shared_folder_changed(self,value):
        self.open_shared_button.setEnabled(bool(value));self.set_field('shared_data_folder',value)

    def set_field(self,key,value):
        if self.updating or not self.document:return False
        if self.document.metadata_error:self.error_label.setText(str(self.document.metadata_error));return False
        try:
            if key=='title' and isinstance(value,str) and not isinstance(self.document.metadata.get_raw('title'),Localized):
                value=self.document.project.localization.localize(f'{self.document.id}/meta.txt:title',value)
            if (key in self.numbers and value==-1 or key in {'copy_solution_to_foundry','shared_data_folder'} and value==''
                    or key=='components_available' and value is None):
                self.document.metadata.remove(key);self.document.text_document('meta.txt').set_text(self.document.metadata.render())
            else:self.document.set_metadata(key,value)
            if key=='title' and isinstance(value,Localized):self.title_id_field.setText(value.key)
            if key in {'kind','no_controls'}:self.load_budget()
            self.sync_source();self.changed.emit();return True
        except ValueError as error:self.error_label.setText(str(error));return False
    @property
    def has_pending_numbers(self):
        if not self.document:return False
        if any(field.text()!=self.number_texts.get(key,'') for key,field in self.numbers.items()):return True
        try:self.budget_values()
        except ValueError:return True
        return False

    def number_edited(self,*_):
        if not self.updating:self.pending_changed.emit()

    def number_value(self,key,field):
        text=field.text().strip()
        if not text:return -1
        try:
            clean=text.replace('_','')
            value=int(clean,16 if clean.lower().startswith('0x') else 10)
            if not 0<=value<=MAX_NUMERIC:raise ValueError
        except ValueError:
            raise ValueError(f'{dict(NUMBERS)[key]}请输入非负整数（0–{MAX_NUMERIC}）；留空表示默认 / 未设置。') from None
        return value

    def apply_number(self,key,field):
        if self.updating or not self.document:return False
        try:value=self.number_value(key,field)
        except ValueError as error:self.error_label.setText(str(error));return False
        if self.document.metadata_error:self.error_label.setText(str(self.document.metadata_error));return False
        self.error_label.clear()
        unchanged=(key not in self.document.metadata.entries) if value==-1 else self.document.metadata.get(key)==value
        changed=False if unchanged else self.set_field(key,value)
        if unchanged or changed:
            self.number_texts[key]=field.text();self.pending_changed.emit()
        return changed

    def flush_pending_numbers(self):
        if not self.document:return True
        try:self.budget_values()
        except ValueError as error:
            self.tabs.setCurrentIndex(1);self.error_label.setText(str(error));return False
        pending=[(key,field) for key,field in self.numbers.items() if field.text()!=self.number_texts.get(key,'')]
        if not pending:return True
        # Validate the whole form before applying any field or writing a file.
        for key,field in pending:
            try:
                self.number_value(key,field)
                if self.document.metadata_error:raise ValueError(str(self.document.metadata_error))
            except ValueError as error:
                self.tabs.setCurrentIndex(0);field.setFocus();self.error_label.setText(str(error));return False
        for key,field in pending:
            self.apply_number(key,field)
            if field.text()!=self.number_texts.get(key,''):return False
        return True
    def raw_changed(self):
        if self.updating or not self.document:return
        self.document.text_document('meta.txt').set_text(self.source_editor.toPlainText());self.refresh_form();self.changed.emit()
    def load_budget(self,*args):
        if self.document and getattr(self,'budget_document',None) is self.document:
            try:self.budget_values()
            except ValueError as error:
                blocked=self.budget_mode.blockSignals(True)
                self.budget_mode.setCurrentIndex(self.budget_mode.findData(self.loaded_budget_mode));self.budget_mode.blockSignals(blocked)
                self.error_label.setText(str(error));self.pending_changed.emit();return False
        previous=self.updating;self.updating=True
        self.budget_table.setRowCount(0)
        if not self.document or self.document.metadata_error:self.updating=previous;return
        values=self.document.metadata.get(self.budget_mode.currentData(),{})
        if self.budget_mode.currentData()=='modify_component_budget':
            defaults=default_component_budget(self.document.project,self.document.id,self.document.metadata)
            if defaults is not None:
                values=defaults
        if isinstance(values,dict):
            for kind,quantity in values.items():self.add_budget_row(str(kind),quantity)
        self.budget_document=self.document;self.loaded_budget_mode=self.budget_mode.currentData()
        self.sync_budget_state()
        self.updating=previous
    def sync_budget_state(self):
        if not self.document or self.document.metadata_error:return
        metadata=self.document.metadata;override=metadata.get('components_available') is not None
        blocked=self.budget_override.blockSignals(True)
        self.budget_override.setChecked(override);self.budget_override.blockSignals(blocked)
        field=self.budget_mode.currentData();editable=field!='components_available' or override
        self.budget_table.setEnabled(editable);self.budget_add.setEnabled(editable);self.budget_remove.setEnabled(editable)
        if field=='components_available':
            note=('本关清单覆盖前置解锁；空清单清除继承元件，仍会应用“继承后调整数量”。' if override
                  else '当前继承前置已解锁元件；开启覆盖后才使用本关清单。')
        elif override:note='前置解锁已被本关清单覆盖；下表在本关清单的基础上调整数量。'
        else:note='继承前置已解锁元件；下表只调整指定元件的数量，留空不限制继承。'
        if field=='modify_component_budget' and default_component_budget(self.document.project,self.document.id,metadata) is not None:
            note+=' 默认基础预算：ON / OFF 数量不限。源文件尚未配置，导出时自动补齐；修改数量后会写入当前关卡。'
        self.budget_note.setText(note+'\n'+BUDGET_NOTE)
    def toggle_budget_override(self,enabled):
        if self.updating or not self.document:return
        try:self.budget_values()
        except ValueError as error:
            self.sync_budget_state();self.error_label.setText(str(error));self.pending_changed.emit();return
        if not self.set_field('components_available',NativeMap() if enabled else None):
            self.sync_budget_state();return
        self.error_label.clear()
        field='components_available' if enabled else 'modify_component_budget'
        if self.budget_mode.currentData()==field:self.load_budget()
        else:self.budget_mode.setCurrentIndex(self.budget_mode.findData(field))
    def add_budget_row(self,kind=None,quantity=-1):
        from ..catalog import ComponentCatalog
        row=self.budget_table.rowCount();self.budget_table.insertRow(row);combo=ChoiceComboBox();combo.setObjectName('kindSelector')
        for item in ComponentCatalog().all():combo.addItem(f'{item.name} / {item.symbol}',item.symbol)
        if kind:
            index=combo.findData(kind)
            if index<0:combo.addItem(kind,kind);index=combo.count()-1
            combo.setCurrentIndex(index)
        number=BudgetQuantityEdit();number.setValue(quantity);self.budget_table.setCellWidget(row,0,combo);self.budget_table.setCellWidget(row,1,number)
        combo.currentIndexChanged.connect(self.apply_budget);number.textChanged.connect(self.apply_budget)
        if not self.updating:self.apply_budget()
    def set_budget(self,field,values):
        if not values and self.document and self.document.metadata.get(field) is None:return False
        changed=self.set_field(field,NativeMap({Symbol(str(k)):v for k,v in values.items()}))
        if changed:self.sync_budget_state()
        return changed
    def budget_values(self):
        values=NativeMap()
        for row in range(self.budget_table.rowCount()):
            kind=Symbol(self.budget_table.cellWidget(row,0).currentData())
            if kind in values:raise ValueError('元件预算包含重复元件。')
            values[kind]=self.budget_table.cellWidget(row,1).value()
        return values
    def apply_budget(self,*args):
        if self.updating:return False
        try:values=self.budget_values()
        except ValueError as error:
            self.error_label.setText(str(error));self.pending_changed.emit();return False
        changed=self.set_budget(self.budget_mode.currentData(),values)
        if changed:self.error_label.clear()
        self.pending_changed.emit();return changed
    def remove_budget_row(self):
        if self.budget_table.currentRow()<0:return
        self.budget_table.removeRow(self.budget_table.currentRow());self.apply_budget()
    def load_unlocks(self):
        from ..catalog import ComponentCatalog
        for listing in self.unlock_lists.values():listing.blockSignals(True);listing.clear()
        values=self.document.metadata.get('unlocks_components',[]);definitions=ComponentCatalog().all();symbols={item.symbol for item in definitions}
        self._unlock_order={item.symbol:index for index,item in enumerate(definitions)}
        for item in definitions:
            category='internal' if not item.creatable else 'developer' if item.developer else 'normal'
            row=QListWidgetItem(f'{item.name} / {item.symbol}');row.setData(Qt.UserRole,item.symbol);row.setFlags(row.flags()|Qt.ItemIsUserCheckable);row.setCheckState(Qt.Checked if item.symbol in values else Qt.Unchecked);self.unlock_lists[category].addItem(row)
        for value in values:
            if value not in symbols:
                row=QListWidgetItem(f'未知元件 / {value}');row.setToolTip('当前元件目录中没有此键，保留工程中的原始值。');row.setData(Qt.UserRole,str(value));row.setFlags(row.flags()|Qt.ItemIsUserCheckable);row.setCheckState(Qt.Checked);self.unlock_lists['internal'].addItem(row)
        for listing in self.unlock_lists.values():listing.blockSignals(False)
        self.filter_unlocks()
    def filter_unlocks(self,*args):
        text=self.unlock_search.text();query=text.strip()
        for index,(category,listing) in enumerate(self.unlock_lists.items()):
            matches=listing.filter_items(text);total=listing.count()
            count=f'{matches}/{total}' if query else str(total)
            self.unlock_tabs.setTabText(index,f'{self.unlock_categories[category]} ({count})')
            self.unlock_empty_labels[category].setVisible(matches==0)
            for button in self.unlock_buttons[category].values():button.setEnabled(matches>0)
    def apply_unlocks(self,*args):
        if self.updating:return
        values=[Symbol(listing.item(i).data(Qt.UserRole)) for listing in self.unlock_lists.values() for i in range(listing.count()) if listing.item(i).checkState()==Qt.Checked]
        values.sort(key=lambda value:self._unlock_order.get(value,len(self._unlock_order)))
        self.set_field('unlocks_components',values)
    def set_unlocks_checked(self,state,category=None):
        if self.updating or not self.document:return
        category=category or list(self.unlock_lists)[self.unlock_tabs.currentIndex()];listing=self.unlock_lists[category]
        rows=listing.visible_items()
        if not rows:return
        blocked=listing.blockSignals(True)
        try:
            for row in rows:row.setCheckState(state)
        finally:listing.blockSignals(blocked)
        self.apply_unlocks()
    def invert_unlocks(self,category=None):
        if self.updating or not self.document:return
        category=category or list(self.unlock_lists)[self.unlock_tabs.currentIndex()];listing=self.unlock_lists[category]
        rows=listing.visible_items()
        if not rows:return
        blocked=listing.blockSignals(True)
        try:
            for row in rows:row.setCheckState(Qt.Unchecked if row.checkState()==Qt.Checked else Qt.Checked)
        finally:listing.blockSignals(blocked)
        self.apply_unlocks()
    def load_dialogue(self,*args):
        self.dialogue_tools.bind_editor(None)
        previous=self.updating;self.updating=True
        self.dialogue_table.setRowCount(0)
        self.dialogue_preview_button.setEnabled(False)
        if not self.document or self.document.metadata_error:self.updating=previous;return
        values=self.document.metadata.get_raw(self.dialogue_mode.currentData(),[])
        for entry in values:
            if isinstance(entry,(tuple,list)) and len(entry)==2:self.add_dialogue_row(str(entry[0]),entry[1])
            else:
                self.add_dialogue_row('未识别条目',format_value(entry))
                row=self.dialogue_table.rowCount()-1;editor=self.dialogue_table.cellWidget(row,1);editor.setProperty('raw_entry',entry);editor.setReadOnly(True);self.dialogue_table.cellWidget(row,0).setEnabled(False)
        self.updating=previous
    def add_dialogue_row(self,speaker='mentor_centered',text=''):
        row=self.dialogue_table.rowCount();self.dialogue_table.insertRow(row);self.dialogue_table.setRowHeight(row,round(100*(self.window().property('editorScale') or 1)))
        from .dialogue_preview import NATIVE_SPEAKERS
        if not self.updating and self.document:
            text=self.document.project.localization.localize(f'{self.document.id}/meta.txt:{self.dialogue_mode.currentData()}',text)
        combo=ChoiceComboBox();combo.setObjectName('kindSelector');combo.addItems(NATIVE_SPEAKERS)
        if combo.findText(speaker)<0:combo.addItem(speaker)
        combo.setCurrentText(speaker);editor=DialogueTextEdit();editor.setPlainText(str(display_value(text)));editor.activated.connect(self.dialogue_tools.bind_editor)
        if isinstance(text,Localized):editor.setProperty('localization_key',text.key)
        self.dialogue_table.setCellWidget(row,0,combo);self.dialogue_table.setCellWidget(row,1,editor)
        identifier=QTableWidgetItem(text.key if isinstance(text,Localized) else '无本地化 ID');identifier.setFlags(identifier.flags()&~Qt.ItemIsEditable);self.dialogue_table.setItem(row,2,identifier)
        editor.textChanged.connect(self.apply_dialogue);combo.currentTextChanged.connect(self.apply_dialogue)
        self.dialogue_preview_button.setEnabled(bool(self.document and not self.document.metadata_error))
        if not self.updating:self.apply_dialogue()
    def apply_dialogue(self,*args):
        if self.updating:return
        values=[]
        for row in range(self.dialogue_table.rowCount()):
            speaker=Symbol(self.dialogue_table.cellWidget(row,0).currentText());editor=self.dialogue_table.cellWidget(row,1);text=editor.toPlainText();key=editor.property('localization_key')
            if not key and text and self.document:
                key=self.document.project.localization.localize(f'{self.document.id}/meta.txt:{self.dialogue_mode.currentData()}',text).key
                editor.setProperty('localization_key',key);self.dialogue_table.item(row,2).setText(key)
            raw=editor.property('raw_entry')
            values.append(raw if raw is not None else (speaker,Localized(key,text) if key else text))
        self.set_field(self.dialogue_mode.currentData(),values)
    def remove_dialogue_row(self):
        self.dialogue_tools.bind_editor(None)
        self.dialogue_table.removeRow(self.dialogue_table.currentRow());self.apply_dialogue()
        self.dialogue_preview_button.setEnabled(self.dialogue_table.rowCount()>0 and bool(self.document and not self.document.metadata_error))
    def create_dialogue_preview(self):
        if not self.document or self.document.metadata_error or not self.dialogue_table.rowCount():return None
        from .dialogue_preview import DialogueLine,DialoguePreviewDialog
        lines=[]
        for row in range(self.dialogue_table.rowCount()):
            speaker=self.dialogue_table.cellWidget(row,0).currentText();editor=self.dialogue_table.cellWidget(row,1)
            lines.append(DialogueLine(speaker,editor.toPlainText(),editor.property('localization_key'),editor.property('raw_entry') is not None))
        views=self.workspace.views if self.workspace else {}
        return DialoguePreviewDialog(self.document,lines,self.dialogue_mode.currentData(),max(0,self.dialogue_table.currentRow()),views,self)
    def show_dialogue_preview(self):
        dialog=self.create_dialogue_preview()
        if dialog:
            dialog.exec();dialog.deleteLater()
    def undo(self):
        if self.document:self.document.text_document('meta.txt').undo();self.load_document(self.document);self.changed.emit()
    def redo(self):
        if self.document:self.document.text_document('meta.txt').redo();self.load_document(self.document);self.changed.emit()
