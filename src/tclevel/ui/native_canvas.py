"""Qt scene for real native circuits. Scene units are native grid cells × CELL."""
import math
from pathlib import Path
from PySide6.QtCore import Qt,QRectF,QPointF,Signal,Slot,QTimer,QEvent
from PySide6.QtGui import QColor,QPainter,QPainterPath,QPen,QFont,QPainterPathStroker,QPixmap,QBitmap,QImage,QTransform,QRegion
from PySide6.QtWidgets import QApplication,QGraphicsView,QGraphicsScene,QGraphicsObject,QGraphicsItem,QGraphicsEllipseItem,QGraphicsPathItem
from ..codec import Wire,Component
from ..circuit import CircuitDocument
from ..routing import octilinear_route,nearest_wire_point
from .theme import theme_color
from .canvas_navigation import ensure_pan_space,pan_canvas
from ..component_routing import component_body_bounds

CELL=18
COLORS=['#dcaa69','#6dc5d1','#b4a5dd','#c0cf6e','#d18a9d','#95b3de','#d5d9df','#70b7a1']


class NativeNode(QGraphicsObject):
    def __init__(self,component,view,preview=False):
        super().__init__();self.identity=component.permanent_id;self.view=view
        self.component=component;self.preview=preview
        if not preview:self.setFlags(QGraphicsItem.ItemIsSelectable|QGraphicsItem.ItemIsMovable|QGraphicsItem.ItemSendsGeometryChanges)
        else:
            self.setAcceptedMouseButtons(Qt.NoButton);self.setOpacity(.55)
        self.setData(0,self.identity);self.setPos(component.x*CELL,component.y*CELL);self.setZValue(30 if preview else 3)
        definition=view.document.catalog.get(component.kind)
        self.name=component.user_label or (definition.name if definition else f'未知元件 {component.kind}')
        self.symbol=definition.symbol if definition else '原始记录保留'
        self.immutable=component.is_immutable;self.is_level=component.kind in {41,59}
        self.sprite=view.sprite_pixmap(self.symbol,self.is_level)
        pins=view.document.catalog.pins(component)
        dx=[(p.x-component.x)*CELL for p in pins];dy=[(p.y-component.y)*CELL for p in pins]
        self.body=QRectF(min(dx+[0])+CELL*.5,min(dy+[0])+CELL*.5,max(CELL*2,max(dx+[0])-min(dx+[0])-CELL),max(CELL*2,max(dy+[0])-min(dy+[0])-CELL))
        if self.body.width()<CELL*2 or self.body.height()<CELL*2:self.body=QRectF(-CELL,-CELL,CELL*2,CELL*2)
        # Schematic symbols keep measured pin positions exact; body artwork is not emulated.
        if self.sprite and not self.sprite.isNull():
            width,height=self.sprite.width()*CELL/20,self.sprite.height()*CELL/20
            if component.rotation&1:width,height=height,width
            self.body=QRectF(-width/2,-height/2,width,height)
        elif self.is_level:
            margin=CELL*.35
            left,right=min(dx+[0])+margin,max(dx+[0])-margin
            top,bottom=min(dy+[0])+margin,max(dy+[0])-margin
            width,height=max(CELL*4.2,right-left),max(CELL*4.2,bottom-top)
            self.body=QRectF((left+right-width)/2,(top+bottom-height)/2,width,height)
        else:self.body=QRectF(-CELL*1.3,-CELL*.8,CELL*2.6,CELL*1.6)
        self.selection_rect=self.body;self.hit_shape=QPainterPath();self.hit_shape.addRect(self.body)
        if self.sprite and not self.sprite.isNull():
            transform=QTransform();transform.rotate(90*(component.rotation&3))
            self.selection_rect=transform.mapRect(view.sprite_content_rect(self.symbol,self.is_level))
            self.hit_shape=QPainterPath();self.hit_shape.addRect(self.selection_rect)
        self.bounds=self.body.united(QRectF(min(dx+[0])-6,min(dy+[0])-6,max(dx+[0])-min(dx+[0])+12,max(dy+[0])-min(dy+[0])+12)).adjusted(-5,-5,5,28)
        for pin in pins:
            if pin.hidden:continue
            item=QGraphicsEllipseItem(-4,-4,8,8,self);item.setPos((pin.x-component.x)*CELL,(pin.y-component.y)*CELL)
            item.setBrush(QColor('#7bcee0' if pin.direction=='in' else '#e5b36e'));item.setPen(QPen(QColor('#101924'),1))
            item.setData(1,(self.identity,pin.direction,pin.index));item.setZValue(10)
            if preview:item.setAcceptedMouseButtons(Qt.NoButton)
            item.setToolTip(f'{pin.direction} {pin.index} · {pin.width if pin.width is not None else "自动"} 位\n原版坐标 ({pin.x}, {pin.y})')
        if not preview:self.setToolTip(f'{self.name}\n{self.symbol}\nID {self.identity}\n({component.x}, {component.y}) · r{component.rotation}')
    def boundingRect(self):return self.bounds
    def shape(self):return self.hit_shape
    def paint(self,p,option,widget=None):
        p.setRenderHint(QPainter.Antialiasing)
        if self.sprite and not self.sprite.isNull():
            p.save();p.rotate(90*(self.component.rotation&3))
            width,height=self.sprite.width()*CELL/20,self.sprite.height()*CELL/20
            sprite=self.view.sprite_pixmap(self.symbol,self.is_level)
            p.drawPixmap(QRectF(-width/2,-height/2,width,height),sprite,sprite.rect());p.restore()
            if self.isSelected():
                p.setBrush(Qt.NoBrush);p.setPen(QPen(QColor('#65c4d9'),1));p.drawRect(self.selection_rect)
            if self.is_level:
                label=self.selection_rect.adjusted(CELL*.25,CELL*.35,-CELL*.25,-CELL*.35)
                p.setPen(theme_color('#e0e8f2',self.view));p.setFont(QFont('Microsoft YaHei UI',7))
                p.drawText(label.adjusted(3,2,-3,-2),Qt.AlignCenter|Qt.TextWordWrap,self.name[:32])
        else:
            p.setBrush(theme_color('#293c4d' if self.is_level else '#263548',self.view))
            p.setPen(QPen(QColor('#65c4d9' if self.isSelected() else ('#be757b' if self.immutable else '#61758e')),2 if self.isSelected() else 1))
            p.drawRoundedRect(self.body,5,5);p.setPen(theme_color('#e0e8f2',self.view));p.setFont(QFont('Microsoft YaHei UI',8))
            p.drawText(self.body.adjusted(3,3,-3,-3),Qt.AlignCenter|Qt.TextWordWrap,self.name[:32])
        if not self.preview:
            p.setPen(theme_color('#8ba1ba',self.view));p.setFont(QFont('Consolas',6))
            p.drawText(self.bounds.adjusted(0,0,0,-1),Qt.AlignBottom|Qt.AlignHCenter,str(self.identity)[-7:])
    def mousePressEvent(self,event):
        super().mousePressEvent(event)
        self.view.drag_ids=self.view.selected_ids();self.view.drag_origin=(self.x(),self.y())
    def mouseReleaseEvent(self,event):
        super().mouseReleaseEvent(event)
        origin=self.view.drag_origin
        if origin:
            dx=round((self.x()-origin[0])/CELL);dy=round((self.y()-origin[1])/CELL)
            if dx or dy:self.view.perform(lambda:self.view.document.move(self.view.drag_ids,dx,dy))
            else:self.view.rebuild()
        self.view.drag_origin=None
    def mouseDoubleClickEvent(self,event):
        component=self.view.document.component(self.identity)
        if component.kind in {41,59}:self.view.level_requested.emit(component.user_label);event.accept()
        else:super().mouseDoubleClickEvent(event)
    def itemChange(self,change,value):
        if change==QGraphicsItem.ItemPositionHasChanged and not self.view.rebuilding:self.view.wire_timer.start()
        return super().itemChange(change,value)


class NativeWire(QGraphicsPathItem):
    def __init__(self,*args,view=None,**kwargs):
        super().__init__(*args,**kwargs);self.node_markers=[];self.view=view
    def shape(self):
        stroker=QPainterPathStroker();stroker.setWidth(16);return stroker.createStroke(self.path())
    def paint(self,p,option,widget=None):
        # The base path item's selected state draws its entire bounding rectangle.
        # Keep selection on the wire itself without changing its model color or hit area.
        pen=QPen(self.pen())
        if self.isSelected():pen.setColor(theme_color('#5b9dff',self.view))
        p.save();p.setPen(pen);p.setBrush(Qt.NoBrush);p.drawPath(self.path());p.restore()


class NativeCircuitView(QGraphicsView):
    changed=Signal();selection_changed=Signal(object);error=Signal(str);level_requested=Signal(str);view_changed=Signal();link_mode_changed=Signal(bool);erase_mode_changed=Signal(bool)
    def __init__(self,parent=None):
        super().__init__(parent);self.scene_model=QGraphicsScene(self);self.setScene(self.scene_model)
        self.document=None;self.nodes={};self.wires=[];self.rebuilding=False;self.size=64
        self.drag_origin=None;self.drag_ids=[];self.panning=False;self.space=False;self.pan_origin=None
        self.link_mode=False;self.link_start=None;self.link_start_pin=None;self.link_origin=None;self.link_moved=False;self.link_insert=None;self.rubber=None;self.clipboard=None
        self.placement_kind=None;self.placement_attributes={};self.placement_rotation=0;self.placement_cell=(0,0);self.placement_ghost=None
        self.sprite_directory=None;self.sprite_cache={};self.sprite_content_cache={}
        self.erasing=False;self.erase_document=None;self.erase_position=None
        self.erase_mode=False;self.before_edit=lambda:True
        self.erase_timer=QTimer(self);self.erase_timer.setInterval(70);self.erase_timer.timeout.connect(self._erase_tick)
        self.setRenderHints(QPainter.Antialiasing|QPainter.TextAntialiasing)
        self.setDragMode(QGraphicsView.RubberBandDrag);self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setBackgroundBrush(QColor('#151e2b'));self.setMouseTracking(True)
        self.wire_timer=QTimer(self);self.wire_timer.setSingleShot(True);self.wire_timer.setInterval(16);self.wire_timer.timeout.connect(self.redraw_wires)
        self.scene_model.selectionChanged.connect(self._selection)
    def set_link_mode(self,enabled):
        if self.link_mode==bool(enabled):return
        self._finish_erase()
        self.link_mode=bool(enabled)
        if self.link_mode:self.set_erase_mode(False);self.cancel_placement()
        self.cancel_wire_draw();self.scene_model.clearSelection()
        self.viewport().setCursor(Qt.CrossCursor if self.link_mode else Qt.ArrowCursor)
        if self.document:self.redraw_wires()
        if self.link_mode:self.setFocus(Qt.OtherFocusReason)
        self.link_mode_changed.emit(self.link_mode)
    def set_erase_mode(self,enabled):
        self._finish_erase();self.erase_mode=bool(enabled)
        if self.erase_mode:self.set_link_mode(False);self.cancel_placement();self.scene_model.clearSelection();self.setFocus()
        self.viewport().setCursor(Qt.CrossCursor if self.erase_mode or self.link_mode else Qt.ArrowCursor)
        self.erase_mode_changed.emit(self.erase_mode)
    def cancel_wire_draw(self):
        if self.rubber is not None:
            self.scene_model.removeItem(self.rubber);self.rubber=None
        self.link_start=None;self.link_start_pin=None;self.link_origin=None;self.link_moved=False;self.link_insert=None
    def _wire_at(self,position):
        for item in self.items(position):
            if isinstance(item,NativeWire):return item.data(2)
        return None
    @staticmethod
    def _item_delete_target(item):
        while item is not None:
            if isinstance(item,NativeWire):return ('wire',item.data(2))
            if isinstance(item,NativeNode):return ('component',item.identity)
            item=item.parentItem()
        return None
    def _delete_target(self,position):
        for item in self.items(position):
            target=self._item_delete_target(item)
            if target is not None:return target
        return None
    def _delete_targets(self,targets):
        if not targets or not self.document:return False
        identities={identity for kind,identity in targets if kind=='component'}
        indices={identity for kind,identity in targets if kind=='wire'}
        result=self.perform(lambda:self.document.erase(identities,indices))
        if result is None:self._finish_erase()
        return bool(result)
    def _delete_at(self,position):
        target=self._delete_target(position)
        return self._delete_targets({target}) if target is not None else False
    def _begin_erase(self,position):
        self._finish_erase()
        if not self.document or not self.before_edit():return
        self.setFocus(Qt.MouseFocusReason);self.document.begin_edit_group()
        self.erasing=True;self.erase_document=self.document;self.erase_position=position
        self._delete_at(position)
        if self.erasing:self.erase_timer.start(250)
    def _finish_erase(self):
        if not getattr(self,'erasing',False):return
        document=self.erase_document;self.erasing=False;self.erase_document=None;self.erase_position=None
        self.erase_timer.stop();document.end_edit_group()
    def _erase_tick(self):
        if not self.erasing:return
        if self.document is not self.erase_document or not QApplication.mouseButtons()&Qt.LeftButton or not self.viewport().rect().contains(self.erase_position):
            self._finish_erase();return
        if self.erase_timer.interval()!=70:self.erase_timer.setInterval(70)
        self._delete_at(self.erase_position)
    def _erase_sweep_to(self,position):
        if not self.erasing:return
        if self.document is not self.erase_document:self._finish_erase();return
        if position==self.erase_position:
            if self.viewport().rect().contains(position):self._delete_at(position)
        else:
            path=QPainterPath(self.mapToScene(self.erase_position));path.lineTo(self.mapToScene(position))
            stroker=QPainterPathStroker();stroker.setWidth(1/max(.001,abs(self.transform().m11())))
            clip=QPainterPath();clip.addPolygon(self.mapToScene(self.viewport().rect()));clip.closeSubpath()
            swept=stroker.createStroke(path).intersected(clip)
            targets={self._item_delete_target(item) for item in self.scene_model.items(swept,Qt.IntersectsItemShape)}-{None}
            self.erase_position=position;self._delete_targets(targets)
        if not self.viewport().rect().contains(position):self._finish_erase()
    def event(self,event):
        if event.type() in {QEvent.ShortcutOverride,QEvent.WindowDeactivate}:self._finish_erase()
        return super().event(event)
    def focusOutEvent(self,event):
        self._finish_erase();super().focusOutEvent(event)
    def hideEvent(self,event):
        self._finish_erase();super().hideEvent(event)
    def viewportEvent(self,event):
        if event.type()==QEvent.Leave:self._finish_erase()
        return super().viewportEvent(event)
    def _link_target(self,position):
        pin=self._pin_at(position)
        if pin:
            value=self.document.pin(*pin);return (value.x,value.y),pin
        point=self.mapToScene(position);wire=self._wire_at(position)
        if wire is not None:
            nearest=nearest_wire_point(self.document.data.wires[wire].points,(point.x()/CELL,point.y()/CELL),include_endpoints=True)
            if nearest:return nearest[1],None
        return (round(point.x()/CELL),round(point.y()/CELL)),None
    def _update_wire_preview(self,position):
        if self.link_start is None or self.rubber is None:return
        point,pin=self._link_target(position)
        path=QPainterPath()
        for index,value in enumerate(octilinear_route(self.link_start,point)):
            target=QPointF(value[0]*CELL,value[1]*CELL)
            path.moveTo(target) if index==0 else path.lineTo(target)
        self.rubber.setPath(path)
    def set_sprite_directory(self,directory):
        self.sprite_directory=Path(directory) if directory else None;self.sprite_cache={};self.sprite_content_cache={}
        if self.document:self.rebuild()
    def component_theme(self):
        widget=self
        while widget is not None:
            theme=widget.property('editorTheme')
            if theme in ('dark','light'):return theme
            widget=widget.parentWidget()
        return 'dark'
    def sprite_pixmap(self,symbol,is_level=False):
        if not self.sprite_directory:return QPixmap()
        path=self.sprite_directory/(symbol+'.png')
        theme=self.component_theme();key=(symbol,is_level,theme)
        if key not in self.sprite_cache:
            source=QPixmap(str(path))
            self.sprite_cache[key]=self._sprite_theme(source,is_level,theme)
        return self.sprite_cache[key]
    def sprite_content_rect(self,symbol,is_level=False):
        key=(symbol,is_level)
        if key in self.sprite_content_cache:return self.sprite_content_cache[key]
        sprite=self.sprite_pixmap(symbol,is_level)
        if sprite.isNull():rect=QRectF(-CELL,-CELL,CELL*2,CELL*2)
        else:
            image=sprite.toImage()
            bounds=(QRegion(QBitmap.fromImage(image.createAlphaMask())).boundingRect()
                    if image.hasAlphaChannel() else image.rect())
            if bounds.isEmpty():rect=QRectF()
            else:
                scale=CELL/20;rect=QRectF((bounds.x()-image.width()/2)*scale,(bounds.y()-image.height()/2)*scale,bounds.width()*scale,bounds.height()*scale)
        self.sprite_content_cache[key]=rect;return rect
    def component_body_bounds(self,component):
        definition=self.document.catalog.get(component.kind) if self.document else None
        if definition:
            is_level=component.kind in (41,59)
            sprite=self.sprite_pixmap(definition.symbol,is_level)
            if not sprite.isNull():
                transform=QTransform();transform.rotate(90*(component.rotation&3))
                rect=transform.mapRect(self.sprite_content_rect(definition.symbol,is_level))
                return (component.x+rect.left()/CELL,component.y+rect.top()/CELL,
                        component.x+rect.right()/CELL,component.y+rect.bottom()/CELL)
        return component_body_bounds(component,self.document.catalog)
    @staticmethod
    def _sprite_theme(source,is_level=False,theme='dark'):
        if source.isNull():return source
        # Byte-ordered RGBA avoids endian assumptions and millions of Qt
        # QColor/pixelColor/setPixelColor calls while building the palette.
        image=source.toImage().convertToFormat(QImage.Format_RGBA8888)
        pixels=image.bits()
        body=bytes(theme_color('#293c4d' if is_level else '#263548',theme=theme).getRgb()[:3])
        outline=bytes(theme_color('#61758e',theme=theme).getRgb()[:3])
        text=bytes(theme_color('#e0e8f2',theme=theme).getRgb()[:3])
        for offset in range(0,image.sizeInBytes(),4):
            if not pixels[offset+3]:continue
            red,green,blue=pixels[offset],pixels[offset+1],pixels[offset+2]
            target=text if blue>=red and blue>=green else outline if green>=red else body
            pixels[offset:offset+3]=target
        return QPixmap.fromImage(image)
    def begin_placement(self,kind,attributes=None):
        self._finish_erase()
        if not self.document:return False
        definition=self.document.catalog.get(kind)
        if not definition or not definition.creatable:return False
        self.placement_kind=kind;self.placement_attributes=dict(attributes or {});self.placement_rotation=int(self.placement_attributes.get('rotation',0))&3
        center=self.mapToScene(self.viewport().rect().center());self.placement_cell=(round(center.x()/CELL),round(center.y()/CELL))
        self._refresh_placement_ghost();self.viewport().setCursor(Qt.CrossCursor);return True
    def cancel_placement(self):
        if self.placement_ghost is not None:
            self.scene_model.removeItem(self.placement_ghost);self.placement_ghost=None
        self.placement_kind=None;self.placement_attributes={};self.placement_rotation=0
        self.viewport().setCursor(Qt.ArrowCursor)
    def _refresh_placement_ghost(self):
        if self.placement_ghost is not None:
            self.scene_model.removeItem(self.placement_ghost);self.placement_ghost=None
        if self.placement_kind is None:return
        preview=Component(kind=self.placement_kind,rotation=self.placement_rotation,user_label=self.placement_attributes.get('user_label',''))
        self.placement_ghost=NativeNode(preview,self,preview=True)
        self.placement_ghost.setPos(self.placement_cell[0]*CELL,self.placement_cell[1]*CELL)
        self.scene_model.addItem(self.placement_ghost)
    def _move_placement_ghost(self,position):
        if self.placement_kind is None:return
        point=self.mapToScene(position);self.placement_cell=(round(point.x()/CELL),round(point.y()/CELL))
        if self.placement_ghost:self.placement_ghost.setPos(self.placement_cell[0]*CELL,self.placement_cell[1]*CELL)
    def rotate_placement(self):
        if self.placement_kind is None:return
        self.placement_rotation=(self.placement_rotation+1)&3
        self._refresh_placement_ghost()
    def place_placement(self):
        if self.placement_kind is None or not self.document:return None
        attributes=dict(self.placement_attributes);attributes['rotation']=self.placement_rotation
        result=self.perform(lambda:self.document.add(self.placement_kind,*self.placement_cell,**attributes))
        if result:self.select_ids([result.permanent_id])
        return result
    def load_document(self,document,size=64):
        self._finish_erase()
        self.set_erase_mode(False);self.set_link_mode(False)
        self.cancel_placement();self.cancel_wire_draw();self.document=document;self.size=size;self.drag_origin=None;self.rebuild();self.fit_all()
    def selected_ids(self):return [item.identity for item in self.scene_model.selectedItems() if isinstance(item,NativeNode)]
    def select_ids(self,identities):
        identities=set(identities)
        for identity,item in self.nodes.items():item.setSelected(identity in identities)
    @Slot()
    def _selection(self):
        if not self.rebuilding:self.selection_changed.emit(self.selected_ids())
    def rebuild(self):
        selection=self.selected_ids() if self.nodes else []
        if self.link_start is not None:self.cancel_wire_draw()
        self.rebuilding=True;self.scene_model.blockSignals(True);self.placement_ghost=None;self.scene_model.clear();self.nodes={};self.wires=[];self.rubber=None
        if self.document:
            for component in self.document.data.components:
                item=NativeNode(component,self);self.scene_model.addItem(item);self.nodes[component.permanent_id]=item
            self.redraw_wires()
        rect=self.scene_model.itemsBoundingRect().adjusted(-600,-600,600,600)
        self.scene_model.setSceneRect(rect if not rect.isEmpty() else QRectF(-600,-600,1200,1200))
        ensure_pan_space(self,rect)
        self.select_ids(selection);self.scene_model.blockSignals(False);self.rebuilding=False
        if self.placement_kind is not None:self._refresh_placement_ghost()
        self.viewport().update();self._selection()
    def redraw_wires(self):
        if not self.document:return
        for item in self.wires:self.scene_model.removeItem(item)
        self.wires=[];offsets={}
        for c in self.document.data.components:
            item=self.nodes.get(c.permanent_id)
            if item:
                dx,dy=item.x()/CELL-c.x,item.y()/CELL-c.y
                if dx or dy:
                    for pin in self.document.catalog.pins(c):offsets[(pin.x,pin.y)]=(dx,dy)
        for index,wire in enumerate(self.document.data.wires):
            path=QPainterPath()
            for i,point in enumerate(wire.points):
                dx,dy=offsets.get(point,(0,0)) if i in {0,len(wire.points)-1} else (0,0)
                target=QPointF((point[0]+dx)*CELL,(point[1]+dy)*CELL)
                path.moveTo(target) if i==0 else path.lineTo(target)
            pen=QPen(QColor(COLORS[wire.color%len(COLORS)]),4,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin);pen.setCosmetic(False)
            item=NativeWire(path,view=self);item.setPen(pen)
            item.setData(2,index);item.setFlag(QGraphicsItem.ItemIsSelectable);item.setZValue(4)
            item.setToolTip(f'导线 {index}\n{wire.comment}');self.scene_model.addItem(item);self.wires.append(item)
            if self.link_mode:
                for point in wire.points:
                    marker=QGraphicsEllipseItem(-3,-3,6,6,item);marker.setPos(point[0]*CELL,point[1]*CELL)
                    marker.setBrush(QColor('#bce9ef'));marker.setPen(QPen(QColor('#315b69'),1));marker.setAcceptedMouseButtons(Qt.NoButton)
                    marker.setZValue(11);item.node_markers.append(marker)
    def fit_all(self):
        rect=self.scene_model.itemsBoundingRect()
        if rect.isEmpty():rect=QRectF(-200,-150,400,300)
        self.fitInView(rect.adjusted(-45,-45,45,45),Qt.KeepAspectRatio)
        if self.transform().m11()>2:self.resetTransform();self.scale(2,2);self.centerOn(rect.center())
        ensure_pan_space(self)
        self.view_changed.emit()
    def perform(self,callback):
        if not self.before_edit():return None
        try:result=callback()
        except ValueError as error:self.error.emit(str(error));self.rebuild();return None
        self.rebuild();self.changed.emit();return result
    def undo(self):
        self._finish_erase()
        if not self.before_edit():return
        if self.document:self.document.undo();self.rebuild();self.changed.emit()
    def redo(self):
        self._finish_erase()
        if not self.before_edit():return
        if self.document:self.document.redo();self.rebuild();self.changed.emit()
    def rotate_selected(self):
        self._finish_erase()
        if self.document and self.selected_ids():self.perform(lambda:self.document.rotate(self.selected_ids()))
    def connect_pins(self,a,b):
        if not self.document or not self.before_edit():return False
        try:self.document.connect(a,b)
        except ValueError as error:self.error.emit(str(error));return False
        self.rebuild();self.changed.emit();return True
    def delete_selection(self):
        self._finish_erase()
        if not self.document:return
        identities=self.selected_ids();indices=sorted([item.data(2) for item in self.scene_model.selectedItems() if isinstance(item,NativeWire)],reverse=True)
        def edit():
            for index in indices:self.document.data.wires.pop(index)
            pins={(p.x,p.y) for c in self.document.data.components if c.permanent_id in identities for p in self.document.catalog.pins(c)}
            self.document.data.components[:]=[c for c in self.document.data.components if c.permanent_id not in identities]
            self.document.data.wires[:]=[w for w in self.document.data.wires if not w.points or (w.points[0] not in pins and w.points[-1] not in pins)]
        if identities or indices:self.perform(lambda:self.document._perform(edit))
    def copy_selection(self):
        import copy
        if self.document:self.clipboard=(copy.deepcopy(self.document.data),self.selected_ids())
    def paste_selection(self):
        self._finish_erase()
        if not self.document or not self.clipboard:return
        import copy
        source,identities=self.clipboard;source=CircuitDocument(copy.deepcopy(source),self.document.catalog)
        selected=[c for c in source.data.components if c.permanent_id in identities]
        def edit():
            mapping={};new=[]
            for c in selected:
                clone=copy.deepcopy(c);clone.permanent_id=self.document.new_id();clone.x+=8;clone.y+=8
                mapping[c.permanent_id]=clone.permanent_id;self.document.data.components.append(clone);new.append(clone.permanent_id)
            for c in self.document.data.components:
                if c.permanent_id in new:c.linked=[(mapping.get(a,a),b,name,offset,bits) for a,b,name,offset,bits in c.linked]
            for wire in source.wires_for_components(identities):
                clone=copy.deepcopy(wire);clone.points=[(x+8,y+8) for x,y in clone.points];self.document.data.wires.append(clone)
            return new
        result=self.perform(lambda:self.document._perform(edit))
        if result:self.select_ids(result)
    def _pin_at(self,pos):
        for item in self.items(pos):
            data=item.data(1)
            if data is not None:return tuple(data)
        return None
    def wheelEvent(self,event):
        self._finish_erase()
        factor=1.15 if event.angleDelta().y()>0 else 1/1.15
        if .015<self.transform().m11()*factor<5:
            ensure_pan_space(self,zoom_factor=factor)
            before=self.mapToScene(event.position().toPoint())
            self.scale(factor,factor);after=self.mapToScene(event.position().toPoint());delta=after-before;self.translate(delta.x(),delta.y());self.view_changed.emit()
        event.accept()
    def resizeEvent(self,event):
        super().resizeEvent(event);ensure_pan_space(self)
    def mousePressEvent(self,event):
        if self.placement_kind is not None and event.button()==Qt.RightButton:
            self.cancel_placement();event.accept();return
        if self.placement_kind is not None and event.button()==Qt.LeftButton:
            self.place_placement();event.accept();return
        if event.button()==Qt.MiddleButton or (event.button()==Qt.LeftButton and self.space):
            self.panning=True;self.pan_origin=event.position().toPoint();self.viewport().setCursor(Qt.ClosedHandCursor);event.accept();return
        if event.button()==Qt.RightButton:
            if self.link_mode:self.set_link_mode(False)
            elif self.erase_mode:self.set_erase_mode(False)
            event.accept();return
        if self.erase_mode and event.button()==Qt.LeftButton:
            self._begin_erase(event.position().toPoint());event.accept();return
        if self.link_mode and event.button()==Qt.LeftButton:
            position=event.position().toPoint();self.cancel_wire_draw()
            self.link_start,self.link_start_pin=self._link_target(position);self.link_origin=position
            self.link_insert=self._wire_at(position) if self.link_start_pin is None else None
            self.rubber=QGraphicsPathItem();self.rubber.setPen(QPen(QColor('#7ed4e8'),4,Qt.DashLine,Qt.RoundCap,Qt.RoundJoin));self.rubber.setZValue(20)
            self.scene_model.addItem(self.rubber);self._update_wire_preview(position);event.accept();return
        super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        if self.erasing:
            if event.buttons()&Qt.LeftButton:self._erase_sweep_to(event.position().toPoint())
            else:self._finish_erase()
            event.accept();return
        if self.panning:
            delta=event.position().toPoint()-self.pan_origin;self.pan_origin=event.position().toPoint()
            pan_canvas(self,delta);event.accept();return
        if self.link_mode and self.link_start is not None:
            position=event.position().toPoint()
            if (position-self.link_origin).manhattanLength()>=4:self.link_moved=True
            self._update_wire_preview(position);event.accept();return
        if self.placement_kind is not None:self._move_placement_ghost(event.position().toPoint())
        super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        if self.erasing and event.button()==Qt.LeftButton:
            if self.erasing and event.position().toPoint()!=self.erase_position:self._erase_sweep_to(event.position().toPoint())
            self._finish_erase();event.accept();return
        if self.placement_kind is not None and event.button()==Qt.LeftButton:event.accept();return
        if self.panning:
            self.panning=False;self.viewport().setCursor(Qt.CrossCursor if self.link_mode or self.placement_kind is not None else Qt.ArrowCursor);self.view_changed.emit();event.accept();return
        if self.link_mode and self.link_start is not None and event.button()==Qt.LeftButton:
            position=event.position().toPoint();start=self.link_start;start_pin=self.link_start_pin;insert=self.link_insert
            end,end_pin=self._link_target(position);moved=self.link_moved or (position-self.link_origin).manhattanLength()>=4
            self.cancel_wire_draw()
            if not moved:
                if insert is not None:
                    point=self.mapToScene(position)
                    self.perform(lambda:self.document.split_wire(insert,(point.x()/CELL,point.y()/CELL)))
            elif end!=start:
                path=octilinear_route(start,end)
                self.perform(lambda:self.document.draw_wire(path,connection=(start_pin,end_pin) if start_pin and end_pin else None))
            event.accept();return
        super().mouseReleaseEvent(event)
    def keyPressEvent(self,event):
        if self.erase_mode and event.key()==Qt.Key_Escape:
            self.set_erase_mode(False);event.accept()
        elif self.link_mode and event.key()==Qt.Key_Escape:
            self.set_link_mode(False);event.accept()
        elif self.placement_kind is not None and event.key()==Qt.Key_Escape:
            self.cancel_placement();event.accept()
        elif self.placement_kind is not None and event.key() in {Qt.Key_Space,Qt.Key_R}:
            if not event.isAutoRepeat():self.rotate_placement()
            event.accept()
        elif event.key()==Qt.Key_Space:self.space=True;self.viewport().setCursor(Qt.OpenHandCursor);event.accept()
        elif event.key()==Qt.Key_Delete:self.delete_selection()
        elif event.key()==Qt.Key_R:self.rotate_selected()
        elif event.modifiers()&Qt.ControlModifier and event.key()==Qt.Key_C:self.copy_selection()
        elif event.modifiers()&Qt.ControlModifier and event.key()==Qt.Key_V:self.paste_selection()
        elif event.modifiers()&Qt.ControlModifier and event.key()==Qt.Key_Z:self.undo()
        elif event.modifiers()&Qt.ControlModifier and event.key()==Qt.Key_Y:self.redo()
        else:super().keyPressEvent(event)
    def keyReleaseEvent(self,event):
        if event.key()==Qt.Key_Space:
            self.space=False;self.viewport().setCursor(Qt.CrossCursor if self.link_mode or self.placement_kind is not None else Qt.ArrowCursor)
        else:super().keyReleaseEvent(event)
    def drawBackground(self,p,rect):
        p.save();p.setRenderHint(QPainter.Antialiasing,False)
        p.fillRect(rect,theme_color('#151e2b',self));scale=max(.001,self.transform().m11());step=CELL*max(1,math.ceil(8/(CELL*scale)))
        p.setPen(QPen(theme_color('#344254',self),0))
        x=math.floor(rect.left()/step)*step
        while x<rect.right():
            y=math.floor(rect.top()/step)*step
            while y<rect.bottom():p.drawPoint(QPointF(x,y));y+=step
            x+=step
        extent=max(1,self.size-1)*CELL;p.setPen(QPen(QColor('#58637a'),0,Qt.DashLine));p.setBrush(Qt.NoBrush);p.drawRect(QRectF(-extent,-extent,2*extent,2*extent))
        p.restore()
