"""Readable property selectors. Game assets are read in place, never bundled."""
from pathlib import Path
from ..game_assets import installed_game_directories
from PySide6.QtCore import Qt,QSize,Signal,QPointF,QByteArray,QBuffer,QIODevice
from PySide6.QtGui import QBrush,QColor,QIcon,QPainter,QPixmap,QPolygonF
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
                              QComboBox,QInputDialog,QFileDialog,QSizePolicy,QLineEdit)
from .theme import theme_color,style_combobox_options


BACKGROUND_NAMES={0:'斜纹',1:'六边形',2:'卷曲花纹',3:'几何拼纹',4:'折线',
                  5:'波纹',6:'方格',7:'深灰纯色',8:'蓝灰纯色'}


class ChoiceComboBox(QComboBox):
    """Keep the arrow legible with the dark palette on native and offscreen Qt."""
    def __init__(self,parent=None):
        super().__init__(parent);style_combobox_options(self)
    def paintEvent(self,event):
        super().paintEvent(event)
        painter=QPainter(self);painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen);painter.setBrush(theme_color('#c3d8e8' if self.isEnabled() else '#718095',self))
        owner=self;factor=None
        while owner is not None and factor is None:
            factor=owner.property('editorScale');owner=owner.parentWidget()
        factor=factor or 1
        x,y=self.width()-17*factor,self.height()/2
        painter.drawPolygon(QPolygonF([QPointF(x-5*factor,y-2*factor),QPointF(x+5*factor,y-2*factor),QPointF(x,y+3*factor)]))
        painter.end()


class IntegerLineEdit(QLineEdit):
    def __init__(self,minimum,maximum,title,parent=None):
        super().__init__(parent);self.minimum=minimum;self.maximum=maximum;self.title=title
    def setValue(self,value):self.setText(str(int(value)))
    def value(self):
        text=self.text().strip()
        try:
            value=int(text,10)
        except ValueError as error:
            raise ValueError(f'{self.title}请输入 {self.minimum}–{self.maximum} 的整数。') from error
        if not self.minimum<=value<=self.maximum:
            raise ValueError(f'{self.title}请输入 {self.minimum}–{self.maximum} 的整数。')
        return value


def discover_background_dir(source='',extra=''):
    candidates=[]
    if extra:candidates.append(Path(extra))
    if source:
        root=Path(source)
        candidates.extend([root/'asset/backgrounds',root.parent/'asset/backgrounds',root/'backgrounds',root])
    candidates.extend(game/'asset/backgrounds' for game in installed_game_directories())
    for path in candidates:
        try:
            if path.is_dir() and any(p.stem.isdigit() for p in path.glob('*.png')):
                return path.resolve()
        except OSError:continue
    return None


class SizeSelector(QWidget):
    valueChanged=Signal(int)

    def __init__(self,parent=None):
        super().__init__(parent)
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(6)
        self.combo=ChoiceComboBox();self.combo.setObjectName('largeSelector');self.combo.setMinimumHeight(38)
        self.combo.setEditable(False);self.combo.setMaxVisibleItems(12)
        self.range_label=QLabel();self.range_label.setObjectName('muted');self.range_label.setWordWrap(True)
        self.feedback=QLabel();self.feedback.setWordWrap(True);self.feedback.setStyleSheet('color:#e3bb7a;')
        layout.addWidget(self.combo);layout.addWidget(self.range_label);layout.addWidget(self.feedback)
        self.lower_bound,self.upper_bound=1,256;self.last_value=64;self.level_id=''
        self.combo.currentIndexChanged.connect(self.selected)
        self.set_context('',64)

    def populate(self,value):
        presets=[32,64,128,192,255,256,384,512,700] if self.level_id=='main' else [16,30,32,48,55,64,96,128,192,255,256]
        presets=[n for n in presets if self.lower_bound<=n<=self.upper_bound]
        if value not in presets:presets.append(value)
        self.combo.blockSignals(True);self.combo.clear()
        for n in sorted(set(presets)):
            text=str(n)
            if n<self.lower_bound or n>self.upper_bound:text+='（原始值，超出范围）'
            elif n==700 and self.level_id=='main':text+='（原版地图）'
            elif n==self.upper_bound:text+='（当前上限）'
            self.combo.addItem(text,n)
        self.combo.addItem('自定义尺寸…',None)
        self.combo.setCurrentIndex(self.combo.findData(value));self.combo.blockSignals(False)
        self.last_value=value

    def set_context(self,level_id,value):
        self.level_id=level_id;self.lower_bound=1;self.upper_bound=700 if level_id=='main' else 256
        self.range_label.setText('关卡地图：1–700（当前已验证范围）' if level_id=='main' else '普通关卡可用范围：1–256')
        self.range_label.setToolTip('普通关卡按原版自动布线路径的尺寸限制设置；main 地图保留原版 700 的已验证用法。不是配置字段的理论存储上限。')
        self.populate(int(value))
        if not self.lower_bound<=value<=self.upper_bound:
            self.feedback.setText('原始值超出当前范围，已保留；重新选择尺寸时会限制到边界。')
        else:self.feedback.clear()
        self.feedback.setVisible(bool(self.feedback.text()))

    def value(self):return self.last_value

    def setValue(self,raw):
        try:
            value=int(str(raw).strip())
        except (ValueError,TypeError):
            self.feedback.setText(f'请输入整数（{self.lower_bound}–{self.upper_bound}）。')
            self.feedback.show();self.populate(self.last_value);return
        clamped=max(self.lower_bound,min(self.upper_bound,value))
        self.populate(clamped)
        self.feedback.setText(f'输入 {value} 超出 {self.lower_bound}–{self.upper_bound}，已饱和为 {clamped}。' if value!=clamped else '')
        self.feedback.setVisible(bool(self.feedback.text()))
        self.valueChanged.emit(clamped)

    def selected(self,index):
        value=self.combo.itemData(index)
        if value is None:
            text,ok=QInputDialog.getText(self,'自定义编辑区域大小',
                f'可用范围：{self.lower_bound}–{self.upper_bound}\n超出范围会提示并取最近的边界值。',text=str(self.last_value))
            if ok:self.setValue(text)
            else:self.populate(self.last_value)
        else:self.setValue(value)


class BackgroundSelector(QWidget):
    valueChanged=Signal(int)

    def __init__(self,parent=None):
        super().__init__(parent);self.project=None;self.directory=None;self.custom_pixmaps={}
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(8)
        self.combo=ChoiceComboBox();self.combo.setObjectName('backgroundSelector');self.combo.setEditable(False)
        self.combo.setIconSize(QSize(84,44));self.combo.setMinimumHeight(54);self.combo.setMaxVisibleItems(9)
        self.combo.view().setMinimumWidth(300);self.combo.view().setStyleSheet('QListView::item { min-height:54px; padding:6px; }')
        layout.addWidget(self.combo)
        self.preview=QLabel('尚未加载原版背景图片');self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(126);self.preview.setMaximumHeight(126)
        self.preview.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.preview.setStyleSheet('background:#17212e; border:1px solid #425369; border-radius:5px; color:#91a2ba;')
        layout.addWidget(self.preview)
        self.info=QLabel();self.info.setObjectName('muted');self.info.setWordWrap(True);layout.addWidget(self.info)
        self.browse=QPushButton('更换背景资源目录');self.browse.clicked.connect(self.choose_directory);layout.addWidget(self.browse)
        self.add_custom=QPushButton('添加自定义资源');self.add_custom.clicked.connect(self.choose_custom_files);layout.addWidget(self.add_custom)
        self.combo.currentIndexChanged.connect(self.selected)
        self.fill(5)

    @staticmethod
    def tile(path,size,thumbnail=False):
        source=path if isinstance(path,QPixmap) else QPixmap(str(path))
        if source.isNull():return QPixmap()
        if thumbnail:source=source.scaledToHeight(size.height(),Qt.SmoothTransformation)
        target=QPixmap(size);target.fill(Qt.transparent)
        painter=QPainter(target);painter.fillRect(target.rect(),QBrush(source));painter.end()
        return target

    def fill(self,value):
        self.combo.blockSignals(True);self.combo.clear()
        ids=list(BACKGROUND_NAMES)
        custom=self.project.views.get('custom_backgrounds',{}) if self.project else {}
        ids.extend(sorted(int(n) for n in custom if int(n) not in ids))
        if value not in ids:ids.append(value)
        for n in ids:
            source=self.image_pixmap(n)
            thumbnail=self.tile(source,QSize(84,44),thumbnail=True) if not source.isNull() else QPixmap()
            title=f'自定义 · {custom[str(n)]["name"]}' if str(n) in custom else BACKGROUND_NAMES.get(n,'未识别背景')
            self.combo.addItem(QIcon(thumbnail),f'{title}  /  {n}',n)
            path=self.image_path(n)
            if path:self.combo.setItemData(self.combo.count()-1,str(path),Qt.ToolTipRole)
        self.combo.setCurrentIndex(self.combo.findData(value));self.combo.blockSignals(False);self.refresh_preview()

    def set_context(self,project,value):
        self.project=project
        self.custom_pixmaps.clear()
        self.directory=discover_background_dir(project.source,project.views.get('background_dir',''))
        self.fill(value)

    def image_path(self,value=None):
        if self.directory:
            path=self.directory/f'{self.value() if value is None else value}.png'
            if path.is_file():return path
        return None

    def image_pixmap(self,value=None):
        value=self.value() if value is None else value
        custom=self.project.views.get('custom_backgrounds',{}) if self.project else {}
        if str(value) in custom:
            if value not in self.custom_pixmaps:
                pixmap=QPixmap();pixmap.loadFromData(QByteArray.fromBase64(custom[str(value)]['png'].encode('ascii')),'PNG')
                self.custom_pixmaps[value]=pixmap
            return self.custom_pixmaps[value]
        path=self.image_path(value)
        return QPixmap(str(path)) if path else QPixmap()

    def value(self):
        value=self.combo.currentData()
        return int(value) if value is not None else 5

    def setValue(self,value):
        index=self.combo.findData(value)
        if index<0:self.fill(value)
        else:self.combo.setCurrentIndex(index)

    def refresh_preview(self):
        source=self.image_pixmap()
        if not source.isNull():
            pixmap=self.tile(source,QSize(max(200,self.preview.width()-2),124))
            if not pixmap.isNull():
                self.preview.setPixmap(pixmap)
                custom=self.project.views.get('custom_backgrounds',{}) if self.project else {}
                if str(self.value()) in custom:
                    self.info.setText(f'自定义背景：{custom[str(self.value())]["name"]}\n随预览工程保存；原版资源导出尚未接入。')
                    self.info.setToolTip('自定义图片独立添加，原有背景选项保留。')
                else:
                    path=self.image_path();self.info.setText(f'背景图片：{path.name}');self.info.setToolTip(str(path))
                return
        self.preview.clear();self.preview.setText('尚未加载原版背景图片')
        self.info.setText('请选择原版游戏目录或 asset/backgrounds 目录，以显示真实图片。')

    def selected(self,index):
        self.refresh_preview();self.valueChanged.emit(self.value())

    def choose_directory(self):
        path=QFileDialog.getExistingDirectory(self,'更换背景资源目录（也可选择游戏根目录）')
        if not path:return
        root=Path(path)
        candidates=[root/'asset/backgrounds',root.parent/'asset/backgrounds',root/'backgrounds',root]
        found=next((p.resolve() for p in candidates if p.is_dir() and any(f.stem.isdigit() for f in p.glob('*.png'))),None)
        if not found:
            self.info.setText('该目录中没有找到编号背景图片，请选择游戏目录或 asset/backgrounds。');return
        self.directory=found
        if self.project:self.project.views['background_dir']=str(found)
        value=self.value();self.fill(value);self.valueChanged.emit(value)

    def choose_custom_files(self):
        paths,_=QFileDialog.getOpenFileNames(self,'添加自定义背景资源','','背景图片 (*.png *.jpg *.jpeg *.bmp *.webp)')
        if paths:self.add_custom_files(paths)

    def add_custom_files(self,paths):
        if not self.project:
            self.info.setText('请先打开一个预览工程。');return 0
        added=0;failed=[];value=self.value()
        custom=self.project.views.get('custom_backgrounds',{})
        used=set(BACKGROUND_NAMES)|{int(n) for n in custom}|{level.background for level in self.project.levels}
        for path in paths:
            pixmap=QPixmap(str(path))
            if pixmap.isNull():failed.append(Path(path).name);continue
            data=QByteArray();buffer=QBuffer(data);buffer.open(QIODevice.WriteOnly)
            saved=pixmap.save(buffer,'PNG');buffer.close()
            if not saved:failed.append(Path(path).name);continue
            value=9
            while value in used:value+=1
            custom[str(value)]={'name':Path(path).stem,'png':bytes(data.toBase64()).decode('ascii')}
            self.custom_pixmaps[value]=pixmap;used.add(value);added+=1
        if added:
            self.project.views['custom_backgrounds']=custom
            self.fill(value);self.valueChanged.emit(value)
        if failed:self.info.setText('无法读取背景图片：'+'、'.join(failed))
        return added

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'preview'):self.refresh_preview()
