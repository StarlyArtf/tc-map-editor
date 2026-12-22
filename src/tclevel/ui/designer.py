import copy
import uuid
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,
    QSplitter,QGraphicsScene,QGraphicsView,QGraphicsObject,QGraphicsItem,QListWidget,
    QFormLayout,QLineEdit,QSpinBox,QCheckBox,QTableWidget,QTableWidgetItem,QTabWidget,QFileDialog)
from .script import CodeEditor
from .theme import ACCENT, MUTED, GOLD, icon


class WidgetItem(QGraphicsObject):
    def __init__(self,data,designer):
        super().__init__();self.data=data;self.designer=designer
        self.setFlags(QGraphicsItem.ItemIsMovable|QGraphicsItem.ItemIsSelectable|QGraphicsItem.ItemSendsGeometryChanges)
        self.setPos(data.get('x',0),data.get('y',0))
        self.old=(self.x(),self.y())

    def boundingRect(self):
        d=self.data
        if d['kind']=='table':return QRectF(-6,-6,680,38*len(d.get('rows',[]))+14)
        if d['kind']=='image':return QRectF(-6,-6,172,112)
        return QRectF(-6,-6,max(210,len(d.get('text',d.get('default_text','说明')))*d.get('size',22)*.6),48)

    def paint(self,p,option,widget=None):
        d=self.data;p.setRenderHint(QPainter.Antialiasing)
        if d.get('hidden'):p.setOpacity(.35)
        size=d.get('size',22)
        p.setFont(QFont('Microsoft YaHei UI',max(9,round(size*.7))))
        p.setPen(QColor('#e2e6e8'))
        if d['kind']=='table':
            for row,values in enumerate(d.get('rows',[])):
                for col,value in enumerate(values):
                    p.setPen(QColor(GOLD if col==0 else '#c7d1dc'))
                    p.drawText(QRectF(col*220,row*38,215,32),Qt.AlignVCenter,str(value))
                p.setPen(QPen(QColor('#344151'),1))
                p.drawLine(0,row*38+34,655,row*38+34)
        elif d['kind']=='image':
            pix=QPixmap(d.get('file',''))
            if not pix.isNull():p.drawPixmap(0,0,160,100,pix)
            else:
                p.setBrush(QColor('#2a3747'));p.setPen(QPen(QColor('#5b718a'),1,Qt.DashLine));p.drawRect(0,0,160,100)
                p.setPen(QColor(MUTED));p.setFont(QFont('Microsoft YaHei UI',10))
                p.drawText(QRectF(5,5,150,90),Qt.AlignCenter|Qt.TextWordWrap,'图片占位\n'+d.get('file','选择图片'))
        else:
            p.drawText(QRectF(0,0,self.boundingRect().width(),40),Qt.AlignVCenter,d.get('text',d.get('default_text','汇编说明')))
        if self.isSelected():
            p.setOpacity(1);p.setPen(QPen(QColor(ACCENT),1.2,Qt.DashLine));p.setBrush(Qt.NoBrush);p.drawRect(self.boundingRect())
            p.setFont(QFont('Cascadia Mono',9));p.drawText(QPointF(0,-12),d['id'])

    def mousePressEvent(self,e):self.old=(self.x(),self.y());super().mousePressEvent(e)
    def mouseReleaseEvent(self,e):
        super().mouseReleaseEvent(e)
        if self.old!=(self.x(),self.y()):
            self.data['x'],self.data['y']=round(self.x()),round(self.y())
            self.designer.refresh_source();self.designer.refresh_properties();self.designer.changed.emit()


class DesignView(QGraphicsView):
    def wheelEvent(self,event):
        factor=1.12 if event.angleDelta().y()>0 else 1/1.12
        if .25<self.transform().m11()*factor<3:self.scale(factor,factor)
        event.accept()


class UIDesigner(QWidget):
    changed=Signal()

    def __init__(self,parent=None):
        super().__init__(parent);self.level=None;self.items={};self.current_id=None;self.updating=False
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0)
        bar=QWidget();bar.setObjectName('workspaceHeader');row=QHBoxLayout(bar);row.setContentsMargins(14,9,14,9)
        self.kind=QComboBox();self.kind.addItems(['文本','图片','表格','汇编说明']);row.addWidget(self.kind)
        add=QPushButton('添加控件');add.setIcon(icon('plus'));add.clicked.connect(self.add_widget);row.addWidget(add)
        copy_btn=QPushButton('复制');copy_btn.clicked.connect(self.copy_widget);row.addWidget(copy_btn)
        delete=QPushButton('删除');delete.clicked.connect(self.remove_widget);row.addWidget(delete)
        row.addStretch();sample=QLabel('静态布局 / 示例数据');sample.setObjectName('muted');row.addWidget(sample)
        fit=QPushButton('适合面板');fit.clicked.connect(self.fit);row.addWidget(fit);layout.addWidget(bar)
        splitter=QSplitter();layout.addWidget(splitter,1)
        center=QWidget();cl=QVBoxLayout(center);cl.setContentsMargins(12,12,12,12);cl.setSpacing(8)
        caption=QLabel('底部面板预览     1000 × 320');caption.setObjectName('muted');cl.addWidget(caption)
        self.scene=QGraphicsScene(self);self.scene.setSceneRect(-30,-30,1060,380)
        self.scene.selectionChanged.connect(self.selection_changed)
        self.view=DesignView(self.scene);self.view.setFrameShape(QGraphicsView.NoFrame)
        self.view.setBackgroundBrush(QColor('#141c27'));self.view.setRenderHints(QPainter.Antialiasing|QPainter.TextAntialiasing)
        self.view.setDragMode(QGraphicsView.ScrollHandDrag);cl.addWidget(self.view,3)
        src_label=QLabel('ui.txt    ·    只读生成预览');src_label.setObjectName('section');cl.addWidget(src_label)
        self.source=CodeEditor();self.source.setReadOnly(True);self.source.setMinimumHeight(150);cl.addWidget(self.source,2)
        hint=QLabel('当前预览源码随控件属性更新；完整源码解析与原版坐标校准将在格式层接入。');hint.setObjectName('muted');hint.setWordWrap(True);cl.addWidget(hint)
        splitter.addWidget(center)
        props=QWidget();props.setObjectName('panel');props.setMinimumWidth(245);pl=QVBoxLayout(props);pl.setContentsMargins(14,12,14,12)
        title=QLabel('控件与属性');title.setObjectName('section');pl.addWidget(title)
        self.list=QListWidget();self.list.setMaximumHeight(115);self.list.currentRowChanged.connect(self.list_selected);pl.addWidget(self.list)
        self.form=QFormLayout();self.form.setSpacing(10);pl.addLayout(self.form)
        self.fields={}
        for key,label in [('id','控件 ID'),('text','文字内容'),('file','图片文件'),('size','字号'),('x','位置 X'),('y','位置 Y')]:
            field=QSpinBox() if key in ('size','x','y') else QLineEdit()
            if isinstance(field,QSpinBox):
                field.setRange(1 if key=='size' else -10000,10000);field.valueChanged.connect(lambda value,k=key:self.change_property(k,value))
            else:field.editingFinished.connect(lambda k=key:self.change_property(k,self.fields[k].text()))
            self.fields[key]=field;self.form.addRow(label,field)
        self.hidden=QCheckBox('初始隐藏');self.hidden.toggled.connect(lambda value:self.change_property('hidden',value));pl.addWidget(self.hidden)
        self.pick=QPushButton('选择图片…');self.pick.clicked.connect(self.pick_image);pl.addWidget(self.pick)
        self.cells=QTableWidget();self.cells.setMaximumHeight(185);self.cells.setColumnCount(3);self.cells.setHorizontalHeaderLabels(['列 0','列 1','列 2']);self.cells.cellChanged.connect(self.cell_changed);pl.addWidget(self.cells)
        self.binding=QLabel('选择控件以查看脚本引用。');self.binding.setWordWrap(True);self.binding.setObjectName('muted');pl.addWidget(self.binding);pl.addStretch()
        splitter.addWidget(props);splitter.setSizes([820,280])

    def load_level(self,level):
        self.level=level;self.current_id=None;self.rebuild();self.refresh_source()
        if level.ui:self.select_widget(level.ui[0]['id'])

    def rebuild(self):
        self.updating=True;self.items.clear();self.scene.clear();self.list.clear()
        self.scene.addRect(0,0,1000,320,QPen(QColor('#526075'),1),QColor('#222b36')).setZValue(-10)
        self.scene.addLine(0,220,1000,220,QPen(QColor('#344354'),1)).setZValue(-9)
        for data in self.level.ui:
            item=WidgetItem(data,self);self.scene.addItem(item);self.items[data['id']]=item
            self.list.addItem(f'{data["id"]}   /   {data["kind"]}')
        self.updating=False;self.fit()

    def fit(self):self.view.fitInView(QRectF(-20,-25,1040,370),Qt.KeepAspectRatio)
    def refresh_source(self):
        if self.level:self.source.setPlainText(self.level.ui_source())
    def select_widget(self,identifier):
        self.current_id=identifier
        self.scene.blockSignals(True);self.scene.clearSelection()
        if identifier in self.items:self.items[identifier].setSelected(True)
        self.scene.blockSignals(False)
        self.list.blockSignals(True)
        self.list.setCurrentRow(next((i for i,w in enumerate(self.level.ui) if w['id']==identifier),-1))
        self.list.blockSignals(False);self.refresh_properties()
    def list_selected(self,row):
        if not self.updating and 0<=row<len(self.level.ui):self.select_widget(self.level.ui[row]['id'])
    def selection_changed(self):
        selected=[i for i in self.scene.selectedItems() if isinstance(i,WidgetItem)]
        if selected:self.select_widget(selected[0].data['id'])
    def selected_widget(self):
        if self.level:return next((w for w in self.level.ui if w['id']==self.current_id),None)
    def refresh_properties(self):
        w=self.selected_widget();self.updating=True
        for key,field in self.fields.items():
            field.setEnabled(w is not None and (key not in ('text','file') or (key=='file' and w['kind']=='image') or (key=='text' and w['kind'] in ('text','disassembly_text_description'))))
            if isinstance(field,QSpinBox):field.setValue(w.get(key,22 if key=='size' else 0) if w else 0)
            else:field.setText(str(w.get(key,w.get('default_text','') if key=='text' else '')) if w else '')
        self.hidden.setChecked(bool(w and w.get('hidden')));self.pick.setVisible(bool(w and w['kind']=='image'))
        self.cells.setVisible(bool(w and w['kind']=='table'));self.cells.setRowCount(0)
        if w and w['kind']=='table':
            self.cells.setRowCount(len(w.get('rows',[])))
            for row,values in enumerate(w['rows']):
                for col,value in enumerate(values[:3]):self.cells.setItem(row,col,QTableWidgetItem(str(value)))
            self.cells.resizeColumnsToContents()
        self.binding.setText(f'脚本引用\nui_set_text("{w["id"]}", …)'+ ('\n单元格：'+w['id']+'[0][1]' if w['kind']=='table' else '') if w else '选择控件以查看脚本引用。')
        self.updating=False
    def change_property(self,key,value):
        if self.updating:return
        w=self.selected_widget()
        if not w:return
        if key=='id':
            if not value or any(item is not w and item['id']==value for item in self.level.ui):
                self.refresh_properties();return
            old=w['id'];self.current_id=value;w[key]=value
            self.rebuild();self.select_widget(value)
        else:
            if key=='text' and w['kind']=='disassembly_text_description':key='default_text'
            w[key]=value
            item=self.items[w['id']];item.prepareGeometryChange()
            item.setPos(w.get('x',0),w.get('y',0));item.update()
        self.refresh_source();self.changed.emit()
    def cell_changed(self,row,col):
        if self.updating:return
        w=self.selected_widget()
        if w and w['kind']=='table':
            while len(w['rows'][row])<=col:w['rows'][row].append('')
            w['rows'][row][col]=self.cells.item(row,col).text();self.items[w['id']].update();self.refresh_source();self.changed.emit()
    def add_widget(self):
        if not self.level:return
        kind=['text','image','table','disassembly_text_description'][self.kind.currentIndex()]
        w=dict(id=kind+'_'+uuid.uuid4().hex[:4],kind=kind,x=80,y=80,size=22)
        if kind=='text':w['text']='新的文本'
        elif kind=='image':w['file']='image.png'
        elif kind=='table':w['rows']=[['项目','数值','说明'],['输入','0','']]
        else:w['default_text']='汇编说明';w['width']=600
        self.level.ui.append(w);self.rebuild();self.select_widget(w['id']);self.refresh_source();self.changed.emit()
    def copy_widget(self):
        w=self.selected_widget()
        if w:
            new=copy.deepcopy(w);new['id']+='_'+uuid.uuid4().hex[:4];new['x']+=20;new['y']+=20
            self.level.ui.append(new);self.rebuild();self.select_widget(new['id']);self.refresh_source();self.changed.emit()
    def remove_widget(self):
        w=self.selected_widget()
        if w:
            self.level.ui.remove(w);self.current_id=None;self.rebuild();self.refresh_source();self.refresh_properties();self.changed.emit()
    def pick_image(self):
        name,_=QFileDialog.getOpenFileName(self,'选择预览图片','','图片 (*.png *.jpg *.jpeg *.bmp)')
        if name:self.change_property('file',name);self.refresh_properties()
