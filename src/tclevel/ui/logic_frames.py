"""Function-frame title dragging and eight resize handles for layout mode."""
from PySide6.QtCore import Qt,QPointF,QRectF
from PySide6.QtGui import QColor,QPen,QFont
from PySide6.QtWidgets import QGraphicsObject,QGraphicsItem
from .theme import theme_color

class FrameHandle(QGraphicsObject):
 def __init__(self,frame,edge):
  super().__init__(frame);self.edge=edge;self.frame=frame;self.setZValue(2);self.setFlag(QGraphicsItem.ItemIgnoresTransformations);self.setAcceptedMouseButtons(Qt.LeftButton)
  self.setCursor({'n':Qt.SizeVerCursor,'s':Qt.SizeVerCursor,'e':Qt.SizeHorCursor,'w':Qt.SizeHorCursor,'nw':Qt.SizeFDiagCursor,'se':Qt.SizeFDiagCursor,'ne':Qt.SizeBDiagCursor,'sw':Qt.SizeBDiagCursor}[edge])
 def boundingRect(self):return QRectF(-7,-7,14,14)
 def paint(self,p,option,widget=None):p.setPen(QPen(QColor('#bceef2'),1));p.setBrush(QColor('#387b91'));p.drawRect(QRectF(-4,-4,8,8))
 def mousePressEvent(self,e):self.frame.canvas.start_frame_drag(self.frame.section.id,self.edge,e.scenePos());e.accept()
 def mouseMoveEvent(self,e):self.frame.canvas.update_frame_drag(e.scenePos());e.accept()
 def mouseReleaseEvent(self,e):self.frame.canvas.finish_frame_drag();e.accept()

class FunctionFrameItem(QGraphicsObject):
 def __init__(self,section,geometry,canvas):
  super().__init__();self.section=section;self.canvas=canvas;self.geometry=geometry;self.handles={edge:FrameHandle(self,edge) for edge in ['nw','n','ne','e','se','s','sw','w']};self.set_geometry(geometry);self.set_layout_mode(canvas.layout_mode)
 def boundingRect(self):return QRectF(-2,-2,self.geometry.width+4,self.geometry.height+4)
 def set_geometry(self,g):
  self.prepareGeometryChange();self.geometry=g;self.setPos(g.x,g.y);w,h=g.width,g.height
  for edge,pos in {'nw':(0,0),'n':(w/2,0),'ne':(w,0),'e':(w,h/2),'se':(w,h),'s':(w/2,h),'sw':(0,h),'w':(0,h/2)}.items():self.handles[edge].setPos(*pos)
  self.update()
 def set_layout_mode(self,enabled):
  self.setZValue(9 if enabled else 0);self.setAcceptedMouseButtons(Qt.LeftButton if enabled else Qt.NoButton);self.setCursor(Qt.SizeAllCursor if enabled else Qt.ArrowCursor)
  for handle in self.handles.values():handle.setVisible(enabled)
  self.update()
 def paint(self,p,option,widget=None):
  mode=self.canvas.layout_mode;w,h=self.geometry.width,self.geometry.height;p.setBrush(QColor(34,69,83,35) if mode else theme_color('#172331',self.canvas));p.setPen(QPen(QColor('#65c8d8' if mode else '#30465b'),2 if mode else 1.5));p.drawRoundedRect(QRectF(0,0,w,h),10,10)
  p.setPen(Qt.NoPen);p.setBrush(theme_color('#284958' if mode else '#223447',self.canvas));p.drawRoundedRect(QRectF(1,1,w-2,42),9,9);p.setPen(theme_color('#e0edf5',self.canvas));p.setFont(QFont('Microsoft YaHei UI',11,QFont.DemiBold));p.drawText(QRectF(16,8,w-32,28),Qt.AlignLeft|Qt.AlignVCenter,self.section.title+(' · 拖动标题移动分区' if mode else ''))
  if mode:
   p.setFont(QFont('Microsoft YaHei UI',9));p.setPen(QColor('#85c5d5'));p.drawText(QRectF(12,h-30,w-24,22),Qt.AlignRight|Qt.AlignVCenter,f'{w:.0f} × {h:.0f}')
 def mousePressEvent(self,e):
  if not self.canvas.layout_mode:e.ignore();return
  if e.pos().y()>44:e.accept();return
  self.canvas.start_frame_drag(self.section.id,'move',e.scenePos());e.accept()
 def mouseMoveEvent(self,e):self.canvas.update_frame_drag(e.scenePos());e.accept()
 def mouseReleaseEvent(self,e):self.canvas.finish_frame_drag();e.accept()
