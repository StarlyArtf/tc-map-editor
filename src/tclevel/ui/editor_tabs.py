"""Context actions for level document tabs."""
import os
from pathlib import Path
from PySide6.QtCore import Qt, QObject, QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import QApplication, QMenu


class TabMenus(QObject):
    def __init__(self,window):
        super().__init__(window);self.window=window;self.pinned_levels=set();self.closed_levels=[];self.loading=False
        window.document_tabs.setContextMenuPolicy(Qt.CustomContextMenu);window.document_tabs.customContextMenuRequested.connect(self.show_document_menu)
        window.document_tabs.setMovable(True);window.document_tabs.tabMoved.connect(lambda *_:self.persist())
        window.application_menus[2].addSeparator()
        for text,key,slot in [('关闭当前关卡标签','Ctrl+F4',self.close_current),('重新打开关闭的关卡','Ctrl+Shift+T',self.reopen_closed)]:
            action=QAction(text,window);action.setShortcut(key);action.triggered.connect(slot);window.addAction(action);window.application_menus[2].addAction(action)
    def level_ids(self):return [self.window.document_tabs.tabData(i) for i in range(self.window.document_tabs.count())]
    def state(self):
        return {'pinned_levels':[i for i in self.level_ids() if i in self.pinned_levels]}
    def load_state(self,state):
        if not isinstance(state,dict):state={}
        self.loading=True;self.closed_levels=[]
        try:
            pinned=state.get('pinned_levels',[])
            self.pinned_levels={i for i in pinned if isinstance(i,str)} if isinstance(pinned,list) else set()
            self.apply_pins()
        finally:self.loading=False
    def persist(self):
        if self.loading or not self.window.model:return
        self.window.model.views['tab_preferences']=self.state();self.window._persist_session()
    def apply_pins(self):
        for i,identifier in enumerate(self.level_ids()):self.window.document_tabs.set_pinned(i,identifier in self.pinned_levels)
    def pin_level(self,identifier,pinned):
        self.pinned_levels.add(identifier) if pinned else self.pinned_levels.discard(identifier)
        self.apply_pins();self.persist()
    def document_opened(self,identifier):
        self.closed_levels=[i for i in self.closed_levels if i!=identifier];self.apply_pins()
    def document_closed(self,identifier):
        self.closed_levels=[i for i in self.closed_levels if i!=identifier]+[identifier]
        self.pinned_levels.discard(identifier);self.persist()
    def close_current(self):
        index=self.window.document_tabs.currentIndex()
        if index>=0:self.window.close_document(self.window.document_tabs.tabData(index))
    def close_levels(self,identifiers):
        for identifier in list(identifiers):
            if identifier in self.pinned_levels or identifier not in self.level_ids():continue
            if not self.window.close_document(identifier):return False
        return True
    def reopen_closed(self):
        while self.closed_levels:
            identifier=self.closed_levels[-1]
            if self.window.project and (self.window.project.campaign/identifier/'meta.txt').is_file():
                self.window.open_level(identifier)
                if self.window.current_document and self.window.current_document.id==identifier:
                    self.closed_levels=[i for i in self.closed_levels if i!=identifier];self.persist()
                return
            self.closed_levels.pop()
    def action(self,menu,text,slot,enabled=True,checked=None):
        action=menu.addAction(text);action.setEnabled(enabled);project=self.window.project
        if checked is not None:action.setCheckable(True);action.setChecked(checked)
        action.triggered.connect(lambda *_:slot() if self.window.project is project else None);return action
    def document_menu(self,index):
        menu=QMenu(self.window);menu.setObjectName('editorTabMenu');ids=self.level_ids()
        if 0<=index<len(ids):
            target=ids[index];pinned=target in self.pinned_levels
            self.action(menu,'关闭\tCtrl+F4',lambda:self.window.close_document(target))
            for label,values in [('关闭其他标签页',[i for i in ids if i!=target]),('关闭所有标签页',ids),('关闭左侧标签页',ids[:index]),('关闭右侧标签页',ids[index+1:])]:
                self.action(menu,label,lambda values=values:self.close_levels(values),any(i not in self.pinned_levels for i in values))
            menu.addSeparator();self.action(menu,'取消固定标签页' if pinned else '固定标签页',lambda:self.pin_level(target,not pinned),checked=pinned)
            self.action(menu,'保存关卡',lambda:self.save_level(target));menu.addSeparator()
            self.action(menu,'复制路径',lambda:QApplication.clipboard().setText(str(self.window.project.level_path(target))))
            self.action(menu,'在资源管理器中定位',lambda:self.reveal(self.window.project.level_path(target)))
            menu.addSeparator()
        self.action(menu,'重新打开关闭的标签页\tCtrl+Shift+T',self.reopen_closed,bool(self.closed_levels));return menu
    def save_level(self,identifier):
        if self.window.current_document and self.window.current_document.id==identifier and not self.window.flush_pending_properties():return
        doc=self.window.open_documents.get(identifier)
        if not doc:return
        try:doc.save();self.window.changed();self.persist();self.window.check_component_budgets()
        except (ValueError,OSError) as error:self.window.show_error(str(error))
    def reveal(self,path):
        path=Path(path)
        if not path.exists():path=path.parent
        if os.name=='nt' and path.is_file():
            import subprocess
            subprocess.Popen(['explorer.exe','/select,',str(path)])
        else:QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
    def show_document_menu(self,point):
        bar=self.window.document_tabs;index=bar.currentIndex() if point.x()<0 else bar.tabAt(point)
        menu=self.document_menu(index);menu.exec(bar.mapToGlobal(point));menu.deleteLater()
