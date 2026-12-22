"""Node authoring with one document command per gesture."""
import copy
import json
from PySide6.QtCore import Qt,QPointF,QRectF,QEvent,Signal
from PySide6.QtGui import QColor,QPen,QPainter,QPainterPath,QFont
from PySide6.QtWidgets import QGraphicsView,QGraphicsScene,QGraphicsPathItem,QApplication
from .blueprint_items import NodeItem,PortItem,WireItem
from ..blueprint.model import BlueprintDocument,Node,Edge,Variable,new_id
from ..blueprint.analysis import node_ports

def default_properties(kind,graph,context):
    values={'const':{'type':'Int','value':0},'arithmetic':{'type':'Int','op':'+','a':0,'b':0},'compare':{'type':'Int','op':'==','a':0,'b':0},
        'boolean':{'op':'and','a':True,'b':False},'bitwise':{'type':'Int','op':'&','a':0,'b':0},'convert':{'type':'U8','from_type':'Int','value':0},
        'select':{'type':'Int','condition':True,'true':0,'false':0},'return_result':{'result':'pass'},'branch':{'condition':True},
        'to_text':{'from_type':'Int','value':0},'concat':{'a':'','b':''},'set_error':{'text':''},'ui_text':{'text':'Text'},'ui_color':{'color':0xffffffff},
        'ui_hidden':{'hidden':False},'ui_position':{'x':0,'y':0},'reroute':{'type':'Int','value':0},'comment':{'text':'注释'}}
    result=copy.deepcopy(values.get(kind,{}))
    if kind=='return_input':result={f.name:0 for f in context.io.inputs}
    if kind in {'input_field','output_field','output_is_z'}:
        fields=context.io.inputs if kind=='input_field' else context.io.outputs
        if fields:
            f=fields[0];result['binding']={'component_id':f.component_id,'direction':f.direction,'width':f.width}
    if kind.startswith('local_') and graph.variables:result['variable']=next(iter(graph.variables))
    if kind.startswith('ui_'):
        choices=[t for t in context.ui_targets.values() if kind!='ui_text' or t.kind in {'text','table'}]
        if choices:result['binding']={'export_id':choices[0].id,'kind':choices[0].kind}
    return result

class BlueprintCanvas(QGraphicsView):
    selection_changed=Signal(list);document_changed=Signal();context_menu_requested=Signal(object,object);diagnostic=Signal(str);active_graph_changed=Signal(str)
    def __init__(self,parent=None):
        super().__init__(parent);self.setScene(QGraphicsScene(self));self.logic=None;self.context=None;self.graph_id=None;self.node_items={};self.wire_items=[];self.rebuilding=False
        self.ghost=None;self.placement_source=None;self.wire_start=None;self.wire_preview=None;self.panning=False
        self.node_graphs={};self.graph_origins={};self._section_rects={};self.focus_graph_id=None
        self.setRenderHints(QPainter.Antialiasing|QPainter.TextAntialiasing);self.setMouseTracking(True);self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.NoAnchor);self.setSceneRect(-10000,-10000,20000,20000)
        self.scene().selectionChanged.connect(self.selection_update)
    @property
    def graph(self):return self.logic.blueprint.graphs[self.graph_id] if self.logic and self.graph_id else None
    def identity(self):return str(self.logic.level.project.manifest)+'::'+self.logic.level.id
    def load_document(self,logic,context,graph_id=None):
        self.cancel_interaction();self.logic=logic;self.context=context
        self.graph_id=graph_id or (next(iter(logic.blueprint.graphs)) if logic and logic.blueprint and hasattr(logic.blueprint,'graphs') and logic.blueprint.graphs else None)
        self.focus_graph_id=graph_id;self.rebuild()
    def ordered_graphs(self):
        if not self.logic or not isinstance(self.logic.blueprint,BlueprintDocument):return []
        return sorted(self.logic.blueprint.graphs.values(),key=lambda g:0 if g.function=='get_input' else 1)
    def rebuild(self):
        self.rebuilding=True;self.node_items={};self.node_graphs={};self.graph_origins={};self._section_rects={};self.wire_items=[];self.scene().clear()
        graphs=self.ordered_graphs()
        if graphs:
            for graph in graphs:
                for node in graph.nodes.values():
                    item=NodeItem(node,self,graph_id=graph.id);item.setPos(node.x,node.y);self.scene().addItem(item);self.node_items[node.id]=item;self.node_graphs[node.id]=graph.id
            self.layout_sections()
            self.rebuild_wires()
            self.apply_focus()
        self.rebuilding=False
    def layout_sections(self):
        graphs=self.ordered_graphs()
        if not graphs:return
        bounds={}
        for graph in graphs:
            rect=QRectF()
            for node_id in graph.nodes:
                item=self.node_items.get(node_id)
                if item:rect=rect.united(item.sceneBoundingRect())
            bounds[graph.id]=rect if not rect.isNull() else QRectF(0,0,360,240)
        widths=[max(460.0,rect.width()+140) for rect in bounds.values()]
        heights=[max(360.0,rect.height()+150) for rect in bounds.values()]
        gap=180.0;total=sum(widths)+gap*(len(graphs)-1);x=-total/2;top=-max(heights)/2
        for index,graph in enumerate(graphs):
            rect=QRectF(x,top,widths[index],max(heights));content=bounds[graph.id]
            self._section_rects[graph.id]=rect
            self.graph_origins[graph.id]=QPointF(rect.left()+70-content.left(),rect.top()+72-content.top())
            x+=widths[index]+gap
        for graph in graphs:
            origin=self.graph_origins[graph.id]
            for node_id,node in graph.nodes.items():
                item=self.node_items.get(node_id)
                if item:item.setPos(origin+QPointF(node.x,node.y))
    def section_rects(self):return dict(self._section_rects)
    def section_at(self,position):
        for graph_id,rect in self._section_rects.items():
            if rect.contains(position):return graph_id
        return None
    def graph_origin(self,graph_id):
        return self.graph_origins.get(graph_id,QPointF())
    def graph_to_scene(self,graph_id,x,y):
        origin=self.graph_origin(graph_id);return QPointF(origin.x()+x,origin.y()+y)
    def scene_to_graph(self,graph_id,x,y):
        origin=self.graph_origin(graph_id);return x-origin.x(),y-origin.y()
    def graph_for_node(self,node_id):
        graph_id=self.node_graphs.get(node_id)
        return self.logic.blueprint.graphs.get(graph_id) if graph_id else None
    def set_focus_graph(self,graph_id):
        if graph_id is not None and (not self.logic or not isinstance(self.logic.blueprint,BlueprintDocument) or graph_id not in self.logic.blueprint.graphs):return
        self.focus_graph_id=graph_id
        if graph_id:self.graph_id=graph_id
        self.apply_focus();self.viewport().update()
    def apply_focus(self):
        for node_id,item in self.node_items.items():
            inactive=bool(self.focus_graph_id and self.node_graphs.get(node_id)!=self.focus_graph_id)
            item.setOpacity((.4 if item.node.disabled else 1)*(.35 if inactive else 1))
        for wire in self.wire_items:
            inactive=bool(self.focus_graph_id and self.node_graphs.get(wire.edge.source[0])!=self.focus_graph_id)
            wire.setOpacity(.35 if inactive else 1)
    def set_active_graph(self,graph_id,notify=True):
        if graph_id not in (self.logic.blueprint.graphs if self.logic and isinstance(self.logic.blueprint,BlueprintDocument) else {}):return
        changed=self.graph_id!=graph_id;self.graph_id=graph_id
        if changed and notify:
            self.focus_graph_id=graph_id;self.apply_focus();self.viewport().update();self.active_graph_changed.emit(graph_id)
    def rebuild_wires(self):
        for item in self.wire_items:self.scene().removeItem(item)
        self.wire_items=[]
        if self.graph:
            for edge in self.graph.edges:
                item=WireItem(edge,self);self.scene().addItem(item);self.wire_items.append(item)
    def update_wires(self):
        for wire in self.wire_items:wire.refresh()
    def port_item(self,endpoint,direction):
        item=self.node_items.get(endpoint[0]);return item.ports.get((direction,endpoint[1])) if item else None
    def selected_nodes(self,graph_id=None):
        graph_id=graph_id or self.graph_id
        return [nid for nid,item in self.node_items.items() if item.isSelected() and self.node_graphs.get(nid)==graph_id]
    def selection_update(self):
        if not self.rebuilding:self.selection_changed.emit(self.selected_nodes())
    def fit_all(self):
        if self.node_items or self._section_rects:
            rect=QRectF()
            for item in self._section_rects.values():rect=rect.united(item)
            for item in self.node_items.values():rect=rect.united(item.sceneBoundingRect())
            self.fitInView(rect.adjusted(-80,-80,80,80),Qt.KeepAspectRatio)
            if self.transform().m11()>1.25:self.resetTransform();self.scale(1.25,1.25);self.centerOn(rect.center())
    def begin_placement(self,kind,source_port=None):
        if source_port:
            source_graph=self.graph_for_node(source_port[0][0])
            if source_graph:self.set_active_graph(source_graph.id)
        if not self.graph:return
        self.cancel_interaction();node=Node(new_id(),kind,default_properties(kind,self.graph,self.context));self.ghost=NodeItem(node,self,True,self.graph_id);self.ghost_node=node
        self.placement_source=source_port;self.ghost.setPos(self.mapToScene(self.viewport().rect().center()));self.scene().addItem(self.ghost);self.setFocus()
    def add_node(self,kind,position,properties=None):
        node=Node(new_id(),kind,copy.deepcopy(properties if properties is not None else default_properties(kind,self.graph,self.context)),*position)
        self.logic.history.apply('添加节点',lambda:self.graph.nodes.update({node.id:node}));self.rebuild();self.node_items[node.id].setSelected(True);self.document_changed.emit();return node.id
    def cancel_interaction(self):
        for item in [self.ghost,self.wire_preview]:
            if item and item.scene():self.scene().removeItem(item)
        self.ghost=None;self.placement_source=None;self.wire_preview=None;self.wire_start=None;self.panning=False
    def start_wire(self,endpoint,direction):
        graph=self.graph_for_node(endpoint[0])
        if graph:self.set_active_graph(graph.id)
        self.cancel_interaction();self.wire_start=(endpoint,direction);self.wire_preview=QGraphicsPathItem();self.wire_preview.setPen(QPen(QColor('#efc572'),2));self.wire_preview.setZValue(8);self.scene().addItem(self.wire_preview)
    def update_wire(self,position):
        if self.wire_start:
            item=self.port_item(*self.wire_start)
            if item:
                path=QPainterPath(item.scenePos());path.lineTo(position);self.wire_preview.setPath(path)
    def finish_wire(self,position):
        if not self.wire_start:return
        start,direction=self.wire_start;target=next((i for i in self.scene().items(position) if isinstance(i,PortItem)),None)
        self.cancel_interaction()
        if target and target.port.direction!=direction:
            pair=(target.node.node_id,target.port.name)
            self.connect_ports(start,pair) if direction=='out' else self.connect_ports(pair,start)
        elif target is None:self.context_menu_requested.emit(position,(start,direction))
    def connect_ports(self,source,target):
        source_graph=self.graph_for_node(source[0]);target_graph=self.graph_for_node(target[0])
        if not source_graph or source_graph is not target_graph:
            self.diagnostic.emit('不能连接不同函数分区的节点。');return False
        a=self.port_item(source,'out');b=self.port_item(target,'in')
        if not a or not b or a.port.type!=b.port.type or source[0]==target[0]:self.diagnostic.emit('引脚类型或方向不匹配。');return False
        # Even incomplete graphs must not gain data or execution cycles.
        adjacency={}
        for e in source_graph.edges:adjacency.setdefault(e.source[0],set()).add(e.target[0])
        pending=[target[0]];seen=set()
        while pending:
            nid=pending.pop()
            if nid==source[0]:self.diagnostic.emit('连线会形成循环。');return False
            if nid not in seen:seen.add(nid);pending.extend(adjacency.get(nid,()))
        edge=Edge(new_id(),source,target)
        def edit():
            source_graph.edges[:]=[e for e in source_graph.edges if e.target!=target and not (a.port.type=='Exec' and e.source==source)]
            source_graph.edges.append(edge)
        self.logic.history.apply('连接引脚',edit);self.rebuild_wires();self.document_changed.emit();return True
    def delete_selection(self):
        nodes=set(self.selected_nodes());edges={w.edge.id for w in self.wire_items if w.isSelected()}
        if not nodes and not edges:return
        def edit():
            for nid in nodes:self.graph.nodes.pop(nid,None)
            self.graph.edges[:]=[e for e in self.graph.edges if e.id not in edges and e.source[0] not in nodes and e.target[0] not in nodes]
            if self.graph.entry in nodes:self.graph.entry=None
        self.logic.history.apply('删除所选',edit);self.rebuild();self.document_changed.emit()
    def group_selection(self):
        nodes=self.selected_nodes()
        if not nodes:return None
        rect=QRectF()
        for nid in nodes:rect=rect.united(self.node_items[nid].sceneBoundingRect())
        origin=self.graph_origin(self.graph_id)
        return self.add_node('comment',(rect.left()-origin.x()-25,rect.top()-origin.y()-40),{'text':'分组','members':nodes,'width':rect.width()+50,'height':rect.height()+70})
    def copy_selection(self):
        from dataclasses import asdict
        nodes=set(self.selected_nodes())
        if not nodes:return
        payload={'format':'tc-blueprint-clipboard-1','source':self.identity(),'nodes':[asdict(self.graph.nodes[n]) for n in nodes],
            'edges':[asdict(e) for e in self.graph.edges if e.source[0] in nodes and e.target[0] in nodes],'variables':[asdict(v) for v in self.graph.variables.values()]}
        QApplication.clipboard().setText(json.dumps(payload,ensure_ascii=False))
    def paste_selection(self):
        text=QApplication.clipboard().text()
        if len(text)>8*1024*1024:return []
        try:
            value=json.loads(text)
            if value.get('format')!='tc-blueprint-clipboard-1':return []
            node_map={n['id']:new_id() for n in value['nodes']};var_map={v['id']:new_id() for v in value['variables']};nodes=[]
            for raw in value['nodes']:
                n=Node(**raw);n.id=node_map[n.id];n.x+=40;n.y+=40
                if 'variable' in n.properties:n.properties['variable']=var_map.get(n.properties['variable'])
                for key in ['branch','merge']:
                    if key in n.properties:n.properties[key]=node_map.get(n.properties[key])
                if 'members' in n.properties:n.properties['members']=[node_map[v] for v in n.properties['members'] if v in node_map]
                if 'binding' in n.properties and value['source']!=self.identity():n.properties['binding']['unresolved']=True
                nodes.append(n)
            edges=[Edge(new_id(),(node_map[e['source'][0]],e['source'][1]),(node_map[e['target'][0]],e['target'][1])) for e in value['edges']]
            variables=[Variable(var_map[v['id']],v['name'],v['type']) for v in value['variables']]
        except (ValueError,TypeError,KeyError):self.diagnostic.emit('剪贴板不是有效蓝图片段。');return []
        def edit():self.graph.nodes.update({n.id:n for n in nodes});self.graph.edges.extend(edges);self.graph.variables.update({v.id:v for v in variables})
        self.logic.history.apply('粘贴节点',edit);self.rebuild()
        for n in nodes:self.node_items[n.id].setSelected(True)
        self.document_changed.emit();return [n.id for n in nodes]
    def focus_node(self,node_id,port_id=None):
        graph_id=self.node_graphs.get(node_id)
        if graph_id:self.set_active_graph(graph_id)
        item=self.node_items.get(node_id)
        if item:self.scene().clearSelection();item.setSelected(True);self.centerOn(item)
    def undo(self):
        self.cancel_interaction()
        if self.logic and self.logic.history:self.logic.history.undo();self.rebuild();self.document_changed.emit()
    def redo(self):
        self.cancel_interaction()
        if self.logic and self.logic.history:self.logic.history.redo();self.rebuild();self.document_changed.emit()
    def event(self,event):
        if event.type()==QEvent.ShortcutOverride and event.key()==Qt.Key_Escape and (self.ghost or self.wire_start):event.accept();return True
        return super().event(event)
    def keyPressEvent(self,event):
        key=event.key();ctrl=bool(event.modifiers()&Qt.ControlModifier)
        if key==Qt.Key_Escape:self.cancel_interaction();event.accept()
        elif key==Qt.Key_Delete:
            if not event.isAutoRepeat():self.delete_selection()
            event.accept()
        elif ctrl and key==Qt.Key_C:self.copy_selection();event.accept()
        elif ctrl and key==Qt.Key_V:self.paste_selection();event.accept()
        elif ctrl and key==Qt.Key_Z:self.undo();event.accept()
        elif ctrl and key==Qt.Key_Y:self.redo();event.accept()
        else:super().keyPressEvent(event)
    def mousePressEvent(self,event):
        if event.button()==Qt.MiddleButton:self.panning=True;self.pan_start=event.position();event.accept();return
        if event.button()==Qt.LeftButton and self.ghost:
            node=self.ghost_node;scene_position=self.mapToScene(event.position().toPoint());source=self.placement_source
            graph_id=self.graph_for_node(source[0]).id if source and self.graph_for_node(source[0]) else self.graph_id
            self.set_active_graph(graph_id);position=self.scene_to_graph(graph_id,scene_position.x(),scene_position.y());self.cancel_interaction()
            with self.logic.history.transaction('放置节点'):
                nid=self.add_node(node.kind,position,node.properties)
                if source:
                    endpoint,direction=source;item=self.port_item(endpoint,direction)
                    if item:
                        candidates=[p for p in self.node_items[nid].ports.values() if p.port.direction!=direction and p.port.type==item.port.type]
                        if candidates:
                            other=(nid,candidates[0].port.name);self.connect_ports(endpoint,other) if direction=='out' else self.connect_ports(other,endpoint)
            event.accept();return
        if event.button()==Qt.RightButton:
            position=self.mapToScene(event.position().toPoint())
            if self.ghost or self.wire_start:self.cancel_interaction()
            else:self.context_menu_requested.emit(position,None)
            event.accept();return
        if event.button()==Qt.LeftButton:
            graph_id=self.section_at(self.mapToScene(event.position().toPoint()))
            if graph_id:self.set_active_graph(graph_id)
        super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        if self.panning:
            delta=event.position()-self.pan_start;self.pan_start=event.position();self.horizontalScrollBar().setValue(self.horizontalScrollBar().value()-round(delta.x()));self.verticalScrollBar().setValue(self.verticalScrollBar().value()-round(delta.y()));event.accept();return
        if self.ghost:self.ghost.setPos(self.mapToScene(event.position().toPoint()));event.accept();return
        super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MiddleButton:self.panning=False;event.accept();return
        super().mouseReleaseEvent(event)
    def wheelEvent(self,event):
        before=self.mapToScene(event.position().toPoint());factor=1.15 if event.angleDelta().y()>0 else 1/1.15
        if .08<self.transform().m11()*factor<2.5:
            self.scale(factor,factor);after=self.mapToScene(event.position().toPoint());self.translate((after-before).x(),(after-before).y())
        event.accept()
    def focusOutEvent(self,event):self.cancel_interaction();super().focusOutEvent(event)
    def hideEvent(self,event):self.cancel_interaction();super().hideEvent(event)
    def drawBackground(self,p,rect):
        p.fillRect(rect,QColor('#141d29'))
        for graph_id,section in self._section_rects.items():
            active=graph_id==self.focus_graph_id
            p.setPen(QPen(QColor('#4b7590' if active else '#30465b'),2))
            p.setBrush(QColor('#172536' if active else '#131f2d'))
            p.drawRoundedRect(section,12,12)
        p.setPen(QPen(QColor('#26364a'),0));step=40
        x=int(rect.left()//step)*step
        while x<rect.right():
            y=int(rect.top()//step)*step
            while y<rect.bottom():p.drawPoint(QPointF(x,y));y+=step
            x+=step
        if not self.logic or not isinstance(self.logic.blueprint,BlueprintDocument):return
        for graph_id,section in self._section_rects.items():
            graph=self.logic.blueprint.graphs.get(graph_id)
            if not graph:continue
            active=graph_id==self.focus_graph_id
            p.setPen(QColor('#d9eaf3' if active else '#91a8b8'))
            p.setFont(QFont('Microsoft YaHei UI',11,QFont.DemiBold))
            title='获取测试输入' if graph.function=='get_input' else '检查测试输出'
            p.drawText(section.adjusted(20,12,-20,-section.height()+48),Qt.AlignLeft|Qt.AlignVCenter,title)
            p.setPen(QColor('#71899a'))
            p.setFont(QFont('Consolas',8))
            signature='get_input(cycle: Int) → Input' if graph.function=='get_input' else 'check_output(cycle, input, output) → TestResult'
            p.drawText(section.adjusted(20,38,-20,-section.height()+64),Qt.AlignLeft|Qt.AlignVCenter,signature)
