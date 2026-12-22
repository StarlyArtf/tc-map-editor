"""Graphics primitives for the native blueprint scene."""
from PySide6.QtCore import Qt,QRectF,QPointF
from PySide6.QtGui import QColor,QPen,QBrush,QFont,QPainterPath,QPolygonF,QPainterPathStroker
from PySide6.QtWidgets import QGraphicsObject,QGraphicsItem,QGraphicsPathItem
from ..blueprint.analysis import node_ports,Port
from ..blueprint.registry import node_definition

def port_color(typ):
    if typ=='Exec':return QColor('#e9edf5')
    if typ=='Bool':return QColor('#d77594')
    if typ=='Str':return QColor('#b299e0')
    return QColor('#66c5d5')

class PortItem(QGraphicsObject):
    def __init__(self,node,port):
        super().__init__(node);self.node=node;self.port=port;self.setZValue(5)
        self.setAcceptedMouseButtons(Qt.LeftButton);self.setCursor(Qt.CrossCursor);self.setToolTip(f'{port.name} · {port.type}')
    def boundingRect(self):return QRectF(-8,-8,16,16)
    def paint(self,p,option,widget=None):
        p.setPen(QPen(port_color(self.port.type),1.4));p.setBrush(port_color(self.port.type))
        if self.port.type=='Exec':p.drawPolygon(QPolygonF([QPointF(-5,-5),QPointF(6,0),QPointF(-5,5)]))
        else:p.drawEllipse(QRectF(-5,-5,10,10))
    def mousePressEvent(self,event):self.node.canvas.start_wire((self.node.node_id,self.port.name),self.port.direction);event.accept()
    def mouseMoveEvent(self,event):self.node.canvas.update_wire(event.scenePos());event.accept()
    def mouseReleaseEvent(self,event):
        self.node.canvas.finish_wire(event.scenePos());event.accept()

class NodeItem(QGraphicsObject):
    def __init__(self,node,canvas,preview=False,graph_id=None):
        super().__init__();self.node_id=node.id;self.kind=node.kind;self.canvas=canvas;self.preview=preview;self.ports={};self.node=node
        self.graph_id=graph_id or canvas.graph_id;graph=canvas.logic.blueprint.graphs[self.graph_id]
        try:ports=node_ports(node,graph,canvas.context)
        except ValueError:ports=[Port('value','out','U8')]
        ins=[p for p in ports if p.direction=='in'];outs=[p for p in ports if p.direction=='out']
        self.height=max(88,54+max(len(ins),len(outs))*25);self.width=230
        if node.kind=='comment':
            self.width=max(230,min(10000,float(node.properties.get('width',230))));self.height=max(100,min(10000,float(node.properties.get('height',100))))
        self.setPos(node.x,node.y);self.setZValue(2);self.setToolTip(node_definition(node.kind).title)
        if node.kind=='comment':self.setZValue(-1)
        if node.disabled:self.setOpacity(.4)
        for group,x in [(ins,0),(outs,self.width)]:
            for index,port in enumerate(group):
                item=PortItem(self,port);item.setPos(x,48+index*25);self.ports[port.direction,port.name]=item
        if preview:self.setOpacity(.5);self.setAcceptedMouseButtons(Qt.NoButton)
        else:self.setFlags(QGraphicsItem.ItemIsSelectable|QGraphicsItem.ItemIsMovable|QGraphicsItem.ItemSendsGeometryChanges)
    def boundingRect(self):return QRectF(-9,-3,self.width+18,self.height+6)
    def paint(self,p,option,widget=None):
        color='#68cadd' if self.isSelected() else '#41566f';p.setPen(QPen(QColor(color),2 if self.isSelected() else 1));p.setBrush(QColor('#202d40'));p.drawRoundedRect(QRectF(0,0,self.width,self.height),7,7)
        p.setPen(Qt.NoPen);p.setBrush(QColor('#30586b' if node_definition(self.kind).effect else '#394963'));p.drawRoundedRect(QRectF(1,1,self.width-2,29),6,6)
        p.setPen(QColor('#e4edf5'));p.setFont(QFont('Microsoft YaHei UI',10));p.drawText(QPointF(10,21),node_definition(self.kind).title)
        p.setFont(QFont('Microsoft YaHei UI',8))
        if self.kind=='comment':
            p.setPen(QColor('#a8bed2'));p.drawText(QRectF(12,42,self.width-24,self.height-50),Qt.TextWordWrap,str(self.node.properties.get('text','')));return
        summary=self.node.properties.get('value',self.node.properties.get('result',self.node.properties.get('op','')))
        if summary!='':p.setPen(QColor('#a8bed2'));p.drawText(QPointF(12,self.height-10),str(summary).replace('\n',' ')[:32])
        for (direction,name),item in self.ports.items():
            p.setPen(port_color(item.port.type));label=(name if item.port.type=='Exec' else f'{name} · {item.port.type}')
            if direction=='in':p.drawText(QPointF(12,item.y()+4),label)
            else:p.drawText(QRectF(self.width/2,item.y()-10,self.width/2-12,20),Qt.AlignRight|Qt.AlignVCenter,label)
    def itemChange(self,change,value):
        if change==QGraphicsItem.ItemPositionHasChanged and not self.canvas.rebuilding:self.canvas.update_wires()
        return super().itemChange(change,value)
    def mousePressEvent(self,event):
        if not self.preview:self.canvas.set_active_graph(self.graph_id)
        super().mousePressEvent(event)
        if self.kind=='comment':
            for nid in self.node.properties.get('members',[]):
                if nid in self.canvas.node_items:self.canvas.node_items[nid].setSelected(True)
        selected=set(self.canvas.selected_nodes(self.graph_id));graph=self.canvas.logic.blueprint.graphs[self.graph_id]
        self.starts={nid:(n.x,n.y) for nid,n in graph.nodes.items() if nid in selected}
    def mouseReleaseEvent(self,event):
        super().mouseReleaseEvent(event)
        graph=self.canvas.logic.blueprint.graphs[self.graph_id]
        positions={nid:self.canvas.scene_to_graph(self.graph_id,self.canvas.node_items[nid].x(),self.canvas.node_items[nid].y()) for nid in self.starts if nid in self.canvas.node_items}
        def edit():
            for nid,(x,y) in positions.items():graph.nodes[nid].x=x;graph.nodes[nid].y=y
        if any(positions[nid]!=self.starts[nid] for nid in positions):self.canvas.logic.history.apply('移动节点',edit);self.canvas.document_changed.emit()

class WireItem(QGraphicsPathItem):
    def __init__(self,edge,canvas):
        super().__init__();self.edge=edge;self.canvas=canvas;self.setZValue(1);self.setFlag(QGraphicsItem.ItemIsSelectable);self.refresh()
    def shape(self):
        stroke=QPainterPathStroker();stroke.setWidth(14);return stroke.createStroke(self.path())
    def refresh(self):
        a=self.canvas.port_item(self.edge.source,'out');b=self.canvas.port_item(self.edge.target,'in')
        if not a or not b:return
        start=a.scenePos();end=b.scenePos();path=QPainterPath(start);bend=max(65,abs(end.x()-start.x())*.5)
        path.cubicTo(start+QPointF(bend,0),end-QPointF(bend,0),end);self.setPath(path);self.setPen(QPen(port_color(a.port.type),2.3))
    def paint(self,p,option,widget=None):
        if self.isSelected():p.setPen(QPen(QColor('#f3cb77'),3));p.drawPath(self.path())
        else:super().paint(p,option,widget)
