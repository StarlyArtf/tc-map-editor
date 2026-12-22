"""Compact IDE chrome using Qt's native window move/resize operations."""
from PySide6.QtCore import Qt, QEvent, QRect, QSize
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QMainWindow, QDialog, QWidget, QScrollArea, QHBoxLayout, QVBoxLayout, QLabel, QToolButton, QMenu, QTabBar, QSizePolicy
from .windows_frame import enable_windows_resize,enable_windows_rounding,native_frame_message
from .theme import STYLE,icon,theme_color
from .branding import application_icon


class ApplicationLogo(QLabel):
    def __init__(self, host):
        super().__init__()
        self.host=host;self._logo_key=None
        self.setObjectName('applicationLogo');self.setFixedWidth(28);self.setAlignment(Qt.AlignCenter)
        self._refresh_logo()

    def _refresh_logo(self):
        ancestor=self.host;factor=None
        while ancestor is not None and factor is None:
            factor=ancestor.property('editorScale');ancestor=ancestor.parentWidget()
        size=max(1,min(round(24*(factor or 1)),self.width(),self.height()))
        source=self.host.windowIcon();ratio=self.devicePixelRatioF()
        key=(source.cacheKey(),size,ratio)
        if key!=self._logo_key:
            self._logo_key=key;self.setPixmap(source.pixmap(QSize(size,size),ratio))

    def paintEvent(self,event):
        self._refresh_logo();super().paintEvent(event)


class GlyphButton(QToolButton):
    def __init__(self, glyph, label, parent=None, small=False):
        super().__init__(parent);self.glyph=glyph;self.setToolTip(label);self.setAccessibleName(label)
        self.setObjectName('tabClose' if small else 'windowClose' if glyph=='close' else 'captionButton')
        self.setFixedSize(24,24) if small else self.setFixedSize(40,36)
    def paintEvent(self,event):
        super().paintEvent(event)
        painter=QPainter(self);painter.setRenderHint(QPainter.Antialiasing)
        factor=self.height()/(18 if self.objectName()=='tabClose' else 36)
        painter.translate(self.width()/2,self.height()/2);painter.scale(factor,factor)
        painter.setPen(QPen(theme_color('#c9cbd1',self),1.25))
        x,y=0,0;r=3 if self.objectName()=='tabClose' else 5
        if self.glyph=='close':painter.drawLine(x-r,y-r,x+r,y+r);painter.drawLine(x-r,y+r,x+r,y-r)
        elif self.glyph=='pin':
            painter.drawLine(x-3,y-4,x+3,y-4);painter.drawLine(x-2,y-4,x-2,y+1);painter.drawLine(x+2,y-4,x+2,y+1);painter.drawLine(x-4,y+2,x+4,y+2);painter.drawLine(x,y+2,x,y+6)
        elif self.glyph=='minimize':painter.drawLine(x-5,y,x+5,y)
        elif self.glyph=='restore':
            painter.drawRect(x-3,y-5,8,8);painter.fillRect(x-5,y-3,8,8,theme_color('#2b2d30',self));painter.drawRect(x-5,y-3,8,8)
        elif self.glyph=='maximize':painter.drawRect(x-4,y-4,8,8)
        elif self.glyph=='menu':
            for offset in (-5,0,5):painter.drawLine(x-7,y+offset,x+7,y+offset)


class DocumentTabBar(QTabBar):
    def __init__(self,parent=None):
        super().__init__(parent);self.setObjectName('documentTabs');self.setExpanding(False);self.setUsesScrollButtons(True);self.setElideMode(Qt.ElideRight);self.setDrawBase(False)
    def tabInserted(self,index):
        super().tabInserted(index);close=GlyphButton('close','关闭关卡',self,small=True)
        self.setTabButton(index,QTabBar.RightSide,close)
        close.clicked.connect(lambda:self.request_close(close))
    def request_close(self,button):
        for index in range(self.count()):
            if self.close_button(index) is button:self.tabCloseRequested.emit(index);return
    def close_button(self,index):return self.tabButton(index,QTabBar.RightSide)
    def set_pinned(self,index,pinned):
        button=self.close_button(index)
        if button:
            button.glyph='pin' if pinned else 'close';button.setEnabled(not pinned);button.setToolTip('已固定（右键取消固定）' if pinned else '关闭关卡');button.setAccessibleName('已固定的关卡' if pinned else '关闭关卡');button.update()


class TitleDragArea(QWidget):
    def __init__(self,host,parent=None):super().__init__(parent);self.host=host
    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:self.host.begin_window_move();event.accept()
        else:super().mousePressEvent(event)
    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.LeftButton:self.host.toggle_maximized();event.accept()
        else:super().mouseDoubleClickEvent(event)


class WindowTitleBar(TitleDragArea):
    def __init__(self,host):
        super().__init__(host,host);self.setObjectName('customTitleBar');self.setAttribute(Qt.WA_StyledBackground,True);self.setFixedHeight(40)
        row=QHBoxLayout(self);row.setContentsMargins(6,0,0,0);row.setSpacing(4)
        logo=ApplicationLogo(host);row.addWidget(logo)
        self.menu_button=GlyphButton('menu','主菜单 (F10)',self);self.menu_button.setFixedWidth(32)
        self.menu_button.setMenu(host.application_menu);self.menu_button.setPopupMode(QToolButton.InstantPopup);row.addWidget(self.menu_button)
        self.project_button=QToolButton();self.project_button.setObjectName('projectSelector');self.project_button.setMaximumWidth(230);self.project_button.setMinimumWidth(40)
        self.project_button.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Fixed)
        self.project_button.setAccessibleName('当前工程');project_menu=QMenu(self.project_button);project_menu.addActions([host.new_action,host.open_action])
        self.project_button.setMenu(project_menu);self.project_button.setPopupMode(QToolButton.InstantPopup);row.addWidget(self.project_button)
        self.drag_area=TitleDragArea(host,self);row.addWidget(self.drag_area,1)
        def title_action(action):
            tool=QToolButton();tool.setObjectName('titleAction');tool.setDefaultAction(action)
            if action in (host.compile_action,host.save_all_action,host.export_action):
                tool.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            row.addWidget(tool);return tool
        self.compile_button=title_action(host.compile_action)
        self.compile_button.setProperty('actionRole','primary')
        self.settings_button=title_action(host.settings_action)
        self.save_all_button=title_action(host.save_all_action)
        self.export_button=title_action(host.export_action)
        self.minimize_button=GlyphButton('minimize','最小化',self);self.minimize_button.clicked.connect(host.showMinimized);row.addWidget(self.minimize_button)
        self.maximize_button=GlyphButton('maximize','最大化',self);self.maximize_button.clicked.connect(host.toggle_maximized);row.addWidget(self.maximize_button)
        self.close_button=GlyphButton('close','关闭窗口',self);self.close_button.clicked.connect(host.close);row.addWidget(self.close_button)
        host.windowTitleChanged.connect(self.setToolTip)
    def update_window_state(self):
        maximized=self.host.isMaximized();self.maximize_button.glyph='restore' if maximized else 'maximize'
        text='还原' if maximized else '最大化';self.maximize_button.setToolTip(text);self.maximize_button.setAccessibleName(text);self.maximize_button.update()


class WindowResizeHandle(QWidget):
    def __init__(self,host,edges,cursor):
        super().__init__(host);self.host=host;self.edges=edges;self.setCursor(cursor);self.setAttribute(Qt.WA_TranslucentBackground)
    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:self.host.begin_window_resize(self.edges);event.accept()
        else:super().mousePressEvent(event)


class WindowFrame:
    """Shared native move, resize and monitor handling for editor windows."""
    def setup_window_frame(self):
        self.setWindowFlag(Qt.FramelessWindowHint,True)
        L,R,T,B=Qt.LeftEdge,Qt.RightEdge,Qt.TopEdge,Qt.BottomEdge
        self.resize_handles=[WindowResizeHandle(self,edges,cursor) for edges,cursor in (
            (L|T,Qt.SizeFDiagCursor),(R|T,Qt.SizeBDiagCursor),(L|B,Qt.SizeBDiagCursor),(R|B,Qt.SizeFDiagCursor),
            (L,Qt.SizeHorCursor),(R,Qt.SizeHorCursor),(T,Qt.SizeVerCursor),(B,Qt.SizeVerCursor))]
    def begin_window_move(self):
        handle=self.windowHandle()
        if handle:handle.startSystemMove()
    def begin_window_resize(self,edges):
        handle=self.windowHandle()
        if handle and not self.isMaximized():handle.startSystemResize(edges)
    def toggle_maximized(self):self.showNormal() if self.isMaximized() else self.showMaximized()
    def layout_resize_handles(self):
        if not hasattr(self,'resize_handles'):return
        w,h,s=self.width(),self.height(),5
        boxes=[QRect(0,0,s,s),QRect(w-s,0,s,s),QRect(0,h-s,s,s),QRect(w-s,h-s,s,s),
               QRect(0,s,s,max(0,h-2*s)),QRect(w-s,s,s,max(0,h-2*s)),QRect(s,0,max(0,w-2*s),s),QRect(s,h-s,max(0,w-2*s),s)]
        for handle,box in zip(self.resize_handles,boxes):
            handle.setGeometry(box);handle.setVisible(not self.isMaximized() and not self.isFullScreen());handle.raise_()
    def resizeEvent(self,event):super().resizeEvent(event);self.layout_resize_handles()
    def showEvent(self,event):super().showEvent(event);enable_windows_resize(self);enable_windows_rounding(self);self.layout_resize_handles()
    def nativeEvent(self,event_type,message):
        result=native_frame_message(message,self)
        return result if result is not None else super().nativeEvent(event_type,message)
    def is_caption_area(self,point):return isinstance(self.childAt(point),TitleDragArea)
    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.WindowStateChange:
            self.layout_resize_handles()
            if hasattr(self,'title_bar'):self.title_bar.update_window_state()


class EditorWindow(WindowFrame,QMainWindow):
    def __init__(self,parent=None):
        super().__init__(parent);self.setup_window_frame()


class DialogTitleBar(TitleDragArea):
    def __init__(self,host):
        super().__init__(host,host)
        self.setObjectName('customTitleBar');self.setAttribute(Qt.WA_StyledBackground,True);self.setFixedHeight(40)
        row=QHBoxLayout(self);row.setContentsMargins(6,0,0,0);row.setSpacing(4)
        logo=ApplicationLogo(host)
        logo.setAttribute(Qt.WA_TransparentForMouseEvents,True);row.addWidget(logo)
        self.drag_area=TitleDragArea(host,self)
        title_layout=QHBoxLayout(self.drag_area);title_layout.setContentsMargins(4,0,0,0)
        self.title_label=QLabel(host.windowTitle());self.title_label.setObjectName('dialogTitle')
        self.title_label.setTextFormat(Qt.PlainText);self.title_label.setAttribute(Qt.WA_TransparentForMouseEvents,True)
        self.title_label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred);title_layout.addWidget(self.title_label)
        row.addWidget(self.drag_area,1)
        self.minimize_button=GlyphButton('minimize','最小化',self);self.minimize_button.clicked.connect(host.showMinimized);row.addWidget(self.minimize_button)
        self.maximize_button=GlyphButton('maximize','最大化',self);self.maximize_button.clicked.connect(host.toggle_maximized);row.addWidget(self.maximize_button)
        self.close_button=GlyphButton('close','关闭窗口',self);self.close_button.clicked.connect(host.close);row.addWidget(self.close_button)
        host.windowTitleChanged.connect(self.title_label.setText);host.windowTitleChanged.connect(self.setToolTip)
        for button in (self.minimize_button,self.maximize_button,self.close_button):button.setFocusPolicy(Qt.NoFocus)
    def update_window_state(self):
        maximized=self.host.isMaximized();self.maximize_button.glyph='restore' if maximized else 'maximize'
        text='还原' if maximized else '最大化';self.maximize_button.setToolTip(text);self.maximize_button.setAccessibleName(text);self.maximize_button.update()


class EditorDialog(WindowFrame,QDialog):
    def __init__(self,parent=None,appearance=None):
        super().__init__(parent);self.setup_window_frame();self.setWindowFlag(Qt.WindowMinMaxButtonsHint,True)
        self._editor_appearance=appearance
        source_icon=parent.window().windowIcon() if parent is not None else None
        self.setWindowIcon(source_icon if source_icon is not None and not source_icon.isNull() else application_icon())
        self.setStyleSheet(STYLE)
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0)
        self.title_bar=DialogTitleBar(self);layout.addWidget(self.title_bar)
        self.content_scroll=QScrollArea(self);self.content_scroll.setWidgetResizable(True)
        self.content_scroll.setFrameShape(QScrollArea.NoFrame);self.content_scroll.setFocusPolicy(Qt.NoFocus)
        self.content=QWidget();self.content_scroll.setWidget(self.content);layout.addWidget(self.content_scroll,1)
    def showEvent(self,event):
        appearance=self._editor_appearance;ancestor=self.parentWidget()
        while appearance is None and ancestor is not None:
            appearance=getattr(ancestor,'appearance',None)
            ancestor=ancestor.parentWidget()
        if appearance is not None:
            if self._editor_appearance is not None:
                self.setProperty('editorTheme',appearance.theme);self.setProperty('editorScale',appearance.scale/100)
            appearance.prepare(self)
        self.fit_available_screen()
        super().showEvent(event)

    def fit_available_screen(self):
        """Keep the caption and footer reachable after a live UI scale change."""
        screen=self.screen()
        if screen is not None:
            work_area=screen.availableGeometry()
            available=work_area.size()
            width,height=max(1,available.width()-20),max(1,available.height()-20)
            self.setMinimumSize(min(self.minimumWidth(),width),min(self.minimumHeight(),height))
            if not (self.isMaximized() or self.isMinimized() or self.isFullScreen()):
                self.resize(min(self.width(),width),min(self.height(),height))
                frame=self.frameGeometry()
                x=max(work_area.left()+10,min(frame.left(),work_area.right()+1-frame.width()-10))
                y=max(work_area.top()+10,min(frame.top(),work_area.bottom()+1-frame.height()-10))
                self.move(x,y)
