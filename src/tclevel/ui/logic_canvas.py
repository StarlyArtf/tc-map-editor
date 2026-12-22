"""Editable Simplex blueprint: expression values and structured execution wires."""
from dataclasses import dataclass
from types import SimpleNamespace
from PySide6.QtCore import Qt,QPointF,QRectF,Signal,QEvent,QTimer
from PySide6.QtGui import QColor,QFont,QPainter,QPainterPath,QPainterPathStroker,QPen,QKeySequence,QTransform
from .theme import theme_color,appearance_stylesheet,INLINE_STYLE,style_combobox_options
from .canvas_navigation import ensure_pan_space,pan_canvas
from PySide6.QtWidgets import QGraphicsItem,QGraphicsObject,QGraphicsPathItem,QGraphicsScene,QGraphicsView,QMenu,QGraphicsProxyWidget,QLineEdit,QComboBox,QWidget,QHBoxLayout
from ..logic_authoring import (add_node,connect_data,connect_exec,disconnect_data,disconnect_connection,delete_nodes,children,child,function_name,library_templates,duplicate_nodes,ConnectionRef,EXPRESSION_KINDS,STATEMENT_KINDS,HIDDEN_FIELDS,available_types,bind_variable_node,change_variable_type,rename_variable,set_scalar_field)
from ..logic_graph import _infer_graph_type
from ..project import ProjectError
from ..logic_layout import Geometry,resolve_layouts,display_nodes,move_section,resize_section,place_new_section,nearby,DEFAULT_WIDTH,DEFAULT_HEIGHT,MIN_WIDTH,MIN_HEIGHT
from ..logic_authoring import TEMPLATES
from .logic_frames import FunctionFrameItem

_TITLES={'global_var':'全局变量','var':'声明变量','let':'声明不可变值','assign':'设置变量','global_var_read':'读取全局变量','local_var_read':'读取局部变量','global_var_set':'设置全局变量','local_var_set':'设置局部变量','return':'返回','break':'跳出循环','continue':'下一次循环','if':'条件分支','static_if':'编译期分支 #if','asm_decl':'汇编块 · 源码','extern_decl':'外部库','call_conv_decl':'调用约定','type_decl':'类型声明','elif':'否则如果','while':'while 循环','for':'for 循环','switch':'分支选择','identifier':'读取变量','cycle':'获取当前测试周期','number':'数值常量','string':'文本常量','bool':'布尔常量','call':'函数调用','to_text':'转换为文本','member':'读取成员','input_read':'读取输入','output_read':'读取输出','output_is_z':'输出高阻状态','index':'数组索引','binary':'运算','concat':'拼接文本','unary':'一元运算','ternary':'条件选值','array':'数组','struct_literal':'构造结构体','field':'结构字段','cast':'类型转换','expression_statement':'调用函数','param':'参数','block':'语句块','case':'case 分支'}
_ROLE={'left':'A','right':'B','value':'值','condition':'条件','target':'目标','expression':'表达式','argument':'参数','arg':'参数','base':'对象','index':'索引','callee':'函数','then':'成立','else':'否则','body':'执行内容','next':'然后','exec':'执行','item':'项'}
def node_title(kind):return _TITLES.get(kind,kind.replace('_',' '))
_TITLES.update({'test_result':'测试结果','const_decl':'编译期常量','output_is_z':'读取输出高阻状态'})
def type_color(type_name):
 type_name=str(type_name or '')
 if type_name[:1]=='U' and type_name[1:].isdigit():return QColor('#4aa8ff')
 if type_name[:1]=='S' and type_name[1:].isdigit():return QColor('#ff9d4d')
 if type_name=='Int':return QColor('#b18cff')
 if type_name=='Bool':return QColor('#55d68b')
 if type_name=='Str':return QColor('#f2c94c')
 if type_name.startswith('Arr['):return QColor('#e17bd7')
 if type_name in {'Input','Output','None'}:return QColor('#7f91a8')
 if type_name:
  palette=['#72d5ce','#5ec8e5','#a5d36b','#e58fb6','#c7a3ff','#ffb38a']
  index=sum((position+1)*ord(char) for position,char in enumerate(type_name))%len(palette)
  return QColor(palette[index])
 return QColor('#8b9bad')
def color(kind,type_name='',widget=None):
 return theme_color('#e1e6ee' if kind=='exec' else type_color(type_name),widget)
@dataclass
class Pin:
 owner:str;kind:str;direction:str;role:str;ordinal:int=0;label:str='';type_name:str=''
 @property
 def key(self):return (self.kind,self.direction,self.role,self.ordinal)

class LogicPortItem(QGraphicsObject):
 def __init__(self,parent,pin):
  super().__init__(parent);self.pin=pin;self.setZValue(8);self.setCursor(Qt.CrossCursor)
  tip=pin.label or pin.role
  if pin.kind!='exec':tip+='\n类型: '+(pin.type_name or '未知')
  self.setToolTip(tip);self.setAcceptedMouseButtons(Qt.LeftButton)
 def boundingRect(self):return QRectF(-9,-9,18,18)
 def paint(self,p,option,widget=None):
  tint=color(self.pin.kind,self.pin.type_name,self.parentItem().canvas)
  p.setPen(QPen(tint,1.5));p.setBrush(tint)
  if self.pin.kind=='exec':p.drawRect(QRectF(-5,-5,10,10))
  else:p.drawEllipse(QRectF(-5,-5,10,10))
 def mousePressEvent(self,e):self.parentItem().canvas.start_wire(self);e.accept()
 def mouseMoveEvent(self,e):self.parentItem().canvas.update_wire(e.scenePos());e.accept()
 def mouseReleaseEvent(self,e):self.parentItem().canvas.finish_wire(e.scenePos());e.accept()

class LogicNodeItem(QGraphicsObject):
 def __init__(self,node,canvas,section,origin,entry=False):
  super().__init__();self.node=node;self.canvas=canvas;self.section=section;self.origin=origin;self.entry=entry;self.ports={};self.inline_editors={};self.inline_proxies=[]
  self.setFlags(QGraphicsItem.ItemIsSelectable|QGraphicsItem.ItemIsMovable|QGraphicsItem.ItemSendsGeometryChanges);self.setZValue(3);self.setPos(origin+QPointF(node.x,node.y))
  pins=[];self.title=section.title+' · 入口' if entry else node_title(node.kind)
  if entry:
   pins=[Pin(node.id,'exec','out','next',label='开始')]
   for ordinal,link in enumerate(r for r in sorted(section.root_links,key=lambda r:r.ordinal) if r.role=='param'):
    parameter=section.nodes[link.target];typ=parameter.fields.get('type','Int');name=parameter.fields.get('name','')
    pins.append(Pin(parameter.id,'data','out','value',ordinal,name+' · '+typ,typ))
  else:
   effective=node
   if node.kind=='expression_statement':effective=child(section,node.id,'expression') or node
   elif node.fields.get('call_result'):effective=child(section,node.id,'value') or node
   name=function_name(section,node)
   if name:self.title={'set_error':'设置错误提示','ui_set_text':'设置 UI 文本','ui_set_color':'设置 UI 颜色','ui_set_hidden':'设置 UI 隐藏','ui_set_position':'设置 UI 位置'}.get(name,self.title)
   if node.kind=='binary':self.title='运算  '+str(node.fields.get('op',''))
   if node.kind=='member':self.title='读取成员 · '+str(node.fields.get('name',''))
   if node.fields.get('parameter_id'):self.title='读取参数 · '+str(node.fields.get('name',''))
   workflow=node.fields.get('workflow_key')
   if workflow:self.title={'array_length':'数组长度','array_set':'设置数组元素','field_set':'设置结构字段','method_call':'调用对象方法','assert':'测试断言','count_loop':'计数循环'}.get(workflow,self.title)
   if workflow=='enum_value':self.title='枚举值 · '+str(node.fields.get('type',''))
   if node.fields.get('call_result'):self.title='调用并保存结果 · '+str(node.fields.get('name','result'))
   if node.kind=='type_decl':
    text=str(node.fields.get('text',''))
    if ' Struct {' in text:self.title='定义结构体'
    elif ' Enum[' in text:self.title='定义枚举'
   if section.function and ((node.kind in STATEMENT_KINDS and node.kind!='global_var') or node.kind=='case'):
    pins.append(Pin(node.id,'exec','in','exec',label='执行'))
    if node.kind not in {'return','break','continue'}:pins.append(Pin(node.id,'exec','out','next',label='然后'))
   if node.kind in EXPRESSION_KINDS:
    value_type=self.canvas.node_type(section,effective.id);pins.append(Pin(node.id,'data','out','value',0,'值'+(' · '+value_type if value_type else ''),value_type))
   if node.fields.get('call_result'):
    value_type=self.canvas.node_type(section,effective.id);pins.append(Pin(node.id,'data','out','value',0,'结果 · '+value_type,value_type))
   if node.fields.get('count_loop'):
    metadata=node.fields['count_loop'];pins.append(Pin(metadata['initializer_id'],'data','out','value',0,metadata['index']+' · Int','Int'))
   for edge in children(section,effective.id):
    if workflow=='enum_value':continue
    if node.fields.get('count_loop') and edge.role=='condition':continue
    if node.kind in {'input_read','output_read','output_is_z'} and edge.role=='target':continue
    if node.kind in {'global_var_set','local_var_set'} and edge.role=='target':continue
    nested=section.nodes[edge.target]
    if nested.kind=='block':
     label=_ROLE.get(edge.role,edge.role)
     if edge.role=='body':label='循环体' if node.kind in {'while','for'} else '分支内容' if node.kind in {'case','elif'} else '函数体' if node.kind=='function' else '执行内容'
     pins.append(Pin(node.id,'exec','out',edge.role,edge.ordinal,label));continue
    if edge.role=='callee' and nested.kind=='identifier':continue
    if nested.kind=='case':
     from ..simplex_printer import _expression
     from ..logic_graph import _syntax_from_graph
     value=child(section,nested.id,'value')
     label='默认' if nested.fields.get('default') else 'case '+(_expression(_syntax_from_graph(canvas.logic.graph,section,value.id)) if value else '?')
     pins.append(Pin(node.id,'exec','out','case:'+nested.id,edge.ordinal,label));continue
    if nested.kind=='elif':pins.append(Pin(node.id,'exec','out',edge.role,edge.ordinal,'否则如果'));continue
    label=_ROLE.get(edge.role,edge.role)
    if workflow=='assert' and edge.role=='condition':label='应满足条件'
    if effective.kind=='call' and edge.role in {'argument','arg'}:label=canvas.argument_info(section,effective,edge)[0]
    if effective.kind=='ternary':label={'condition':'条件','true':'成立值','false':'否则值'}.get(edge.role,label)
    if effective.kind=='concat' and edge.role in {'left','right'}:label='文本 '+label
    if effective.kind=='to_text' and edge.role in {'argument','arg'}:label='值'
    if nested.fields.get('implicit_default') and effective.kind!='concat':label+=' = '+str(nested.fields.get('text',nested.fields.get('value',nested.fields.get('name',''))))
    input_type=self.canvas.input_type(section,effective.id,edge,nested)
    if effective.kind=='struct_literal' and nested.kind=='field':label=str(nested.fields.get('name',''))
    if input_type:label+=' · '+input_type
    pins.append(Pin(effective.id,'data','in',edge.role,edge.ordinal,label,input_type))
  ins=[p for p in pins if p.direction=='in'];outs=[p for p in pins if p.direction=='out'];self.height=max(102,68+max(len(ins),len(outs))*26)
  if not entry and node.kind in {'number','string','bool','test_result','identifier','global_var','var','let','const_decl','global_var_read','local_var_read','global_var_set','local_var_set'}:self.height+=36
  if not entry and node.kind in {'input_read','output_read','output_is_z'}:self.height+=36
  for group,x in [(ins,0),(outs,260)]:
   for i,pin in enumerate(group):
    port=LogicPortItem(self,pin);port.setPos(x,49+i*26);self.ports[pin.key]=port
  if not entry and canvas.inline_editors_enabled:self.build_inline_editors()
 def build_inline_editors(self):
  kind=self.node.kind
  if kind in {'number','string'}:
   editor=QLineEdit(str(self.node.fields.get('value','')))
   editor.setPlaceholderText('value')
   editor.editingFinished.connect(lambda e=editor:self.canvas.inline_scalar(self.node.id,'value',e.text()))
   self.add_inline_widget('value',editor)
  elif kind in {'bool','test_result'}:
   editor=QComboBox();editor.addItems(['true','false'] if kind=='bool' else ['pass','win','fail']);editor.setCurrentText(str(self.node.fields.get('value','false' if kind=='bool' else 'pass')).lower())
   editor.activated.connect(lambda _,e=editor:self.canvas.inline_scalar(self.node.id,'value',e.currentText()))
   self.add_inline_widget('value',editor)
  elif kind in {'input_read','output_read','output_is_z'}:
   editor=QComboBox();editor.addItems(self.canvas.host_field_names(kind));current=str(self.node.fields.get('name',''))
   if current and editor.findText(current)<0:editor.addItem(current)
   editor.setCurrentText(current)
   editor.setToolTip('选择当前关卡中已有的引脚')
   editor.activated.connect(lambda _,e=editor:self.canvas.inline_scalar(self.node.id,'name',e.currentText()))
   self.add_inline_widget('name',editor)
  elif kind in {'global_var','var','let','const_decl'}:
   symbol=self.canvas.logic.graph.variables.get(self.node.fields.get('variable_id')) if self.canvas.logic and self.canvas.logic.graph else None
   widget=QWidget();layout=QHBoxLayout(widget);layout.setContentsMargins(0,0,0,0);layout.setSpacing(4)
   name=QLineEdit(str(symbol.name).lstrip('#') if symbol else str(self.node.fields.get('name','')));name.setPlaceholderText('name')
   if symbol:name.editingFinished.connect(lambda e=name,v=symbol.id:self.canvas.inline_rename_variable(v,e.text()))
   typ=QComboBox();typ.addItems(available_types(self.canvas.logic.graph));typ.setCurrentText(symbol.type if symbol else self.node.fields.get('declared_type','Int'))
   if self.node.fields.get('call_result'):typ.setEnabled(False);typ.setToolTip('结果类型由所选函数的返回类型决定。')
   if symbol:typ.activated.connect(lambda _,e=typ,v=symbol.id:self.canvas.inline_change_variable_type(v,e.currentText()))
   layout.addWidget(name,1);layout.addWidget(typ,1);self.inline_editors['name']=name;self.inline_editors['type']=typ;self.add_inline_proxy(widget)
  elif kind in {'identifier','global_var_read','local_var_read','global_var_set','local_var_set'}:
   if self.node.fields.get('parameter_id'):
    editor=QComboBox()
    for link in self.section.root_links:
     if link.role=='param':
      parameter=self.section.nodes[link.target];editor.addItem(parameter.fields['name']+' · '+parameter.fields['type'],parameter.id)
    editor.setCurrentIndex(max(0,editor.findData(self.node.fields['parameter_id'])))
    def choose_parameter(_,e=editor):
     param=self.section.nodes.get(e.currentData())
     if param:self.canvas.edit('读取函数参数',lambda g:g.all_nodes()[self.node.id].fields.update(name=param.fields['name'],parameter_id=param.id),defer_rebuild=True)
    editor.activated.connect(choose_parameter);self.add_inline_widget('parameter',editor);return
   editor=QComboBox();editor.addItem('选择变量' if kind=='identifier' else '未绑定变量',None)
   scope='any' if kind=='identifier' else 'local' if kind.startswith('local_') else 'global'
   from ..logic_validation import available_variable_ids
   visible=available_variable_ids(self.canvas.logic.graph,self.section.id,self.node.id)
   for symbol in self.canvas.logic.graph.variables.values():
    if symbol.id not in visible:continue
    if kind.endswith('_set') and symbol.storage!='var':continue
    if scope=='any':in_scope=symbol.scope=='global' or symbol.owner_function_id==self.section.id
    elif scope=='local':in_scope=symbol.scope=='local' and symbol.owner_function_id==self.section.id
    else:in_scope=symbol.scope=='global'
    if in_scope:
     scope_label='全局' if symbol.scope=='global' else '局部'
     editor.addItem(f'{symbol.name} · {symbol.type} · {scope_label}',symbol.id)
   current=self.node.fields.get('variable_id')
   index=editor.findData(current)
   if index<0:
    target=child(self.section,self.node.id,'target') if kind in {'global_var_set','local_var_set'} else None
    if target:index=editor.findData(target.fields.get('variable_id'))
   editor.setCurrentIndex(max(0,index))
   editor.activated.connect(lambda _,e=editor:self.canvas.inline_bind_variable(self.node.id,e.currentData()))
   self.add_inline_widget('variable',editor)
 def add_inline_widget(self,name,widget):
  self.inline_editors[name]=widget;self.add_inline_proxy(widget)
 def add_inline_proxy(self,widget):
  for combo in ([widget] if isinstance(widget,QComboBox) else [])+widget.findChildren(QComboBox):style_combobox_options(combo)
  widget.setProperty('editorTheme',self.canvas.window().property('editorTheme') or 'dark')
  widget.setStyleSheet(appearance_stylesheet(INLINE_STYLE,widget.property('editorTheme')))
  proxy=QGraphicsProxyWidget(self);proxy.setWidget(widget);proxy.setPos(8,self.height-32);proxy.resize(244,27);self.inline_proxies.append(proxy);self.setFlag(QGraphicsItem.ItemIsMovable,True)
 def boundingRect(self):return QRectF(-10,-2,280,self.height+5)
 def paint(self,p,option,widget=None):
  p.setBrush(theme_color('#202d40',self.canvas));p.setPen(QPen(QColor('#70d6da' if self.isSelected() else '#48617a'),2 if self.isSelected() else 1));p.drawRoundedRect(QRectF(0,0,260,self.height),7,7)
  p.setPen(Qt.NoPen);p.setBrush(QColor('#67517a' if self.entry else '#335b6b'));p.drawRoundedRect(QRectF(1,1,258,30),6,6)
  p.setPen(QColor('#edf4fa'));p.setFont(QFont('Microsoft YaHei UI',10,QFont.DemiBold));p.drawText(QRectF(10,2,242,28),Qt.AlignVCenter,self.title)
  p.setFont(QFont('Microsoft YaHei UI',8))
  for port in self.ports.values():
   pin=port.pin;p.setPen(color(pin.kind,pin.type_name,self.canvas));p.drawText(QRectF(12 if pin.direction=='in' else 135,port.y()-10,113,20),Qt.AlignLeft if pin.direction=='in' else Qt.AlignRight,pin.label[:24])
  fields=[str(v) for k,v in self.node.fields.items() if k not in HIDDEN_FIELDS and v is not None and not isinstance(v,(list,dict))]
  if not self.inline_editors:
   p.setPen(theme_color('#a6bdd0',self.canvas));p.drawText(QRectF(12,self.height-24,236,20),Qt.AlignLeft,' · '.join(fields)[:42])
 def itemChange(self,change,value):
  if change==QGraphicsItem.ItemPositionHasChanged and not self.canvas.rebuilding:self.canvas.refresh_edges()
  return super().itemChange(change,value)
 def mouseReleaseEvent(self,e):
  super().mouseReleaseEvent(e)
  if self.entry:return
  positions={nid:(item.x()-item.origin.x(),item.y()-item.origin.y()) for nid,item in self.canvas.node_items.items() if item.isSelected() and not item.entry}
  def mutate(g):
   for nid,(x,y) in positions.items():g.all_nodes()[nid].x=x;g.all_nodes()[nid].y=y
  self.canvas.edit('移动节点',mutate)

class LogicEdgeItem(QGraphicsPathItem):
 def __init__(self,source,target,connection=None):
  super().__init__();self.source=source;self.target=target;self.connection=connection;self.setZValue(1);self.setFlag(QGraphicsItem.ItemIsSelectable,True);self.apply_pen();self.refresh()
 def apply_pen(self):
  canvas=self.source.parentItem().canvas
  self.setPen(QPen(theme_color('#f0b84c',canvas) if self.isSelected() else color(self.source.pin.kind,self.source.pin.type_name,canvas),2))
 def boundingRect(self):return self.path().boundingRect().adjusted(-3,-3,3,3)
 def shape(self):
  stroker=QPainterPathStroker();stroker.setWidth(4);return stroker.createStroke(self.path())
 def refresh(self):
  start=self.source.scenePos();end=self.target.scenePos();delta=end-start
  path=QPainterPath(start)
  if delta.y() and end.x()<=start.x()+60:
   # Aligned execution nodes overlap the old symmetric curve at its midpoint.
   # Route around their right edge so the selectable wire remains visible.
   lane=max(start.x(),end.x())+90
   path.cubicTo(QPointF(lane,start.y()),QPointF(lane,end.y()),end)
  else:
   bend=max(60,abs(delta.x())*.45);path.cubicTo(start+QPointF(bend,0),end-QPointF(bend,0),end)
  self.setPath(path)
 def itemChange(self,change,value):
  if change==QGraphicsItem.ItemSelectedHasChanged:self.apply_pen()
  return super().itemChange(change,value)

class LogicCanvas(QGraphicsView):
 selection_changed=Signal(list);layout_changed=Signal();document_changed=Signal();error=Signal(str);layout_mode_changed=Signal(bool);zoom_changed=Signal()
 MIN_READABLE_ZOOM=.55
 def __init__(self,parent=None):
  super().__init__(parent);self.setScene(QGraphicsScene(self));self.logic=None;self.type_context=None;self._host_input_types=None;self._host_output_types=None;self.node_items={};self.edge_items=[];self._section_rects={};self.frame_items={};self._layouts={};self.layout_mode=False;self.frame_drag=None;self.rebuilding=False;self._rebuild_queued=False;self._rebuild_timer=QTimer(self);self._rebuild_timer.setSingleShot(True);self._rebuild_timer.timeout.connect(self.flush_deferred_rebuild);self.panning=False;self.active_section=None;self.pending_template=None;self.clipboard=None;self.ghost=None;self.wire_start=None;self.preview_wire=None
  self.inline_editors_enabled=True
  self.setMouseTracking(True);self.setRenderHints(QPainter.Antialiasing|QPainter.TextAntialiasing);self.setTransformationAnchor(QGraphicsView.NoAnchor);self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOn);self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn);self.setDragMode(QGraphicsView.RubberBandDrag);self.setSceneRect(-20000,-20000,40000,40000);self.scene().selectionChanged.connect(self._selection)
 def load_logic(self,logic):self.logic=logic;self.rebuild()
 def set_type_context(self,context):
  self.type_context=context;self._host_input_types=None;self._host_output_types=None
 def _host_types(self):
  if self._host_input_types is not None and self._host_output_types is not None:return self._host_input_types,self._host_output_types
  self._host_input_types={};self._host_output_types={}
  if self.type_context is not None:
   try:
    from ..host_context import describe_io
    io=describe_io(self.type_context)
    for target,fields in [(self._host_input_types,io.inputs),(self._host_output_types,io.outputs)]:
     for field in fields:
      target[field.name]=f'U{field.width}'
      for extra in field.extras:target[f'{field.name}_{extra}']='Bool'
   except (ValueError,KeyError,TypeError):pass
  return self._host_input_types,self._host_output_types
 def host_field_names(self,node_kind):
  inputs,outputs=self._host_types();fields=list(inputs if node_kind=='input_read' else outputs)
  if node_kind=='output_is_z':return [name for name in fields if name.endswith('_is_z')]
  return fields
 def node_type(self,section,node_id):
  node=section.nodes.get(node_id)
  if node is None:return ''
  if node.kind in {'input_read','output_read','output_is_z'}:
   base_name='input' if node.kind=='input_read' else 'output'
   inputs,outputs=self._host_types();types=inputs if base_name=='input' else outputs
   field_name=node.fields.get('name','')
   if field_name in types:return types[field_name]
  try:return _infer_graph_type(self.logic.graph,section,node_id,self.logic.graph.variables)
  except (KeyError,ValueError,TypeError,RecursionError):return 'Int'
 def argument_info(self,section,node,edge):
  name=function_name(section,node) or ''
  arguments=[item for item in children(section,node.id) if item.role in {'argument','arg'}]
  index=next((i for i,item in enumerate(arguments) if item.id==edge.id),0)
  builtins={'str':[('值','任意')],'set_error':[('错误消息','Str')],'ui_set_text':[('目标 ID','Str'),('文本','Str')],'ui_set_color':[('目标 ID','Str'),('颜色 RGBA','Int')],'ui_set_hidden':[('目标 ID','Str'),('隐藏','Bool')],'ui_set_position':[('目标 ID','Str'),('坐标 X','Int'),('坐标 Y','Int')]}
  from ..host_api import HOST_FUNCTIONS
  for key,spec in HOST_FUNCTIONS.items():builtins.setdefault(key,spec.parameters)
  if name in builtins and index<len(builtins[name]):return builtins[name][index]
  candidates=[]
  for candidate in self.logic.graph.sections:
   if candidate.function==name:
    params=[candidate.nodes[r.target] for r in sorted(candidate.root_links,key=lambda r:r.ordinal) if r.role=='param'];candidates.append(params)
  params=next((p for p in candidates if len(p)==len(arguments)),candidates[0] if candidates else [])
  if index<len(params):return (('引用 ' if params[index].fields.get('reference') else '')+params[index].fields.get('name','参数 '+str(index+1)),params[index].fields.get('type','Int'))
  return '参数 '+str(index+1),''
 def input_type(self,section,consumer_id,edge,producer):
  node=section.nodes.get(consumer_id)
  if node is None:return self.node_type(section,producer.id)
  if node.kind=='expression_statement':node=child(section,node.id,'expression') or node
  if node.kind=='call' and edge.role in {'argument','arg'}:
   return self.argument_info(section,node,edge)[1] or self.node_type(section,producer.id)
  if node.kind in {'global_var','var','let','const_decl','global_var_set','local_var_set'} and edge.role=='value':
   symbol=self.logic.graph.variables.get(node.fields.get('variable_id'))
   if symbol:return symbol.type
  return self.node_type(section,producer.id)
 def rebuild(self):
  self.cancel_tools();self.rebuilding=True;self.scene().clear();self.node_items={};self.edge_items=[];self._section_rects={};self.frame_items={}
  if not self.logic or not self.logic.graph:self.rebuilding=False;return
  self.hidden=set();self.alias={};self._layouts=resolve_layouts(self.logic.graph)
  for section in self.logic.graph.sections:
   visible,hidden,aliases=display_nodes(section);self.hidden.update(hidden);self.alias.update(aliases)
   for link in section.root_links:
    if link.role=='param':self.alias[link.target]=section.id
   geometry=self._layouts[section.id];rect=QRectF(geometry.x,geometry.y,geometry.width,geometry.height);origin=QPointF(geometry.x+geometry.origin_x,geometry.y+geometry.origin_y);self._section_rects[section.id]=rect
   frame=FunctionFrameItem(section,geometry,self);self.scene().addItem(frame);self.frame_items[section.id]=frame
   if section.function:
    entry=SimpleNamespace(id=section.id,kind='function',fields={},x=0,y=0);item=LogicNodeItem(entry,self,section,origin,True);self.scene().addItem(item);self.node_items[entry.id]=item
   for node in visible:
    item=LogicNodeItem(node,self,section,origin);self.scene().addItem(item);self.node_items[node.id]=item
  for item in self.node_items.values():item.setEnabled(not self.layout_mode)
  for section in self.logic.graph.sections:
   for edge in section.edges:
    producer=self.node_items.get(self.alias.get(edge.target,edge.target));consumer=self.node_items.get(self.alias.get(edge.source,edge.source));target_key=('data','in',edge.role,edge.ordinal)
    if section.nodes[edge.source].kind=='field' and edge.role=='value':
     parent=next((e for e in section.edges if e.target==edge.source and e.role=='field' and section.nodes[e.source].kind=='struct_literal'),None)
     if parent:consumer=self.node_items.get(parent.source);target_key=('data','in','field',parent.ordinal)
    if section.nodes[edge.source].kind=='unary':
     parent=next((e for e in section.edges if e.target==edge.source and e.role=='condition' and section.nodes[e.source].fields.get('workflow_key')=='assert'),None)
     if parent:consumer=self.node_items.get(parent.source);target_key=('data','in','condition',parent.ordinal)
    if producer and consumer:
     output=next((p for p in producer.ports.values() if p.pin.kind=='data' and p.pin.direction=='out' and p.pin.owner==edge.target),producer.ports.get(('data','out','value',0)))
     self.add_wire(output,consumer.ports.get(target_key),ConnectionRef('data',section.id,edge.target,edge.source,role=edge.role,ordinal=edge.ordinal))
   for link in section.root_links:
    block=section.nodes.get(link.target)
    if block and block.kind=='block':self.sequence_wires(section,block,section.id,'next')
   for n in section.nodes.values():
    if n.kind in {'if','elif'}:
     for e in children(section,n.id):
      target=self.node_items.get(e.target);source=self.node_items.get(n.id)
      if section.nodes[e.target].kind=='elif' and target and source:self.add_wire(source.ports.get(('exec','out',e.role,e.ordinal)),target.ports.get(('exec','in','exec',0)),ConnectionRef('elif',section.id,n.id,e.target,role=e.role,ordinal=e.ordinal))
    if n.kind=='switch':
     for e in children(section,n.id):
      case=section.nodes[e.target]
      if case.kind!='case':continue
      body=child(section,case.id,'body');switch=self.node_items.get(n.id)
      if body and switch:self.sequence_wires(section,body,n.id,'case:'+e.target,e.ordinal)
    for edge in children(section,n.id):
     nested=section.nodes[edge.target]
     if nested.kind=='block' and n.kind not in {'block','case'}:self.sequence_wires(section,nested,n.id,edge.role,edge.ordinal)
  ensure_pan_space(self,QRectF(-20000,-20000,40000,40000).united(self.scene().itemsBoundingRect().adjusted(-1500,-1500,1500,1500)))
  self.rebuilding=False;self.viewport().update()
 def sequence_wires(self,section,block,source,port,ordinal=0):
  for edge in children(section,block.id):
   if section.nodes[edge.target].fields.get('workflow_owner'):continue
   item=self.node_items.get(edge.target);previous=self.node_items.get(source)
   if item and previous:self.add_wire(previous.ports.get(('exec','out',port,ordinal)),item.ports.get(('exec','in','exec',0)),ConnectionRef('sequence',section.id,source,edge.target,block_id=block.id))
   source=edge.target;port='next';ordinal=0
 def add_wire(self,a,b,connection=None):
  if a and b:item=LogicEdgeItem(a,b,connection);self.scene().addItem(item);self.edge_items.append(item)
 def edit(self,label,mutation,rebuild=True,defer_rebuild=False):
  if not self.logic:return False
  try:changed=self.logic.apply_graph_edit(label,mutation)
  except (ProjectError,ValueError,KeyError) as e:self.error.emit(str(e));return False
  if changed:
   if rebuild:
    if defer_rebuild:self.queue_rebuild()
    else:self.rebuild()
   self.document_changed.emit()
  return changed
 def queue_rebuild(self):
  if self._rebuild_queued:return
  self._rebuild_queued=True;self._rebuild_timer.start(0)
 def flush_deferred_rebuild(self):
  self._rebuild_queued=False
  if self.logic:self.rebuild()
 def inline_scalar(self,node_id,key,value):
  self.edit('修改字面量',lambda g:set_scalar_field(g,node_id,key,value),defer_rebuild=True)
 def inline_rename_variable(self,variable_id,name):
  self.edit('重命名变量',lambda g:rename_variable(g,variable_id,name),defer_rebuild=True)
 def inline_change_variable_type(self,variable_id,type_name):
  self.edit('修改变量类型',lambda g:change_variable_type(g,variable_id,type_name),defer_rebuild=True)
 def inline_bind_variable(self,node_id,variable_id):
  if variable_id:self.edit('选择变量',lambda g:bind_variable_node(g,node_id,variable_id),defer_rebuild=True)
 def begin_place(self,key):
  self.cancel_tools()
  if self.layout_mode or not self.logic or not self.logic.can_edit_graph:return
  template=TEMPLATES.get(key);is_function=bool(template and template.form=='function')
  self.pending_template=key;self.ghost=self.scene().addRect(QRectF(0,0,DEFAULT_WIDTH if is_function else 260,DEFAULT_HEIGHT if is_function else 110),QPen(QColor('#72d5ce'),2),QColor(60,110,130,100));self.ghost.setZValue(20);self.ghost.setAcceptedMouseButtons(Qt.NoButton);self.setFocus();self.viewport().setCursor(Qt.CrossCursor)
 def place_node(self,key,pos):
  if self.layout_mode:return None
  template=TEMPLATES.get(key);is_function=bool(template and template.form=='function');sections=self.logic.graph.sections
  section=next((s for s in sections if self._section_rects[s.id].contains(pos)),None) or next((s for s in sections if s.id==self.active_section),None) or next((s for s in sections if s.function),None) or (sections[0] if sections else None)
  if not section and not is_function:self.error.emit('请先放置一个函数。');return None
  origin=next((i.origin for i in self.node_items.values() if section and i.section.id==section.id),QPointF());result=[]
  def mutate(graph):
   existing=resolve_layouts(graph)
   auto_attach=key in {'global_variable','type','struct_type','enum_type','extern','call_conv'}
   identity=add_node(graph,section.id if section else None,key,0 if is_function else pos.x()-origin.x(),0 if is_function else pos.y()-origin.y(),attach=auto_attach);result.append(identity)
   if is_function:place_new_section(graph,identity,pos.x(),pos.y(),existing)
  if self.edit('放置节点',mutate) and result:self.select_node(result[0],center=not is_function);return result[0]
 def set_layout_mode(self,enabled):
  self.cancel_tools();self.layout_mode=bool(enabled)
  for frame in self.frame_items.values():frame.set_layout_mode(self.layout_mode)
  for item in self.node_items.values():item.setEnabled(not self.layout_mode)
  self.setDragMode(QGraphicsView.NoDrag if self.layout_mode else QGraphicsView.RubberBandDrag);self.setFocus();self.layout_mode_changed.emit(self.layout_mode);self.viewport().update()
 def start_frame_drag(self,section_id,handle,pos):
  if not self.layout_mode or not self.logic or not self.logic.can_edit_graph:return
  self.cancel_frame_drag();self.active_section=section_id
  self.frame_drag={'id':section_id,'handle':handle,'start':QPointF(pos),'base':dict(self._layouts),'preview':self._layouts[section_id]}
 def update_frame_drag(self,pos):
  if not self.frame_drag:return
  import copy
  drag=self.frame_drag;old=drag['base'][drag['id']];delta=pos-drag['start'];handle=drag['handle']
  if handle=='move':requested=old.translated(delta.x(),delta.y())
  else:
   left=old.x+delta.x() if 'w' in handle else old.x;right=old.right+delta.x() if 'e' in handle else old.right
   top=old.y+delta.y() if 'n' in handle else old.y;bottom=old.bottom+delta.y() if 's' in handle else old.bottom
   if right-left<MIN_WIDTH:
    if 'w' in handle:left=right-MIN_WIDTH
    else:right=left+MIN_WIDTH
   if bottom-top<MIN_HEIGHT:
    if 'n' in handle:top=bottom-MIN_HEIGHT
    else:bottom=top+MIN_HEIGHT
   requested=Geometry(left,top,right-left,bottom-top,old.origin_x,old.origin_y)
  command=move_section if handle=='move' else resize_section
  # Preview constraints only; graph/history are committed once on mouse release.
  preview_graph=copy.copy(self.logic.graph);preview_graph.sections=[copy.copy(s) for s in self.logic.graph.sections]
  for section in preview_graph.sections:section.fields=dict(section.fields)
  result=command(preview_graph,drag['id'],requested,drag['base']);drag['preview']=result;self.preview_frame(drag['id'],result)
 def preview_frame(self,sid,geometry):
  frame=self.frame_items.get(sid)
  if not frame:return
  frame.set_geometry(geometry);self._section_rects[sid]=QRectF(geometry.x,geometry.y,geometry.width,geometry.height)
  origin=QPointF(geometry.x+geometry.origin_x,geometry.y+geometry.origin_y);self.rebuilding=True
  for item in self.node_items.values():
   if item.section.id==sid:item.origin=origin;item.setPos(origin+QPointF(item.node.x,item.node.y))
  self.rebuilding=False;self.refresh_edges();self.viewport().update()
 def finish_frame_drag(self):
  if not self.frame_drag:return
  drag=self.frame_drag;self.frame_drag=None;sid=drag['id'];result=drag['preview'];old=drag['base'][sid]
  if result==old:return
  command=move_section if drag['handle']=='move' else resize_section
  changed=self.edit('移动函数分区' if drag['handle']=='move' else '调整函数分区大小',lambda g:command(g,sid,result,drag['base']),rebuild=False)
  self._layouts=resolve_layouts(self.logic.graph)
  for section_id,geometry in self._layouts.items():self.preview_frame(section_id,geometry)
  self.setSceneRect(self.sceneRect().united(self.scene().itemsBoundingRect().adjusted(-1500,-1500,1500,1500)))
 def cancel_frame_drag(self):
  if not self.frame_drag:return
  drag=self.frame_drag;self.frame_drag=None
  for sid,geometry in drag['base'].items():self.preview_frame(sid,geometry)
 def start_wire(self,port):
  self.cancel_tools();self.wire_start=port;self.preview_wire=QGraphicsPathItem();self.preview_wire.setPen(QPen(color(port.pin.kind,port.pin.type_name,self),2));self.preview_wire.setZValue(10);self.scene().addItem(self.preview_wire)
 def update_wire(self,pos):
  if self.wire_start and self.preview_wire:
   path=QPainterPath(self.wire_start.scenePos());path.lineTo(pos);self.preview_wire.setPath(path)
 def finish_wire(self,pos):
  start=self.wire_start;end=next((i for i in self.scene().items(pos) if isinstance(i,LogicPortItem) and i is not start),None)
  if not start or not end:self.cancel_tools();return
  a,b=start.pin,end.pin;self.cancel_tools()
  self.connect_ports(a,b)
 def connect_ports(self,a,b):
  if self.layout_mode or not self.logic or not self.logic.can_edit_graph:return False
  if a.direction=='in':a,b=b,a
  if a.direction!='out' or b.direction!='in' or a.kind!=b.kind:self.error.emit('请将同类输出引脚连接到输入引脚。');return False
  if a.kind=='data':return self.edit('连接数据',lambda g:connect_data(g,a.owner,b.owner,b.role,b.ordinal))
  return self.edit('连接执行',lambda g:connect_exec(g,a.owner,a.role,b.owner))
 def cancel_tools(self):
  self.cancel_frame_drag()
  for item in [self.ghost,self.preview_wire]:
   if item and item.scene():self.scene().removeItem(item)
  self.pending_template=None;self.ghost=None;self.preview_wire=None;self.wire_start=None;self.viewport().unsetCursor()
 def refresh_edges(self):
  for edge in self.edge_items:edge.refresh()
 def selected_nodes(self):return [nid for nid,item in self.node_items.items() if item.isSelected()]
 def _selection(self):
  if not self.rebuilding:self.selection_changed.emit(self.selected_nodes())
 def select_node(self,nid,center=True):
  self.scene().clearSelection();item=self.node_items.get(nid)
  if item:
   item.setSelected(True);self.active_section=item.section.id
   if center:self.centerOn(item)
 def fit_all(self):
  if self.node_items:
   bounds=self.scene().itemsBoundingRect().adjusted(-40,-40,40,40)
   self.fitInView(bounds,Qt.KeepAspectRatio)
   if self.transform().m11()<self.MIN_READABLE_ZOOM:
    self.setTransform(QTransform.fromScale(self.MIN_READABLE_ZOOM,self.MIN_READABLE_ZOOM));self.centerOn(bounds.center())
  ensure_pan_space(self)
  self.zoom_changed.emit()
 def zoom_by(self,factor):
  current=self.transform().m11()
  if current<=0:return
  target=max(.08,min(2.6,current*factor))
  if abs(target-current)<.0001:return
  ensure_pan_space(self,zoom_factor=target/current)
  self.scale(target/current,target/current);self.zoom_changed.emit()
 def focus_section(self,nid):
  self.active_section=nid
  if nid in self._section_rects:
   self.fitInView(self._section_rects[nid].adjusted(-30,-30,30,30),Qt.KeepAspectRatio)
   if self.transform().m11()<.55:
    self.setTransform(QTransform.fromScale(.7,.7));item=self.node_items.get(nid)
    if item:self.centerOn(item.scenePos()+QPointF(200,140))
   ensure_pan_space(self)
   self.zoom_changed.emit()
 def resizeEvent(self,event):
  super().resizeEvent(event);ensure_pan_space(self)
 def event(self,e):
  if e.type()==QEvent.ShortcutOverride and (e.key() in {Qt.Key_Escape,Qt.Key_Delete,Qt.Key_Backspace} or e.matches(QKeySequence.Copy) or e.matches(QKeySequence.Paste)):
   e.accept();return True
  return super().event(e)
 def keyPressEvent(self,e):
  if e.key()==Qt.Key_Escape:
   self.cancel_tools()
   if self.layout_mode:self.set_layout_mode(False)
   e.accept();return
  if self.layout_mode and (e.key() in {Qt.Key_Delete,Qt.Key_Backspace} or e.matches(QKeySequence.Copy) or e.matches(QKeySequence.Paste)):e.accept();return
  if e.key() in {Qt.Key_Delete,Qt.Key_Backspace}:
   ids=self.selected_nodes();wires=[item for item in self.edge_items if item.isSelected()]
   if wires or ids:
    def remove(g):
     for wire in wires:
      if wire.connection:disconnect_connection(g,wire.connection)
      elif wire.source.pin.kind=='data':disconnect_data(g,wire.source.pin.owner,wire.target.pin.owner,wire.target.pin.role,wire.target.pin.ordinal)
     if ids:delete_nodes(g,ids)
    self.edit('删除所选',remove)
   e.accept();return
  if e.matches(QKeySequence.Copy):
   import copy
   self.clipboard=(copy.deepcopy(self.logic.graph),self.selected_nodes());e.accept();return
  if e.matches(QKeySequence.Paste):
   if self.clipboard:
    snapshot,ids=self.clipboard
    def paste(g):
     from ..logic_authoring import paste_nodes
     paste_nodes(g,snapshot,ids)
    self.edit('粘贴节点',paste)
   e.accept();return
  if e.matches(QKeySequence.Undo):
   if self.logic.undo():self.rebuild();self.document_changed.emit()
   e.accept();return
  if e.matches(QKeySequence.Redo):
   if self.logic.redo():self.rebuild();self.document_changed.emit()
   e.accept();return
  super().keyPressEvent(e)
 def mousePressEvent(self,e):
  if e.button()==Qt.RightButton and (self.pending_template or self.wire_start):self.cancel_tools();e.accept();return
  if e.button()==Qt.MiddleButton:self.panning=True;self.pan_start=e.position();e.accept();return
  if e.button()==Qt.LeftButton and self.pending_template:
   key=self.pending_template;pos=self.mapToScene(e.position().toPoint());self.cancel_tools();self.place_node(key,pos);e.accept();return
  super().mousePressEvent(e)
 def contextMenuEvent(self,e):
  if self.layout_mode:e.accept();return
  menu=QMenu(self)
  for template in library_templates():menu.addAction(template.category+' / '+template.title,lambda key=template.key:self.begin_place(key))
  menu.exec(e.globalPos())
 def mouseMoveEvent(self,e):
  pos=self.mapToScene(e.position().toPoint())
  if self.ghost:
   template=TEMPLATES.get(self.pending_template)
   if template and template.form=='function':
    preview=nearby(Geometry(pos.x(),pos.y(),DEFAULT_WIDTH,DEFAULT_HEIGHT),self._layouts.values());self.ghost.setPos(preview.x,preview.y)
   else:self.ghost.setPos(pos)
  if self.wire_start:self.update_wire(pos)
  if self.panning:
   delta=e.position()-self.pan_start;self.pan_start=e.position();pan_canvas(self,delta);e.accept();return
  super().mouseMoveEvent(e)
 def mouseReleaseEvent(self,e):
  if e.button()==Qt.MiddleButton:self.panning=False;e.accept();return
  super().mouseReleaseEvent(e)
 def wheelEvent(self,e):
  delta=e.angleDelta().y();current=self.transform().m11()
  if delta==0 or current<=0:e.accept();return
  # fitInView may produce a scale outside the manual range. Always allow
  # movement back towards that range instead of trapping an overview there.
  if delta>0:
   if current>=2.6:e.accept();return
   target=min(2.6,current*1.15)
  else:
   if current<=.08:e.accept();return
   target=max(.08,current/1.15)
  factor=target/current;ensure_pan_space(self,zoom_factor=factor)
  before=self.mapToScene(e.position().toPoint())
  self.scale(factor,factor);after=self.mapToScene(e.position().toPoint())
  self.translate((after-before).x(),(after-before).y());self.zoom_changed.emit();e.accept()
 def drawBackground(self,p,rect):
  p.save();p.setRenderHint(QPainter.Antialiasing,False)
  p.fillRect(rect,theme_color('#141d29',self))
  p.restore()
