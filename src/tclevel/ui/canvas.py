import math
from PySide6.QtCore import Qt, QPoint, QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QUndoCommand
from PySide6.QtWidgets import QGraphicsItem, QGraphicsObject, QGraphicsPathItem, QGraphicsScene, QGraphicsView
from .theme import ACCENT, GOLD, INK, MUTED


class MoveNode(QUndoCommand):
    def __init__(self, item, old, new, view):
        super().__init__('移动 ' + item.data['title'])
        self.identifier, self.data = item.data['id'], item.data
        if view.snap:
            new = tuple(round(value / 10) * 10 for value in new)
        self.old, self.new, self.view = old, new, view

    def apply(self, point):
        self.data['x'], self.data['y'] = point
        item = self.view.nodes.get(self.identifier)
        if item is not None:
            self.view.replaying_move = True
            try:
                item.setPos(*point)
            finally:
                self.view.replaying_move = False
        self.view.update_edges()
        self.view.selection_changed()
        self.view.changed.emit()

    def undo(self):
        self.apply(self.old)

    def redo(self):
        self.apply(self.new)


class NodeItem(QGraphicsObject):
    def __init__(self, data, view):
        super().__init__()
        self.data, self.view = data, view
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemSendsGeometryChanges)
        self.setPos(data['x'], data['y'])
        self.setAcceptHoverEvents(True)
        self.setToolTip(data.get('subtitle', data['title']))
        self.old_pos = (data['x'], data['y'])

    def boundingRect(self):
        return QRectF(-8, -8, self.data.get('w', 150) + 16, self.data.get('h', 80) + 16)

    def paint(self, p, option, widget=None):
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.data.get('w', 150), self.data.get('h', 80)
        kind = self.data.get('kind', 'gate')
        selected = self.isSelected()
        color = {'level':'#557b9c', 'input':'#558f9f', 'output':'#a88a65', 'gate':'#7b83a9'}.get(kind, '#7b83a9')
        p.setPen(QPen(QColor(ACCENT if selected else color), 2 if selected else 1.3))
        p.setBrush(QColor('#2a4054' if selected else '#243144'))
        p.drawRoundedRect(QRectF(0,0,w,h), 7, 7)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(0,0,4,h), 2, 2)
        p.setPen(QColor(INK))
        p.setFont(QFont('Microsoft YaHei UI', 11, QFont.DemiBold))
        p.drawText(QRectF(14,10,w-24,26), Qt.AlignVCenter, self.data['title'])
        p.setFont(QFont('Cascadia Mono', 8))
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(14,39,w-24,20), Qt.AlignVCenter, self.data.get('subtitle',''))
        if kind == 'level':
            p.setFont(QFont('Microsoft YaHei UI', 7))
            p.setPen(QColor('#8ec0d1'))
            p.drawText(QRectF(14,h-23,w-25,17), self.data.get('category', '自定义关卡'))
        p.setBrush(QColor('#172330'))
        p.setPen(QPen(QColor(GOLD), 1.8))
        if kind != 'input':
            p.drawEllipse(QPointF(0,h/2), 4, 4)
        if kind != 'output':
            p.drawEllipse(QPointF(w,h/2), 4, 4)

    def mousePressEvent(self, event):
        self.old_pos = (self.pos().x(), self.pos().y())
        self.view.drag_origins = {i: (i.x(),i.y()) for i in self.scene().selectedItems() if isinstance(i,NodeItem)}
        self.view.drag_origins[self] = self.old_pos
        super().mousePressEvent(event)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self.scene() and self.view.snap and not self.view.replaying_move:
            return QPointF(round(value.x()/10)*10, round(value.y()/10)*10)
        if change == QGraphicsItem.ItemPositionHasChanged:
            self.view.update_edges()
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        moved = [(item,old,(item.x(),item.y())) for item,old in self.view.drag_origins.items()
                 if old != (item.x(),item.y())]
        if moved:
            self.view.undo_stack.beginMacro('移动元件')
            for item,old,new in moved:
                self.view.undo_stack.push(MoveNode(item,old,new,self.view))
            self.view.undo_stack.endMacro()

    def mouseDoubleClickEvent(self, event):
        if self.data.get('kind') == 'level':
            self.view.level_requested.emit(self.data['id'])
        else:
            super().mouseDoubleClickEvent(event)


class CircuitView(QGraphicsView):
    node_selected = Signal(object)
    level_requested = Signal(str)
    changed = Signal()
    zoom_changed = Signal(int)
    cursor_changed = Signal(str)

    def __init__(self, undo_stack, parent=None):
        super().__init__(parent)
        self.undo_stack = undo_stack
        self.setScene(QGraphicsScene(self))
        self.setSceneRect(-2500,-1800,7000,4600)
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setResizeAnchor(QGraphicsView.NoAnchor)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setMouseTracking(True)
        self.snap = True
        self.replaying_move = False
        self.nodes, self.edge_items = {}, []
        self.level = None
        self.space = False
        self.panning = False
        self.pan_pos = QPoint()
        self.drag_origins = {}
        self.scene().selectionChanged.connect(self.selection_changed)
        self.setBackgroundBrush(QColor('#17212e'))

    def load_level(self, level):
        self.level = None
        self.nodes.clear()
        self.edge_items.clear()
        self.scene().clear()
        self.level = level
        for data in level.nodes:
            item = NodeItem(data, self)
            self.nodes[data['id']] = item
            self.scene().addItem(item)
        for a,b in level.edges:
            path = QGraphicsPathItem()
            path.setPen(QPen(QColor(GOLD), 2))
            path.setZValue(-1)
            self.scene().addItem(path)
            self.edge_items.append((a,b,path))
        self.update_edges()
        self.fit_all()

    def update_edges(self):
        for a,b,item in self.edge_items:
            if a not in self.nodes or b not in self.nodes:
                continue
            source,target = self.nodes[a],self.nodes[b]
            start = source.pos() + QPointF(source.data.get('w',150),source.data.get('h',80)/2)
            end = target.pos() + QPointF(0,target.data.get('h',80)/2)
            middle = (start.x()+end.x())/2
            path = QPainterPath(start)
            path.lineTo(middle,start.y())
            path.lineTo(middle,end.y())
            path.lineTo(end)
            item.setPath(path)

    def selection_changed(self):
        items = [i for i in self.scene().selectedItems() if isinstance(i,NodeItem)]
        self.node_selected.emit(items[0].data if items else None)

    def move_node(self, identifier, x, y):
        item = self.nodes[identifier]
        self.undo_stack.push(MoveNode(item,(item.x(),item.y()),(x,y),self))

    def fit_all(self):
        if self.nodes:
            rect = QRectF()
            for node in self.nodes.values():
                rect = rect.united(node.sceneBoundingRect())
            self.fitInView(rect.adjusted(-65,-90,65,90), Qt.KeepAspectRatio)
            scale = self.transform().m11()
            if scale > 1.5:
                self.scale(1.5/scale,1.5/scale)
            self.zoom_changed.emit(round(self.transform().m11()*100))

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor('#17212e'))
        step = 25 if self.transform().m11() > .5 else 100
        painter.setPen(QPen(QColor('#344152'), 0))
        x = math.floor(rect.left()/step)*step
        points=[]
        while x <= rect.right():
            y=math.floor(rect.top()/step)*step
            while y <= rect.bottom():
                points.append(QPointF(x,y)); y+=step
            x+=step
        if points:
            painter.drawPoints(points)

    def wheelEvent(self, event):
        old = self.mapToScene(event.position().toPoint())
        factor = 1.15 if event.angleDelta().y()>0 else 1/1.15
        scale = self.transform().m11()*factor
        if .12 <= scale <= 3.5:
            self.scale(factor,factor)
            delta = self.mapToScene(event.position().toPoint())-old
            self.translate(delta.x(),delta.y())
            self.zoom_changed.emit(round(self.transform().m11()*100))
        event.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self.space=True; self.setCursor(Qt.OpenHandCursor); event.accept()
        elif event.key() in (Qt.Key_Delete,Qt.Key_Backspace):
            self.remove_selected()
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key()==Qt.Key_Space:
            self.space=False; self.unsetCursor()
        super().keyReleaseEvent(event)

    def mousePressEvent(self,event):
        if event.button()==Qt.MiddleButton or (event.button()==Qt.LeftButton and self.space):
            self.panning=True; self.pan_pos=event.position().toPoint(); self.setCursor(Qt.ClosedHandCursor); event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        point=self.mapToScene(event.position().toPoint())
        self.cursor_changed.emit(f'X {point.x():.0f}    Y {point.y():.0f}')
        if self.panning:
            delta=event.position().toPoint()-self.pan_pos; self.pan_pos=event.position().toPoint()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value()-delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value()-delta.y())
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self,event):
        if self.panning:
            self.panning=False; self.setCursor(Qt.OpenHandCursor if self.space else Qt.ArrowCursor);event.accept()
        else:
            super().mouseReleaseEvent(event)

    def remove_selected(self):
        selected = [i for i in self.scene().selectedItems() if isinstance(i,NodeItem)]
        if not selected:
            return
        before_nodes, before_edges = list(self.level.nodes), list(self.level.edges)
        ids={i.data['id'] for i in selected}
        after_nodes=[n for n in before_nodes if n['id'] not in ids]
        after_edges=[e for e in before_edges if not ids.intersection(e)]
        view=self
        class Remove(QUndoCommand):
            def __init__(self):super().__init__('删除选中的元件')
            def apply(self,nodes,edges):
                view.level.nodes[:]=nodes;view.level.edges[:]=edges
                view.load_level(view.level);view.changed.emit()
            def undo(self):self.apply(before_nodes,before_edges)
            def redo(self):self.apply(after_nodes,after_edges)
        self.undo_stack.push(Remove())

    def add_node(self,title,kind='gate',identifier=None):
        if not self.level:return
        import uuid
        center=self.mapToScene(self.viewport().rect().center())
        data=dict(id=identifier or uuid.uuid4().hex[:12],title=title,subtitle='示例元件',kind=kind,
                  x=round(center.x()/10)*10,y=round(center.y()/10)*10,w=156,h=78)
        view=self
        class Add(QUndoCommand):
            def __init__(self):super().__init__('添加 '+title)
            def redo(self):
                view.level.nodes.append(data);view.load_level(view.level);view.changed.emit()
            def undo(self):
                view.level.nodes.remove(data);view.load_level(view.level);view.changed.emit()
        self.undo_stack.push(Add())
