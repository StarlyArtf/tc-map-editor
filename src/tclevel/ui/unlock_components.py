"""Multi-selection checklist whose check gesture applies to the selected group."""
from PySide6.QtCore import Qt,Signal,QItemSelection,QItemSelectionModel,QPersistentModelIndex
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QListWidget,QAbstractItemView,QStyleOptionViewItem,QStyle


class UnlockComponentList(QListWidget):
    checks_changed=Signal()

    def __init__(self,parent=None):
        super().__init__(parent);self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setMinimumHeight(80);self._checkbox_pressed=None;self._selection_anchor=-1

    def clear(self):
        self._checkbox_pressed=None;self._selection_anchor=-1;super().clear()

    def visible_items(self):return [self.item(index) for index in range(self.count()) if not self.item(index).isHidden()]

    def filter_items(self,text):
        query=text.strip().casefold();self._checkbox_pressed=None
        for index in range(self.count()):
            item=self.item(index);hidden=query not in item.text().casefold()
            if hidden:item.setSelected(False)
            item.setHidden(hidden)
        if self._selection_anchor>=0 and self.item(self._selection_anchor).isHidden():self._selection_anchor=-1
        return len(self.visible_items())

    def checkbox_rect(self,item):
        option=QStyleOptionViewItem();self.initViewItemOption(option)
        self.itemDelegate().initStyleOption(option,self.indexFromItem(item));option.rect=self.visualItemRect(item)
        return self.style().subElementRect(QStyle.SE_ItemViewItemCheckIndicator,option,self)

    def _select_checkbox_item(self,item,modifiers):
        index=self.indexFromItem(item);selection=self.selectionModel()
        if modifiers & Qt.ShiftModifier:
            anchor=self._selection_anchor if self._selection_anchor>=0 else max(0,self.currentRow())
            span=QItemSelection()
            for row in range(min(anchor,index.row()),max(anchor,index.row())+1):
                if not self.item(row).isHidden():
                    visible=self.model().index(row,0);span.select(visible,visible)
            selection.select(span,QItemSelectionModel.Select if modifiers & Qt.ControlModifier else QItemSelectionModel.ClearAndSelect)
        elif modifiers & Qt.ControlModifier:
            selection.select(index,QItemSelectionModel.Select);self._selection_anchor=index.row()
        elif not item.isSelected():
            selection.select(index,QItemSelectionModel.ClearAndSelect);self._selection_anchor=index.row()
        selection.setCurrentIndex(index,QItemSelectionModel.NoUpdate);self.setFocus(Qt.MouseFocusReason)
        if not modifiers & Qt.ShiftModifier:self._selection_anchor=index.row()

    def toggle_selected_checks(self):
        rows=[row for row in self.selectedItems() if not row.isHidden()]
        if not rows and self.currentItem() is not None and not self.currentItem().isHidden():
            self._select_checkbox_item(self.currentItem(),Qt.NoModifier);rows=self.selectedItems()
        if not rows:return
        state=Qt.Unchecked if all(row.checkState()==Qt.Checked for row in rows) else Qt.Checked
        blocked=self.blockSignals(True)
        try:
            for row in rows:row.setCheckState(state)
        finally:self.blockSignals(blocked)
        self.checks_changed.emit()

    def mousePressEvent(self,event):
        item=self.itemAt(event.position().toPoint());self._checkbox_pressed=None
        if event.button()==Qt.LeftButton and item is not None and self.checkbox_rect(item).contains(event.position().toPoint()):
            self._select_checkbox_item(item,event.modifiers());self._checkbox_pressed=QPersistentModelIndex(self.indexFromItem(item));event.accept();return
        super().mousePressEvent(event)
        if item is not None and event.button()==Qt.LeftButton and not event.modifiers() & Qt.ShiftModifier:
            self._selection_anchor=self.row(item)

    def mouseReleaseEvent(self,event):
        pressed=self._checkbox_pressed;self._checkbox_pressed=None
        if pressed is not None:
            item=self.itemAt(event.position().toPoint())
            if (event.button()==Qt.LeftButton and pressed.isValid() and item is not None
                    and self.row(item)==pressed.row() and self.checkbox_rect(item).contains(event.position().toPoint())):
                self.toggle_selected_checks()
            event.accept();return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self,event):
        item=self.itemAt(event.position().toPoint())
        if event.button()==Qt.LeftButton and item is not None and self.checkbox_rect(item).contains(event.position().toPoint()):
            self.mousePressEvent(event);return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self,event):
        if event.matches(QKeySequence.SelectAll):
            selection=QItemSelection()
            for item in self.visible_items():
                index=self.indexFromItem(item);selection.select(index,index)
            self.selectionModel().select(selection,QItemSelectionModel.ClearAndSelect)
            event.accept();return
        if event.key()==Qt.Key_Space and not event.modifiers() & (Qt.ControlModifier|Qt.AltModifier):
            self.toggle_selected_checks();event.accept();return
        super().keyPressEvent(event)
        if not event.modifiers() & Qt.ShiftModifier:self._selection_anchor=self.currentRow()
