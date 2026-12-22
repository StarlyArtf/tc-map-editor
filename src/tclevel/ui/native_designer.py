"""Visual editor for actual ui.txt, using native center-based coordinates."""
from pathlib import Path
import copy
import math
import re
import shutil
from PySide6.QtCore import Qt,QPointF,QRectF,Signal,Slot,QTimer,QEvent
from PySide6.QtGui import QColor,QFont,QImage,QPainter,QPen,QPixmap,QIcon,QShortcut,QKeySequence
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QCheckBox,QSpinBox,QLineEdit,
    QPlainTextEdit,QSplitter,QListWidget,QGraphicsScene,QGraphicsView,QGraphicsObject,QGraphicsItem,QFormLayout,
    QTableWidget,QTableWidgetItem,QFileDialog,QGroupBox,QScrollArea,QColorDialog,QGraphicsRectItem)
from .script import CodeEditor
from .responsive import scrollable_toolbar,toolbar_separator
from .property_controls import ChoiceComboBox,IntegerLineEdit
from .layout_render import UIResources,WidgetRendering
from .theme import theme_color
from .layout_resize import scaled_attributes
from ..ui_layout import UILayoutDocument,ATTRIBUTES
from ..metadata import ParseError,Localized,display_value
from ..project import within,atomic_write


class LayoutView(QGraphicsView):
    def __init__(self,scene,designer):
        super().__init__(scene);self.designer=designer;self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setRenderHints(QPainter.Antialiasing|QPainter.TextAntialiasing|QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setMouseTracking(True);self.placement_release=False
    def event(self,event):
        if event.type()==QEvent.ShortcutOverride and event.key()==Qt.Key_Escape and (self.designer.placement_kind or self.designer.resize_state):
            event.accept();return True
        return super().event(event)
    def wheelEvent(self,event):
        self.designer.cancel_resize()
        factor=1.15 if event.angleDelta().y()>0 else 1/1.15;before=self.mapToScene(event.position().toPoint())
        if .05<self.transform().m11()*factor<5:
            self.scale(factor,factor);after=self.mapToScene(event.position().toPoint());delta=after-before;self.translate(delta.x(),delta.y())
        event.accept()
    def mouseMoveEvent(self,event):
        if self.designer.placement_kind:
            self.designer.move_placement(self.mapToScene(event.position().toPoint()));event.accept();return
        super().mouseMoveEvent(event)
    def mousePressEvent(self,event):
        if event.button()==Qt.RightButton and (self.designer.placement_kind or self.designer.resize_state):
            self.designer.cancel_interactions();event.accept();return
        if event.button()==Qt.LeftButton and self.designer.placement_kind:
            self.placement_release=True;self.designer.place_widget(self.mapToScene(event.position().toPoint()));event.accept();return
        super().mousePressEvent(event)
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.LeftButton and self.placement_release:
            self.placement_release=False;event.accept();return
        super().mouseReleaseEvent(event)
    def keyPressEvent(self,event):
        if event.key()==Qt.Key_Escape:self.designer.cancel_interactions();event.accept()
        elif event.key()==Qt.Key_Delete:
            if self.designer.placement_kind:self.designer.cancel_placement()
            elif not event.isAutoRepeat():self.designer.remove_widget()
            event.accept()
        elif event.modifiers()&Qt.ControlModifier and event.key()==Qt.Key_Z:self.designer.undo();event.accept()
        elif event.modifiers()&Qt.ControlModifier and event.key()==Qt.Key_Y:self.designer.redo();event.accept()
        else:super().keyPressEvent(event)
    def focusOutEvent(self,event):self.placement_release=False;self.designer.cancel_interactions();super().focusOutEvent(event)
    def hideEvent(self,event):self.placement_release=False;self.designer.cancel_interactions();super().hideEvent(event)
    def drawBackground(self,p,rect):
        p.save();p.setRenderHint(QPainter.Antialiasing,False)
        p.fillRect(rect,theme_color('#141d29',self));step=20*max(1,math.ceil(7/(20*max(.01,self.transform().m11()))));p.setPen(QPen(theme_color('#334152',self),0))
        x=math.floor(rect.left()/step)*step
        while x<rect.right():
            y=math.floor(rect.top()/step)*step
            while y<rect.bottom():p.drawPoint(QPointF(x,y));y+=step
            x+=step
        p.restore()


def rect_corner(rect,key):
    return {'tl':rect.topLeft,'tr':rect.topRight,'bl':rect.bottomLeft,'br':rect.bottomRight}[key]()


class ResizeHandle(QGraphicsRectItem):
    def __init__(self,parent,key,enabled=True):
        super().__init__(-4,-4,8,8,parent);self.key=key;self.designer=parent.designer
        self.setPos(rect_corner(parent.content_rect,key));self.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        self.setBrush(QColor('#d8f4f7' if enabled else '#718095'));self.setPen(QPen(QColor('#408d9f'),1));self.setZValue(100)
        self.setEnabled(enabled);self.setVisible(False);self.setAcceptedMouseButtons(Qt.LeftButton)
        self.setCursor(Qt.SizeFDiagCursor if key in {'tl','br'} else Qt.SizeBDiagCursor)
        self.setToolTip('拖动：保持比例调整大小' if enabled else '请先导入有效图片，再调整大小。')
    def mousePressEvent(self,event):
        self.designer.begin_resize(self.parentItem().uid,self.key,event.scenePos());event.accept()
    def mouseMoveEvent(self,event):self.designer.preview_resize(event.scenePos());event.accept()
    def mouseReleaseEvent(self,event):
        self.designer.preview_resize(event.scenePos());event.accept();self.designer.finish_resize()


class LayoutItem(QGraphicsObject):
    def __init__(self,widget,designer,preview=False):
        super().__init__();self.uid=widget.uid;self.designer=designer;self.hidden=bool(widget.get('hidden',False));self.known=widget.known
        self.preview=preview;self.supports_x='x' in ATTRIBUTES.get(widget.kind,set())
        text_preview=designer.workspace.views.get('ui_preview_text',{}).get(designer.level.id,{}).get(widget.export_id or widget.uid) if designer.workspace and not preview else None
        self.rendering=WidgetRendering(widget,designer.resources,text_preview);self.content_rect=self.rendering.rect;self.handles={};self.base_z=0
        self.setPos(widget.get('x',0),widget.get('y',0));self.start=QPointF(self.pos())
        if preview:self.setAcceptedMouseButtons(Qt.NoButton);self.setOpacity(.5)
        else:
            self.setFlags(QGraphicsItem.ItemIsSelectable|QGraphicsItem.ItemSendsGeometryChanges)
            self.setFlag(QGraphicsItem.ItemIsMovable,widget.known)
            if widget.known and not self.content_rect.isEmpty():
                self.handles={key:ResizeHandle(self,key,not self.rendering.missing) for key in ('tl','tr','bl','br')}
        self.setToolTip(f'{widget.kind} · {widget.export_id or "无导出 id"}\n原版坐标 ({widget.get("x",0)}, {widget.get("y",0)})'+('\n初始隐藏，设计器以半透明显示。' if self.hidden else '')+('\n图片缺失；此框仅为占位。' if self.rendering.missing else ''))
    def boundingRect(self):return self.content_rect.adjusted(-6,-24,6,6)
    def paint(self,p,option,widget=None):
        p.setRenderHint(QPainter.Antialiasing)
        if self.hidden:p.setOpacity(.3)
        if not self.known or self.rendering.missing:
            p.setBrush(QColor('#29394c'));p.setPen(QPen(QColor('#a58869'),1,Qt.DashLine));p.drawRect(self.content_rect)
            p.setFont(QFont('Microsoft YaHei UI',12));p.setPen(QColor('#d2bb9f'));p.drawText(self.content_rect,Qt.AlignCenter|Qt.TextWordWrap,'缺失图片（占位）' if self.rendering.missing else '未知控件（原文保留）')
        else:self.rendering.paint(p)
        if self.isSelected():
            p.setOpacity(1);p.setPen(QPen(QColor('#67c5da'),1,Qt.DashLine));p.setBrush(Qt.NoBrush);p.drawRect(self.content_rect)
            p.setFont(QFont('Consolas',12));p.drawText(QPointF(self.content_rect.left(),self.content_rect.top()-7),self.designer.layout_document.widget(self.uid).export_id or self.uid)
    def itemChange(self,change,value):
        if change==QGraphicsItem.ItemSelectedHasChanged:
            if value:self.base_z=self.zValue();self.setZValue(1000+self.base_z)
            else:self.setZValue(self.base_z)
            for handle in self.handles.values():handle.setVisible(bool(value))
        if change==QGraphicsItem.ItemPositionChange and not self.designer.rebuilding:
            if not self.supports_x:value.setX(0)
            if self.designer.snap.isChecked():
                step=self.designer.grid_step.value();value=QPointF(round(value.x()/step)*step,round(value.y()/step)*step)
        return super().itemChange(change,value)
    def mousePressEvent(self,event):self.start=QPointF(self.pos());super().mousePressEvent(event)
    def mouseReleaseEvent(self,event):
        super().mouseReleaseEvent(event)
        if self.pos()!=self.start:self.designer.move_widget(self.uid,round(self.x()),round(self.y()))


class NativeUIDesigner(QWidget):
    changed=Signal();diagnostic=Signal(str,int);resource_added=Signal()
    def __init__(self,parent=None):
        super().__init__(parent);self.level=None;self.workspace=None;self.layout_document=UILayoutDocument.parse('');self.resources=None
        self.source_error=None;self.items={};self.current_uid=None;self.updating=False;self.rebuilding=False;self.pending_change=None;self.needs_fit=True
        self.valid_layouts={}
        self.focus_presentation=False;self.source_sizes=[560,140]
        self.placement_kind=None;self.placement_ghost=None;self.resize_state=None;self.library_buttons={}
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(6)
        bar=QWidget();bar.setObjectName('workspaceHeader');row=QHBoxLayout(bar)
        row.addWidget(QLabel('控件库'))
        for title,kind in [('文本','text'),('图片','image'),('表格','table'),('汇编说明','disassembly_text_description')]:
            tile=QPushButton(title);tile.setCheckable(True);tile.setToolTip('点击后在画布选择放置位置；Esc / 右键取消。')
            tile.setStyleSheet('QPushButton:checked { background:#356577; border-color:#63bdd3; }')
            tile.clicked.connect(lambda checked=False,k=kind:self.toggle_placement(k));row.addWidget(tile);self.library_buttons[kind]=tile
        row.addWidget(toolbar_separator())
        for title,slot in [('复制',self.copy_widget),('撤销',self.undo),('重做',self.redo)]:
            button=QPushButton(title);button.clicked.connect(slot);row.addWidget(button)
        row.addWidget(toolbar_separator());row.addStretch();self.snap=QCheckBox('吸附');self.snap.setChecked(True);row.addWidget(self.snap);self.grid_step=QSpinBox();self.grid_step.setRange(1,64);self.grid_step.setValue(1);self.grid_step.setFixedWidth(60);row.addWidget(self.grid_step);layout.addWidget(scrollable_toolbar(bar))
        self.error_label=QLabel('');self.error_label.setWordWrap(True);self.error_label.setStyleSheet('color:#e3bb7a;padding:0 14px');layout.addWidget(self.error_label)
        split=QSplitter();self.main_split=split;layout.addWidget(split,1)
        center=QWidget();box=QVBoxLayout(center);box.setContentsMargins(12,0,12,8)
        controls=QHBoxLayout();self.resolution=ChoiceComboBox();self.resolution.setObjectName('kindSelector')
        for width,height in [(1200,800),(1280,720),(1920,1080),(2560,1440),(2560,1600)]:self.resolution.addItem(f'{width} × {height}',(width,height))
        self.resolution.currentIndexChanged.connect(self.change_profile);controls.addWidget(self.resolution)
        self.panel_height=ChoiceComboBox();self.panel_height.setObjectName('kindSelector')
        for title,height in [('普通面板 · 300',300),('扩展面板 · 465',465),('开发面板 · 550',550)]:self.panel_height.addItem(title,height)
        self.panel_height.currentIndexChanged.connect(self.change_profile);controls.addWidget(self.panel_height)
        self.language=ChoiceComboBox();self.language.setObjectName('kindSelector');self.language.addItems(['English','简体中文','繁體中文','日本語']);self.language.setToolTip('选择原版字体。文本使用 ui.txt 原文，未应用翻译表。');self.language.currentIndexChanged.connect(self.change_profile);controls.addWidget(self.language)
        controls.addStretch()
        for title,slot in [('适合面板',self.fit),('游戏像素比例',self.game_pixels)]:
            button=QPushButton(title);button.clicked.connect(slot);controls.addWidget(button)
        self.source_toggle=QCheckBox('显示源码');self.source_toggle.setToolTip('显示 ui.txt，并拖动分隔线调整预览与源码高度')
        box.addWidget(scrollable_toolbar(controls));self.caption=QLabel('原版坐标 · 原文静态布局');self.caption.setWordWrap(True)
        caption_row=QHBoxLayout();caption_row.addWidget(self.source_toggle);caption_row.addWidget(self.caption,1);box.addLayout(caption_row)
        self.editor_splitter=QSplitter(Qt.Vertical);box.addWidget(self.editor_splitter,1)
        self.scene=QGraphicsScene(self);self.scene.selectionChanged.connect(self.selection_changed);self.view=LayoutView(self.scene,self);self.editor_splitter.addWidget(self.view)
        self.source_panel=QWidget();source_box=QVBoxLayout(self.source_panel);source_box.setContentsMargins(0,0,0,0)
        self.source_label=QLabel('ui.txt · 可直接编辑，修改同步到当前关卡缓冲');self.source_label.setObjectName('section');source_box.addWidget(self.source_label)
        self.source_editor=CodeEditor();self.source_editor.textChanged.connect(self.source_changed);source_box.addWidget(self.source_editor,1)
        self.editor_splitter.addWidget(self.source_panel);self.editor_splitter.setStretchFactor(0,4);self.editor_splitter.setStretchFactor(1,1);self.source_panel.hide()
        self.source_toggle.toggled.connect(self.update_source_visibility);self.editor_splitter.splitterMoved.connect(self.capture_editor_sizes)
        hint=QLabel('点击控件库后移动鼠标、左键放置，Esc / 右键取消。选中后拖动四角等比缩放，Del 删除。原点位于底部面板中心；滚轮缩放、拖动空白平移。隐藏控件以半透明显示，运行时脚本可能改变显示。');hint.setWordWrap(True);hint.setObjectName('muted');box.addWidget(hint);split.addWidget(center)
        scroll=QScrollArea();self.property_scroll=scroll;scroll.setWidgetResizable(True);scroll.setMinimumWidth(285);scroll.setMaximumWidth(440);body=QWidget();props=QVBoxLayout(body)
        self.widgets=QListWidget();self.widgets.setMaximumHeight(155);self.widgets.currentRowChanged.connect(self.list_selected);props.addWidget(self.widgets)
        self.list_delete=QShortcut(QKeySequence(Qt.Key_Delete),self.widgets);self.list_delete.setContext(Qt.WidgetWithChildrenShortcut);self.list_delete.setAutoRepeat(False);self.list_delete.activated.connect(self.remove_widget)
        self.selection_hint=QLabel('尚未选择控件\n请从上方控件库添加一个控件，或在画布中选择现有控件。')
        self.selection_hint.setObjectName('emptyState');self.selection_hint.setWordWrap(True);self.selection_hint.setAlignment(Qt.AlignCenter);props.addWidget(self.selection_hint)
        self.form_body=QWidget();form=QFormLayout(self.form_body);self.fields={}
        for key,title in [('id','脚本 id'),('x','位置 X'),('y','位置 Y'),('size','字号'),('spacing_x','列间距'),('spacing_y','行间距'),('width','文本宽度'),('color','颜色'),('file','图片路径')]:
            if key in {'x','y','spacing_x','spacing_y'}:field=IntegerLineEdit(-100000,100000,title)
            elif key in {'size','width'}:field=IntegerLineEdit(1,100000,title)
            else:field=QLineEdit()
            if isinstance(field,IntegerLineEdit):field.editingFinished.connect(lambda k=key,f=field:self.apply_integer_property(k,f))
            else:field.editingFinished.connect(lambda k=key:self.update_property(k,self.fields[k].text()))
            self.fields[key]=field
            if key in {'color','file'}:
                container=QWidget();row=QHBoxLayout(container);row.setContentsMargins(0,0,0,0);row.setSpacing(6);row.addWidget(field,1)
                if key=='color':
                    self.pick_color=QPushButton('调色盘…');self.pick_color.clicked.connect(self.choose_color);row.addWidget(self.pick_color)
                else:
                    self.pick_image=QPushButton('导入图片资源…');self.pick_image.clicked.connect(self.choose_image);row.addWidget(self.pick_image)
                form.addRow(title,container)
            else:form.addRow(title,field)
        self.localization_id=QLineEdit();self.localization_id.setReadOnly(True);form.addRow('本地化 ID',self.localization_id)
        self.text=QPlainTextEdit();self.text.setMaximumHeight(110);self.text.textChanged.connect(lambda:self.update_property('default_text' if self.selected_widget() and self.selected_widget().kind=='disassembly_text_description' else 'text',self.text.toPlainText()));form.addRow('文本内容',self.text)
        self.font=ChoiceComboBox();self.font.setObjectName('kindSelector');self.font.addItems(['normal','bold']);self.font.currentTextChanged.connect(lambda value:self.update_property('font',value));form.addRow('字体样式',self.font)
        self.horizontal=ChoiceComboBox();self.horizontal.setObjectName('kindSelector');self.horizontal.addItems(['left','center','right']);self.horizontal.currentTextChanged.connect(lambda value:self.update_property('h_align',value));form.addRow('水平定位',self.horizontal)
        self.vertical=ChoiceComboBox();self.vertical.setObjectName('kindSelector');self.vertical.addItems(['top','middle','bottom']);self.vertical.currentTextChanged.connect(lambda value:self.update_property('v_align',value));form.addRow('垂直定位',self.vertical)
        self.hidden=QCheckBox('初始隐藏');self.hidden.toggled.connect(lambda value:self.update_property('hidden',value));form.addRow(self.hidden)
        self.full_history=QCheckBox('记录完整历史');self.full_history.toggled.connect(lambda value:self.update_property('full_history',value));form.addRow(self.full_history)
        props.addWidget(self.form_body)
        self.binding=QLabel('');self.binding.setWordWrap(True);props.addWidget(self.binding)
        self.cells=QTableWidget();self.cells.setMaximumHeight(210);self.cells.cellChanged.connect(self.cell_changed);props.addWidget(self.cells)
        self.cells.currentCellChanged.connect(self.refresh_cell_localization_id)
        cell_buttons=QHBoxLayout()
        for title,slot in [('加行',self.add_row),('删行',self.remove_row),('加列',self.add_column),('删列',self.remove_column)]:
            button=QPushButton(title)
            if title in {'删行','删列'}:button.setProperty('actionRole','danger')
            button.clicked.connect(slot);cell_buttons.addWidget(button)
        self.cell_button_widget=QWidget();self.cell_button_widget.setLayout(cell_buttons);props.addWidget(self.cell_button_widget)
        self.impact_label=QLabel('');self.impact_label.setWordWrap(True);self.impact_label.setStyleSheet('color:#e3bb7a');props.addWidget(self.impact_label)
        self.apply_pending=QPushButton('确认修改，保留脚本供手动修正');self.apply_pending.clicked.connect(self.apply_pending_change);props.addWidget(self.apply_pending)
        self.cancel_pending=QPushButton('取消这次修改');self.cancel_pending.clicked.connect(self.cancel_pending_change);props.addWidget(self.cancel_pending)
        props.addStretch();scroll.setWidget(body);split.addWidget(scroll);split.setSizes([900,330]);self._pending_buttons(False)
    def _pending_buttons(self,visible):self.apply_pending.setVisible(visible);self.cancel_pending.setVisible(visible)
    def load_document(self,level,workspace=None):
        self.cancel_interactions()
        self.capture_view()
        if workspace is not None and workspace is not self.workspace:self.valid_layouts={}
        if workspace is not None and workspace is not self.workspace:
            self.workspace=workspace;editor_view=workspace.views.get('ui_editor',{})
            self.source_sizes=editor_view.get('sizes',[560,140]);self.source_toggle.blockSignals(True);self.source_toggle.setChecked(editor_view.get('source_visible',False));self.source_toggle.blockSignals(False)
        changed_level=self.level is not level;self.level=level;self.current_uid=None;self.pending_change=None;self._pending_buttons(False)
        self.update_source_visibility(persist=False,capture=False)
        self.setEnabled(level is not None)
        if level is None:
            self.updating=True;self.source_editor.clear();self.scene.clear();self.items={};self.widgets.clear()
            self.layout_document=UILayoutDocument.parse('');self.resources=None;self.error_label.clear();self.impact_label.clear();self.caption.setText('请选择关卡。');self.updating=False
            return
        if changed_level:self.layout_document=self.valid_layouts.get(level.id,UILayoutDocument.parse(''))
        self.updating=True
        profile=self.workspace.views.get('ui_profile',{}) if self.workspace else {}
        index=self.resolution.findData(profile.get('resolution',(1200,800)))
        if index>=0:self.resolution.setCurrentIndex(index)
        self.language.setCurrentText(profile.get('language','English'));index=self.panel_height.findData(profile.get('height',300))
        if index>=0:self.panel_height.setCurrentIndex(index)
        self.updating=False;self.resources=UIResources(level,self.language.currentText())
        self.reload_source();self.needs_fit=True
        stored=self.workspace.views.get('ui_views',{}).get(level.id) if self.workspace else None
        if stored:
            self.view.resetTransform();self.view.scale(stored['scale'],stored['scale']);self.view.centerOn(*stored['center']);self.needs_fit=False
        else:self.fit();self.needs_fit=not self.isVisible()
    def reload_source(self):
        self.cancel_interactions()
        if not self.level:return
        self.updating=True;self.source_editor.replace_preserving_view(self.level.text_document('ui.txt').text);self.updating=False;self._parse_source()
    def _parse_source(self):
        self.cancel_interactions()
        try:
            parsed=UILayoutDocument.parse(self.level.text_document('ui.txt').text)
            identifiers={widget.export_id:widget for widget in parsed.widgets if widget.export_id};impacts=[]
            for old in self.layout_document.widgets:
                following=identifiers.get(old.export_id)
                changed=not following or (old.kind=='table' and [len(row) for row in old.rows]!=[len(row) for row in following.rows])
                if old.export_id and changed:impacts.extend(self.layout_document.reference_impacts(old.export_id,self._scripts()))
            if impacts:self.impact_label.setText('源码变化可能影响以下脚本引用，需手动核对：\n'+'\n'.join(f'{item["file"]}:{item["line"]} · {item["id"]}' for item in impacts))
            self.layout_document=parsed;self.valid_layouts[self.level.id]=parsed;self.source_error=None
            self.error_label.clear();self.view.setInteractive(True);self.form_body.setEnabled(True)
            for tile in self.library_buttons.values():tile.setEnabled(True)
            self.rebuild()
        except ParseError as error:
            self.source_error=error;self.error_label.setText(str(error)+'；画布停留在上次有效布局，已停止可视化写回。');self.view.setInteractive(False);self.form_body.setEnabled(False)
            for tile in self.library_buttons.values():tile.setEnabled(False)
            self.diagnostic.emit(str(error),error.line)
    def source_changed(self):
        if self.updating or not self.level:return
        self.level.apply_ui_text(self.source_editor.toPlainText());self._parse_source();self.changed.emit()
    def change_profile(self,*args):
        if self.updating or not self.level:return
        if self.workspace:self.workspace.views['ui_profile']={'resolution':list(self.resolution.currentData()),'height':self.panel_height.currentData(),'language':self.language.currentText()}
        self.resources=UIResources(self.level,self.language.currentText());self.rebuild();self.fit()
    def profile_scale(self):
        width,height=self.resolution.currentData();return min(width/1920,height/1080)
    def panel_rect(self):
        width,_=self.resolution.currentData();height=self.panel_height.currentData();return QRectF(-width/self.profile_scale()/2,-height/2,width/self.profile_scale(),height)
    def rebuild(self):
        self.cancel_interactions()
        if not self.level or not self.resources:return
        selected=self.current_uid;self.rebuilding=True;self.scene.blockSignals(True);self.widgets.blockSignals(True);self.scene.clear();self.items={};self.widgets.clear()
        panel=self.panel_rect();self.scene.addRect(panel,QPen(QColor('#61758b'),1),QColor('#2b283c')).setZValue(-20)
        self.scene.addLine(panel.left(),0,panel.right(),0,QPen(QColor('#5c6574'),0,Qt.DashLine)).setZValue(-19)
        self.scene.addLine(0,panel.top(),0,panel.bottom(),QPen(QColor('#5c6574'),0,Qt.DashLine)).setZValue(-19)
        for index,widget in enumerate(self.layout_document.widgets):
            item=LayoutItem(widget,self);item.setZValue(index+1);self.scene.addItem(item);self.items[widget.uid]=item
            self.widgets.addItem(f'{widget.export_id or "无 id"} / {widget.kind}'+(' · 隐藏' if widget.get('hidden') else ''))
        self.scene.setSceneRect(self.scene.itemsBoundingRect().united(panel).adjusted(-90,-80,90,80))
        self.scene.blockSignals(False);self.widgets.blockSignals(False);self.rebuilding=False
        if selected not in self.items:selected=self.layout_document.widgets[0].uid if self.layout_document.widgets else None
        self.select_widget(selected)
        width,height=self.resolution.currentData();text=f'窗口 {width} × {height} · 游戏 UI 比例 {self.profile_scale()*100:.1f}% · 原点在面板中心 · 原文静态布局'
        if not self.resources.font_available:text+=' · 原版字体不可用，使用替代字体'
        if self.level.metadata and self.level.metadata.get('no_panel',False):text+=' · 本关 no_panel=true，游戏会隐藏面板'
        self.caption.setText(text)
    def fit(self):
        self.view.fitInView(self.panel_rect().adjusted(-45,-45,45,45),Qt.KeepAspectRatio);self.needs_fit=False
    def game_pixels(self):
        scale=self.profile_scale()/self.view.devicePixelRatioF();self.view.resetTransform();self.view.scale(scale,scale);self.view.centerOn(0,0);self.needs_fit=False
    def update_source_visibility(self,*_,persist=True,capture=True):
        if capture and self.source_panel.isVisibleTo(self):self.capture_editor_sizes()
        visible=self.source_toggle.isChecked() and not self.focus_presentation
        self.source_panel.setVisible(visible)
        if visible:self.editor_splitter.setSizes(self.source_sizes)
        if persist:self.capture_view()
    def capture_editor_sizes(self,*_):
        sizes=self.editor_splitter.sizes()
        if self.source_panel.isVisibleTo(self) and len(sizes)==2 and all(value>0 for value in sizes):self.source_sizes=sizes
    def capture_view(self):
        if not self.workspace or not self.level or not hasattr(self,'view'):return
        self.capture_editor_sizes();self.workspace.views['ui_editor']={'source_visible':self.source_toggle.isChecked(),'sizes':self.source_sizes}
        point=self.view.mapToScene(self.view.viewport().rect().center());self.workspace.views.setdefault('ui_views',{})[self.level.id]={'scale':self.view.transform().m11(),'center':[point.x(),point.y()]}
    def selected_widget(self):
        if self.current_uid:
            try:return self.layout_document.widget(self.current_uid)
            except ValueError:pass
        return None
    def select_widget(self,uid):
        self.current_uid=uid;self.scene.blockSignals(True);self.scene.clearSelection()
        if uid in self.items:self.items[uid].setSelected(True)
        self.scene.blockSignals(False);self.widgets.blockSignals(True)
        self.widgets.setCurrentRow(next((i for i,w in enumerate(self.layout_document.widgets) if w.uid==uid),-1));self.widgets.blockSignals(False);self.refresh_properties()
    @Slot()
    def selection_changed(self):
        if self.rebuilding:return
        selected=[item for item in self.scene.selectedItems() if isinstance(item,LayoutItem)]
        self.select_widget(selected[0].uid if selected else None)
    def list_selected(self,index):
        if not self.rebuilding and 0<=index<len(self.layout_document.widgets):self.select_widget(self.layout_document.widgets[index].uid)
    def refresh_properties(self):
        widget=self.selected_widget();self.updating=True;allowed=ATTRIBUTES.get(widget.kind,set()) if widget else set()
        self.selection_hint.setText('请先修正 ui.txt 中的错误，再编辑控件。' if self.source_error else
                                    '尚未选择控件\n请从上方控件库添加一个控件，或在画布中选择现有控件。')
        self.selection_hint.setVisible(widget is None)
        self.widgets.setVisible(bool(self.layout_document.widgets));self.form_body.setVisible(widget is not None);self.binding.setVisible(widget is not None)
        for key,field in self.fields.items():
            field.setEnabled(bool(widget and key in allowed and not self.source_error))
            value=widget.get(key,33 if key=='size' else (1000 if key=='width' else (18 if key=='spacing_x' else 0))) if widget else 0
            if isinstance(field,IntegerLineEdit):field.setValue(round(value))
            elif key=='color' and widget and key in widget.attrs and type(value) is int and 0<=value<=0xffffffff:field.setText(f'0x{value:08X}')
            else:field.setText(str(value) if widget and key in widget.attrs else '')
        self.refresh_color_button()
        self.text.setEnabled(bool(widget and widget.kind in {'text','disassembly_text_description'} and not self.source_error))
        text=str(widget.get('text',widget.get('default_text',''))) if widget else ''
        if self.text.toPlainText()!=text:self.text.setPlainText(text)
        self.hidden.setChecked(bool(widget and widget.get('hidden')));self.full_history.setChecked(bool(widget and widget.get('full_history')));self.full_history.setVisible(bool(widget and widget.kind=='table'))
        self.pick_image.setVisible(bool(widget and widget.kind=='image'));self.font.setEnabled('font' in allowed);self.font.setCurrentText(widget.get('font','normal') if widget else 'normal')
        self.horizontal.setEnabled('h_align' in allowed and not self.source_error);self.vertical.setEnabled('v_align' in allowed and not self.source_error)
        self.horizontal.setCurrentText(widget.get('h_align','center') if widget else 'center');self.vertical.setCurrentText(widget.get('v_align','middle') if widget else 'middle')
        table=bool(widget and widget.kind=='table');self.cells.setVisible(table);self.cell_button_widget.setVisible(table);self.cells.setRowCount(0);self.cells.setColumnCount(0)
        if table:
            columns=max((len(row) for row in widget.rows),default=0);self.cells.setColumnCount(columns);self.cells.setRowCount(len(widget.rows));self.cells.setHorizontalHeaderLabels([str(i) for i in range(columns)])
            for row,values in enumerate(widget.rows):
                for col,value in enumerate(values):self.cells.setItem(row,col,QTableWidgetItem(str(display_value(value))))
        if table:self.refresh_cell_localization_id()
        elif widget and widget.kind in {'text','disassembly_text_description'}:
            value=widget.attrs.get('text',widget.attrs.get('default_text'))
            self.localization_id.setText(value.key if isinstance(value,Localized) else '无本地化 ID')
        else:self.localization_id.setText('')
        self.binding.setText(f'脚本 id：{widget.export_id or "未设置"}'+(f'\n单元格：{widget.export_id}[0][1]\nfull_history 的动态行不属于静态预览。' if table else '') if widget else '选择一个控件。')
        self.updating=False
    def refresh_cell_localization_id(self,*_):
        if self.updating:return
        widget=self.selected_widget()
        if not widget or widget.kind!='table':return
        row=self.cells.currentRow();column=self.cells.currentColumn()
        value=widget.rows[row][column] if 0<=row<len(widget.rows) and 0<=column<len(widget.rows[row]) else None
        self.localization_id.setText(value.key if isinstance(value,Localized) else '无本地化 ID' if value is not None else '')
    def selected_color(self):
        widget=self.selected_widget();value=widget.get('color',0xece9dcff) if widget else 0xece9dcff
        if type(value) is not int or not 0<=value<=0xffffffff:value=0xece9dcff
        return QColor(value>>24&255,value>>16&255,value>>8&255,value&255)
    def refresh_color_button(self):
        color=self.selected_color();self.pick_color.setEnabled(self.fields['color'].isEnabled())
        preview=QPixmap(20,20);preview.fill(Qt.transparent);painter=QPainter(preview)
        for y in range(0,20,5):
            for x in range(0,20,5):painter.fillRect(x,y,5,5,QColor('#eeeeee' if (x//5+y//5)%2 else '#888888'))
        painter.fillRect(preview.rect(),color);painter.setPen(QColor('#61758e'));painter.drawRect(0,0,19,19);painter.end()
        self.pick_color.setIcon(QIcon(preview))
        value=(color.red()<<24)|(color.green()<<16)|(color.blue()<<8)|color.alpha()
        self.pick_color.setToolTip(f'RGBA：0x{value:08X}；调色盘支持透明度。')
    def choose_color(self):
        widget=self.selected_widget()
        if not widget or 'color' not in ATTRIBUTES.get(widget.kind,set()) or self.source_error:return
        uid,level=widget.uid,self.level
        color=QColorDialog.getColor(self.selected_color(),self,'选择颜色',QColorDialog.ShowAlphaChannel)
        if color.isValid() and self.level is level and self.current_uid==uid:
            value=(color.red()<<24)|(color.green()<<16)|(color.blue()<<8)|color.alpha()
            self.update_property('color',value)
    def _scripts(self):
        result={}
        for path in self.level.files():
            if Path(path).suffix=='.si':result[path]=self.level.text_document(path).text
        for path,document in self.level.texts.items():
            if Path(path).suffix=='.si':result[path]=document.text
        return result
    def _review(self,identifier,callback):
        impacts=self.layout_document.reference_impacts(identifier,self._scripts())
        from ..blueprint.references import ui_reference_impact
        if self.level.logic.blueprint and not self.level.logic.readonly_reason:
            impacts.extend({'file':'蓝图/'+gid,'line':0,'id':identifier,'dynamic':False} for gid,nid,binding in ui_reference_impact(self.level.logic.blueprint,{'export_id':identifier}))
        if not impacts:return False
        self.pending_change=(callback,self.current_uid,self.level,self.layout_document.text);self.impact_label.setText('此修改可能影响脚本引用：\n'+'\n'.join(f'{item["file"]}:{item["line"]}'+(' · 动态引用，无法静态确认' if item['dynamic'] else f' · {identifier}') for item in impacts)+'\n脚本不会自动改写。');self._pending_buttons(True);return True
    def apply_pending_change(self):
        pending=self.pending_change;self.pending_change=None;self._pending_buttons(False)
        if pending:
            callback,uid,level,source=pending
            if level is not self.level or source!=self.layout_document.text or self.source_error:
                self.impact_label.setText('布局已变化，这次待确认修改已取消，请重新操作。');return
            self.select_widget(uid);callback()
    def cancel_pending_change(self):self.pending_change=None;self._pending_buttons(False);self.impact_label.clear();self.refresh_properties()
    def _commit(self,callback,selected=None,reference_change=None):
        if self.source_error:return False
        before=self.level.text_document('ui.txt').text
        try:
            callback();self.level.apply_ui_text(self.layout_document.render(),reference_change,trusted_visual=True)
        except (ValueError,IndexError) as error:
            self.layout_document=UILayoutDocument.parse(before);self.valid_layouts[self.level.id]=self.layout_document;self.error_label.setText(str(error));return False
        self.valid_layouts[self.level.id]=self.layout_document
        if selected:self.current_uid=selected
        position=self.source_editor.textCursor().position();self.updating=True;self.source_editor.setPlainText(self.layout_document.render());cursor=self.source_editor.textCursor();cursor.setPosition(min(position,len(self.source_editor.toPlainText())));self.source_editor.setTextCursor(cursor);self.updating=False
        self.error_label.clear();self.rebuild();self.changed.emit();return True
    def update_property(self,key,value,accepted=False):
        if self.updating or self.source_error or not self.level:return False
        widget=self.selected_widget()
        if not widget:return False
        if key=='color' and isinstance(value,str):
            try:value=int(value,0)
            except ValueError:self.error_label.setText('颜色请填写 0xRRGGBBAA，例如 0x45FF45FF。');return False
        if key in {'text','default_text'} and isinstance(value,str) and not isinstance(widget.attrs.get(key),Localized):
            value=self.level.project.localization.localize(f'{self.level.id}/ui.txt:{widget.export_id or widget.uid}:{key}',value)
        uid=widget.uid
        if widget.get(key)==value:return True
        if key=='id' and not accepted and self._review(widget.export_id,lambda:self.update_property(key,value,True)):return False
        change={'operation':'rename','export_id':widget.export_id,'new_id':value} if key=='id' else None
        return self._commit(lambda:self.layout_document.update_widget(uid,{key:value}),reference_change=change)
    def apply_integer_property(self,key,field):
        try:value=field.value()
        except ValueError as error:self.error_label.setText(str(error));return False
        return self.update_property(key,value)
    def move_widget(self,uid,x,y):
        allowed=ATTRIBUTES.get(self.layout_document.widget(uid).kind,set())
        return self._commit(lambda:self.layout_document.update_widget(uid,{k:v for k,v in {'x':x,'y':y}.items() if k in allowed}),uid)
    def update_cell(self,row,column,value):
        widget=self.selected_widget()
        if not widget or widget.kind!='table' or self.updating or self.source_error:return False
        if row>=len(widget.rows):return False
        if column<len(widget.rows[row]):
            previous=widget.rows[row][column]
            if isinstance(value,str) and value and not isinstance(previous,Localized):
                value=self.level.project.localization.localize(f'{self.level.id}/ui.txt:{widget.export_id}:table[{row}][{column}]',value)
            success=self._commit(lambda:self.layout_document.update_cell(widget.uid,row,column,value),widget.uid)
            if success:self.cells.setCurrentCell(row,column);self.refresh_cell_localization_id()
            return success
        rows=copy.deepcopy(widget.rows)
        while len(rows[row])<=column:rows[row].append('')
        if isinstance(value,str) and value:
            value=self.level.project.localization.localize(f'{self.level.id}/ui.txt:{widget.export_id}:table[{row}][{column}]',value)
        rows[row][column]=value
        success=self._commit(lambda:self.layout_document.set_rows(widget.uid,rows),widget.uid)
        if success:self.cells.setCurrentCell(row,column);self.refresh_cell_localization_id()
        return success
    def cell_changed(self,row,column):
        if not self.updating and self.cells.item(row,column):self.update_cell(row,column,self.cells.item(row,column).text())
    def toggle_placement(self,kind):
        if self.placement_kind==kind:self.cancel_placement()
        else:self.begin_placement(kind)
    def begin_placement(self,kind):
        self.cancel_interactions()
        if not self.level or self.source_error or kind not in ATTRIBUTES:return
        self.select_widget(None);self.placement_kind=kind;temporary=UILayoutDocument.parse('');widget=temporary.add_widget(kind)
        self.placement_ghost=LayoutItem(widget,self,preview=True);self.placement_ghost.setZValue(1000);self.scene.addItem(self.placement_ghost)
        self.library_buttons[kind].setChecked(True)
        self.move_placement(self.view.mapToScene(self.view.viewport().rect().center()));self.view.setFocus();self.view.viewport().setCursor(Qt.CrossCursor)
        if kind=='disassembly_text_description':self.caption.setText('放置汇编说明：原版仅支持上下定位，水平居中；Esc / 右键取消。')
    def cancel_placement(self):
        if self.placement_ghost is not None:self.scene.removeItem(self.placement_ghost)
        self.placement_kind=None;self.placement_ghost=None
        for tile in self.library_buttons.values():tile.setChecked(False)
        if hasattr(self,'view'):self.view.viewport().unsetCursor()
    def move_placement(self,point):
        if not self.placement_ghost:return
        step=self.grid_step.value() if self.snap.isChecked() else 1
        x=round(point.x()/step)*step if 'x' in ATTRIBUTES[self.placement_kind] else 0;y=round(point.y()/step)*step
        self.placement_ghost.setPos(max(-100000,min(100000,x)),max(-100000,min(100000,y)))
    def place_widget(self,point):
        if not self.placement_kind:return
        self.move_placement(point);kind=self.placement_kind;position=QPointF(self.placement_ghost.pos());self.cancel_placement();self.add_widget(kind,position)
    def cancel_interactions(self):
        self.cancel_placement();self.cancel_resize()
    def add_widget(self,kind='text',position=None):
        if not self.level or self.source_error:return
        attrs={}
        if position is not None:attrs={key:round(value) for key,value in [('x',position.x()),('y',position.y())] if key in ATTRIBUTES[kind]}
        localize=lambda slot,text:self.level.project.localization.localize(f'{self.level.id}/ui.txt:new-{kind}:{slot}',text)
        holder=[]
        if self._commit(lambda:holder.append(self.layout_document.add_widget(kind,attrs,localize))):self.select_widget(holder[0].uid)
    def begin_resize(self,uid,corner,pointer=None):
        self.cancel_interactions()
        if self.source_error or uid not in self.items:return
        item=self.items[uid]
        if not item.known or item.rendering.missing:return
        fixed={'tl':'br','tr':'bl','bl':'tr','br':'tl'}[corner];origin=rect_corner(item.content_rect,fixed)
        if not item.supports_x:origin.setX(0)
        anchor=item.mapToScene(origin);vector=item.mapToScene(rect_corner(item.content_rect,corner))-anchor
        if vector.x()**2+vector.y()**2<1:return
        self.resize_state={'uid':uid,'item':item,'fixed':fixed,'anchor':anchor,'vector':vector,'pointer':pointer if pointer is not None else anchor+vector,'factor':1.0}
        item.setTransformOriginPoint(origin)
    def preview_resize(self,point):
        state=self.resize_state
        if not state:return
        vector=state['vector'];delta=point-state['pointer']+vector
        factor=max(.01,min(100,(delta.x()*vector.x()+delta.y()*vector.y())/(vector.x()**2+vector.y()**2)))
        state['factor']=factor;state['item'].setScale(factor)
    def cancel_resize(self):
        state=self.resize_state;self.resize_state=None
        if state:
            state['item'].setScale(1);state['item'].setTransformOriginPoint(QPointF())
            grabber=self.scene.mouseGrabberItem()
            if isinstance(grabber,ResizeHandle):grabber.ungrabMouse()
    def finish_resize(self):
        state=self.resize_state
        if not state:return
        self.cancel_resize()
        if abs(state['factor']-1)>.001:self.resize_widget(state['uid'],state['factor'],state['fixed'],state['anchor'])
    def resize_widget(self,uid,factor,fixed='tl',anchor=None):
        if self.source_error or not self.level or uid not in self.items:return False
        widget=self.layout_document.widget(uid);item=self.items[uid]
        if not widget.known:return False
        origin=rect_corner(item.content_rect,fixed)
        if not item.supports_x:origin.setX(0)
        anchor=anchor if anchor is not None else item.mapToScene(origin)
        try:
            attrs,provenance=scaled_attributes(widget,factor,self.level,self.resources,self.workspace)
            if not attrs:return True
            following=copy.copy(widget);following.attrs={**widget.attrs,**attrs};rect=WidgetRendering(following,self.resources).rect
            corner=rect_corner(rect,fixed)
            if item.supports_x:attrs['x']=round(anchor.x()-corner.x())
            attrs['y']=round(anchor.y()-corner.y())
            if any(abs(attrs[key])>100000 for key in ('x','y') if key in attrs):raise ValueError('缩放后的位置超出当前支持范围。')
        except (ValueError,OSError) as error:self.error_label.setText(str(error));return False
        success=self._commit(lambda:self.layout_document.update_widget(uid,attrs),uid)
        if success and provenance:
            if self.workspace:self.workspace.views.setdefault('ui_image_originals',{}).setdefault(self.level.id,{})[provenance[0]]=provenance[1]
            self.resource_added.emit()
        return success
    def copy_widget(self):
        widget=self.selected_widget()
        if widget:
            holder=[]
            localize=lambda previous:self.level.project.localization.new_id(f'{self.level.id}/ui.txt:copy:{widget.export_id or widget.uid}:{previous}')
            if self._commit(lambda:holder.append(self.layout_document.copy_widget(widget.uid,localize))):self.select_widget(holder[0].uid)
    def remove_widget(self,accepted=False):
        widget=self.selected_widget()
        if not widget:return
        if not accepted and self._review(widget.export_id,lambda:self.remove_widget(True)):return
        self._commit(lambda:self.layout_document.remove_widget(widget.uid),reference_change={'operation':'delete','export_id':widget.export_id})
    def reorder_widget(self,delta):
        widget=self.selected_widget()
        if not widget or self.source_error:return
        widgets=self.layout_document.widgets;index=widgets.index(widget);following=index+delta
        if not 0<=following<len(widgets):return
        order=list(widgets);order[index],order[following]=order[following],order[index];text=self.layout_document.text
        pieces=[];cursor=0
        for original,replacement in zip(widgets,order):pieces.extend([text[cursor:original.start],text[replacement.start:replacement.end]]);cursor=original.end
        pieces.append(text[cursor:]);new=''.join(pieces)
        self._commit(lambda:self.layout_document._commit(new),f'widget_{following}')
    def _rows_change(self,rows,review=False,accepted=False,reference_change=None):
        widget=self.selected_widget()
        if not widget or widget.kind!='table':return
        if review and not accepted and self._review(widget.export_id,lambda:self._rows_change(rows,True,True,reference_change)):return
        self._commit(lambda:self.layout_document.set_rows(widget.uid,rows),reference_change=reference_change)
    def add_row(self):
        widget=self.selected_widget()
        if widget and widget.kind=='table':self._rows_change(copy.deepcopy(widget.rows)+[['']*max(1,self.cells.columnCount())])
    def remove_row(self):
        widget=self.selected_widget();row=self.cells.currentRow()
        if widget and 0<=row<len(widget.rows):
            rows=copy.deepcopy(widget.rows);rows.pop(row);self._rows_change(rows,True,reference_change={'operation':'rows','export_id':widget.export_id,'axis':'row','index':row,'delta':-1})
    def add_column(self):
        widget=self.selected_widget()
        if widget and widget.kind=='table':self._rows_change([list(row)+[''] for row in widget.rows])
    def remove_column(self):
        widget=self.selected_widget();column=self.cells.currentColumn()
        if widget and column>=0:self._rows_change([list(row[:column])+list(row[column+1:]) for row in widget.rows],True,reference_change={'operation':'rows','export_id':widget.export_id,'axis':'column','index':column,'delta':-1})
    def choose_image(self):
        path,_=QFileDialog.getOpenFileName(self,'导入关卡 UI 图片','','图片 (*.png *.jpg *.jpeg *.bmp *.webp)')
        if path:
            try:self.import_image(path)
            except (OSError,ValueError) as error:self.error_label.setText(str(error))
    def import_image(self,path):
        widget=self.selected_widget()
        if not widget or widget.kind!='image' or self.source_error:raise ValueError('请选择有效的 image 控件。')
        path=Path(path);image=QImage(str(path))
        if image.isNull():raise ValueError('图片无法读取。')
        stem=re.sub(r'[^\w.-]','_',path.stem).strip('.') or 'image';name=stem+'.png';index=1
        while self.level.project.file_path(self.level.id,Path('images')/name).exists():name=f'{stem}_{index}.png';index+=1
        relative=str(Path('images')/name).replace('\\','/');target=self.level.project.file_path(self.level.id,relative)
        target.parent.mkdir(parents=True,exist_ok=True)
        if path.suffix.lower()=='.png':atomic_write(target,path.read_bytes())
        elif not image.save(str(target),'PNG'):raise ValueError('无法将图片转换为原版 PNG 资源。')
        self._commit(lambda:self.layout_document.update_widget(widget.uid,{'file':relative}));self.resource_added.emit();return relative
    def undo(self):
        self.cancel_interactions()
        try:
            if self.level:self.level.text_document('ui.txt').undo();self.reload_source();self.changed.emit()
        except ValueError as error:self.error_label.setText(str(error))
    def redo(self):
        self.cancel_interactions()
        try:
            if self.level:self.level.text_document('ui.txt').redo();self.reload_source();self.changed.emit()
        except ValueError as error:self.error_label.setText(str(error))
