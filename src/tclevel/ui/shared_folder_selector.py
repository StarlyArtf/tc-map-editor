"""Searchable campaign folder picker; labels never become native metadata."""
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import QComboBox,QCompleter
from .property_controls import ChoiceComboBox
from ..shared_resources import folder_key,shared_folder_choices


class SharedFolderSelector(ChoiceComboBox):
    valueChanged=Signal(str)

    def __init__(self,parent=None,*,include_local=True):
        super().__init__(parent);self.include_local=include_local;self.project=None;self.workspace=None;self.exclude=''
        self._value='';self._loading=False;self._edited=False
        self.setObjectName('kindSelector');self.setEditable(True);self.setInsertPolicy(QComboBox.NoInsert)
        self.setAccessibleName('共享数据目录');self.lineEdit().setAccessibleName('搜索或输入共享目录')
        self.lineEdit().setPlaceholderText('使用本关目录（不共享）' if include_local else '选择或搜索共享目录')
        self.lineEdit().setClearButtonEnabled(True);self.setMaxVisibleItems(12)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon);self.setMinimumContentsLength(14)
        self.completer().setFilterMode(Qt.MatchContains);self.completer().setCaseSensitivity(Qt.CaseInsensitive)
        self.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.currentIndexChanged.connect(self._selected);self.activated.connect(self._selected)
        self.completer().activated[str].connect(self._completed)
        self.lineEdit().textEdited.connect(self._typed);self.lineEdit().editingFinished.connect(self._finished)
        self.setToolTip('可直接选择或搜索工程内的目录；也可输入尚未创建的目录名称。')

    def value(self):return self._value

    def set_context(self,project,value='',*,workspace=None,exclude=''):
        self.project=project;self.workspace=workspace;self.exclude=exclude;self._value=value
        self.refresh_choices()

    def refresh_choices(self):
        if self.project is None:return
        try:names=shared_folder_choices(self.project,self.workspace)
        except (ValueError,OSError):names=[]
        self._loading=True;blocked=self.blockSignals(True)
        try:
            value=self._value;self.clear()
            if self.include_local:self.addItem('使用本关目录（不共享）','')
            for name in names:
                if self.exclude and folder_key(name)==folder_key(self.exclude):continue
                self.addItem(name,name)
            self.set_value(value)
        finally:self.blockSignals(blocked);self._loading=False

    def set_value(self,value):
        blocked=self.blockSignals(True)
        try:
            self._value=value;self._edited=False
            index=next((i for i in range(self.count()) if folder_key(self.itemData(i) or '')==folder_key(value)), -1)
            if value and index<0:self.addItem(value,value);index=self.count()-1
            self.setCurrentIndex(index);self.setEditText(value)
        finally:self.blockSignals(blocked)

    def _emit_value(self,value):
        if self._loading or value==self._value:return
        self._value=value;self.valueChanged.emit(value)

    def _selected(self,index):
        if self._loading or index<0:return
        value=self.itemData(index)
        if not isinstance(value,str):return
        self._edited=False
        # QComboBox can rematch a row on focus-out even without user editing.
        # Preserve existing case and separator spelling for the same folder.
        if folder_key(value)==folder_key(self._value):
            self.setEditText(self._value);return
        if not value:self.setEditText('')
        self._emit_value(value)

    def _completed(self,text):
        index=self.findText(text)
        if index>=0:self.setCurrentIndex(index);self._selected(index)

    def _typed(self,text):self._edited=True;self._emit_value(text.strip())

    def _finished(self):
        if self._edited:
            self._edited=False;value=self.currentText().strip();self.setEditText(value);self._emit_value(value)

    def showPopup(self):self.refresh_choices();super().showPopup()
