"""Embedded IDE-style start page shown before a project is open."""
from pathlib import Path

from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import (
    QBoxLayout,QFrame,QHBoxLayout,QLabel,QPushButton,QScrollArea,QVBoxLayout,QWidget,
)

from .branding import application_icon


class StartPage(QWidget):
    new_requested=Signal()
    open_requested=Signal()
    recent_requested=Signal(str)

    def __init__(self,parent=None):
        super().__init__(parent);self.setObjectName('startPage');self.recent_buttons=[]
        outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0)
        scroll=QScrollArea();scroll.setObjectName('startScroll');scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True);scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.surface=QWidget();self.surface.setObjectName('startSurface')
        self.columns=QBoxLayout(QBoxLayout.LeftToRight);self.columns.setContentsMargins(72,54,72,42);self.columns.setSpacing(48)
        self.surface.setLayout(self.columns);scroll.setWidget(self.surface);outer.addWidget(scroll)

        intro=QWidget();intro.setObjectName('startIntro');left=QVBoxLayout(intro);left.setContentsMargins(0,0,0,0);left.setSpacing(0)
        brand=QHBoxLayout();brand.setSpacing(14)
        logo=QLabel();logo.setObjectName('startLogo');logo.setFixedSize(58,58);logo.setAlignment(Qt.AlignCenter)
        logo.setPixmap(application_icon().pixmap(52,52));brand.addWidget(logo)
        title_box=QVBoxLayout();title_box.setSpacing(1)
        title=QLabel('TC Map Editor');title.setObjectName('startTitle');title_box.addWidget(title)
        product=QLabel('Turing Complete 关卡工作台');product.setObjectName('startProduct');title_box.addWidget(product)
        brand.addLayout(title_box);brand.addStretch();left.addLayout(brand)
        lead=QLabel('在游戏外绘制关卡地图、布置初始电路，并编写关卡说明、底部界面与测试程序。')
        lead.setObjectName('startLead');lead.setWordWrap(True);lead.setMaximumWidth(620);left.addSpacing(24);left.addWidget(lead)
        left.addSpacing(26)
        for heading,body in (
            ('设计关卡','可视化编辑地图节点、元件、导线、对话与界面。'),
            ('编写逻辑','在节点蓝图与 Simplex 源码之间双向编写测试程序。'),
            ('独立工程','保存为独立 campaign 工程，并使用本机编译器检查脚本。'),
        ):
            feature=QFrame();feature.setObjectName('startFeature');box=QVBoxLayout(feature);box.setContentsMargins(14,5,8,5);box.setSpacing(2)
            name=QLabel(heading);name.setObjectName('startFeatureTitle');body_label=QLabel(body);body_label.setObjectName('startFeatureBody');body_label.setWordWrap(True)
            box.addWidget(name);box.addWidget(body_label);left.addWidget(feature);left.addSpacing(8)
        left.addSpacing(16)
        actions=QHBoxLayout();actions.setSpacing(12)
        self.new_button=QPushButton('新建工程');self.new_button.setObjectName('startPrimary');self.new_button.setMinimumSize(150,44)
        self.new_button.setAccessibleName('新建关卡工程');self.new_button.setToolTip('打开创建向导，创建空白工程、原版副本或导入 campaign')
        self.new_button.clicked.connect(self.new_requested.emit);actions.addWidget(self.new_button)
        self.open_button=QPushButton('打开工程…');self.open_button.setObjectName('startSecondary');self.open_button.setMinimumSize(150,44)
        self.open_button.setAccessibleName('打开已有工程');self.open_button.setToolTip('选择已有的 project.tclevel.json 或 .tclevel.json 工程文件')
        self.open_button.clicked.connect(self.open_requested.emit);actions.addWidget(self.open_button);actions.addStretch();left.addLayout(actions)
        shortcut=QLabel('快捷键：Ctrl+N 新建工程 · Ctrl+O 打开工程');shortcut.setObjectName('startShortcut');left.addSpacing(10);left.addWidget(shortcut)
        left.addStretch(1)
        note=QLabel('非官方玩家工具 · 自带 2.1.344 关卡模板、元件图像与编译组件')
        note.setObjectName('startFootnote');note.setWordWrap(True);left.addSpacing(28);left.addWidget(note)
        self.columns.addWidget(intro,3)

        self.recent_panel=QFrame();self.recent_panel.setObjectName('startRecentPanel');self.recent_panel.setMinimumWidth(420);self.recent_panel.setMaximumWidth(520)
        right=QVBoxLayout(self.recent_panel);right.setContentsMargins(24,22,24,22);right.setSpacing(6)
        heading=QLabel('最近工程');heading.setObjectName('startPanelTitle');right.addWidget(heading)
        caption=QLabel('从上次停下的位置继续');caption.setObjectName('startPanelCaption');right.addWidget(caption);right.addSpacing(14)
        self.recent_host=QWidget();self.recent_layout=QVBoxLayout(self.recent_host);self.recent_layout.setContentsMargins(0,0,0,0);self.recent_layout.setSpacing(8)
        right.addWidget(self.recent_host)
        self.empty_label=QLabel('还没有最近工程\n创建或打开工程后，它会显示在这里。')
        self.empty_label.setObjectName('startEmpty');self.empty_label.setAlignment(Qt.AlignCenter);self.empty_label.setWordWrap(True);right.addWidget(self.empty_label)
        right.addStretch(1)
        help_box=QFrame();help_box.setObjectName('startHelp');help=QVBoxLayout(help_box);help.setContentsMargins(14,12,14,12);help.setSpacing(4)
        help_title=QLabel('第一次使用');help_title.setObjectName('startHelpTitle');help_text=QLabel('“新建工程”会打开创建向导。公开版不会自动改写游戏安装目录，导出时请选择单独的文件夹。')
        help_text.setObjectName('startHelpBody');help_text.setWordWrap(True);help.addWidget(help_title);help.addWidget(help_text);right.addWidget(help_box)
        self.columns.addWidget(self.recent_panel,2);self.set_recent_projects([])

    def set_recent_projects(self,entries):
        while self.recent_layout.count():
            item=self.recent_layout.takeAt(0)
            if item.widget():item.widget().deleteLater()
        self.recent_buttons=[]
        entries=list(entries or [])
        self.empty_label.setVisible(not entries);self.recent_host.setVisible(bool(entries))
        for entry in entries:
            manifest=str(entry.get('manifest',''));name=str(entry.get('name') or Path(manifest).parent.name or '未命名工程')
            detail=Path(manifest).parent.name if manifest else ''
            button=QPushButton(f'{name}\n{detail}');button.setObjectName('startRecentItem')
            button.setAccessibleName(f'打开最近工程 {name}');button.setToolTip(manifest)
            button.setEnabled(bool(entry.get('exists',False)))
            if not entry.get('exists',False):button.setToolTip(f'{manifest}\n工程文件已移动或删除')
            button.clicked.connect(lambda checked=False,path=manifest:self.recent_requested.emit(path))
            self.recent_layout.addWidget(button);self.recent_buttons.append(button)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        compact=self.width()<1120
        if hasattr(self,'columns'):
            self.columns.setDirection(QBoxLayout.TopToBottom if compact else QBoxLayout.LeftToRight)
            self.columns.setContentsMargins(32,30,32,30) if compact else self.columns.setContentsMargins(72,54,72,42)
            self.columns.setSpacing(24 if compact else 48)
            self.recent_panel.setMinimumWidth(0 if compact else 420);self.recent_panel.setMaximumWidth(16777215 if compact else 520)
