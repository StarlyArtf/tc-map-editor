"""Project tree ordering, independent of open document order and level files."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QMenu,QToolButton


class ProjectTreeSort:
    LABELS={'az':'关卡 ID：A–Z','za':'关卡 ID：Z–A','native':'地图顺序：从第一关逆时针遍历'}

    def __init__(self,window):
        self.window=window;self.mode='az'
        self.button=QToolButton(window.tree_panel);self.button.setText('排序')
        self.button.setAccessibleName('工程关卡排序');self.button.setObjectName('projectSort')
        self.button.setPopupMode(QToolButton.InstantPopup);self.button.setEnabled(False)
        menu=QMenu(self.button);group=QActionGroup(menu);group.setExclusive(True);self.actions={}
        for mode,label in self.LABELS.items():
            action=menu.addAction(label);action.setData(mode);action.setCheckable(True);group.addAction(action)
            if mode=='native':action.setToolTip('读取当前地图和未保存修改；沿解锁连线逆时针深度遍历，交汇关卡只列一次；未放在地图上的关卡排在末尾。')
            action.triggered.connect(lambda checked=False,value=mode:self.set_mode(value));self.actions[mode]=action
        menu.setToolTipsVisible(True);self.button.setMenu(menu);self.load_state('az')

    def load_state(self,mode):
        self.mode=mode if isinstance(mode,str) and mode in self.LABELS else 'az'
        self.actions[self.mode].setChecked(True)
        self.button.setToolTip('工程关卡排序：'+self.LABELS[self.mode])
        self.button.setEnabled(self.window.project is not None)

    def set_mode(self,mode):
        if mode not in self.LABELS or not self.window.model:return
        self.load_state(mode);self.apply()
        self.window.model.views['project_tree_sort']=mode
        try:self.window.model.save_views()
        except (ValueError,OSError) as error:
            self.window.statusBar().showMessage('排序已生效，但偏好保存失败：'+str(error),8000)

    def apply(self):
        tree=self.window.tree;root=tree.topLevelItem(0)
        if root is None:return
        current=tree.currentItem();blocked=tree.blockSignals(True)
        try:
            children=[root.child(i) for i in range(root.childCount())]
            main=[item for item in children if item.data(0,Qt.UserRole)=='main']
            levels=[item for item in children if item.data(0,Qt.UserRole)!='main']
            alphabetical=lambda item:(str(item.data(0,Qt.UserRole)).casefold(),str(item.data(0,Qt.UserRole)))
            if self.mode=='native':
                try:
                    from ..map_traversal import map_level_order
                    from ..metadata import MetaDocument
                    doc=self.window.model.document('main')
                    if doc.circuit is None:raise ValueError(doc.circuit_error or '地图电路不可读取')
                    meta=MetaDocument.parse(doc.text_document('meta.txt').text);meta.validate_fields()
                    order=map_level_order(doc.circuit.data,[item.data(0,Qt.UserRole) for item in children],first=meta.get('next_level'))
                    ranks={identifier:index for index,identifier in enumerate(order)}
                    levels.sort(key=lambda item:ranks[item.data(0,Qt.UserRole)])
                except (ValueError,OSError) as error:
                    levels.sort(key=alphabetical)
                    self.window.statusBar().showMessage('无法读取地图，暂按关卡 ID 排序：'+str(error),8000)
            else:levels.sort(key=alphabetical,reverse=self.mode=='za')
            root.takeChildren();root.addChildren(main+levels)
            if current is not None:tree.setCurrentItem(current)
        finally:tree.blockSignals(blocked)
