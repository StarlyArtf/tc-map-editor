"""Read-only dialogue mockups using locally installed game resources."""
from dataclasses import dataclass
from pathlib import Path
import re
from PySide6.QtCore import Qt,QRect,QRectF,QSize,Signal
from PySide6.QtGui import QColor,QPainter,QPixmap,QTextOption,QTextBlockFormat,QTextCursor,QPen,QPainterPath,QIcon
from PySide6.QtWidgets import (QDialog,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QListWidget,
    QPushButton,QTextBrowser,QFileDialog,QSpinBox,QDoubleSpinBox)
from .layout_render import UIResources,rich_document
from .window_chrome import EditorDialog
from .message_box import EditorMessageBox


@dataclass(frozen=True)
class DialogueLine:
    speaker:str
    text:str
    localization_key:str|None=None
    unsupported:bool=False


def discover_dialogue_assets(level,views):
    roots=[]
    for value in (views.get('dialogue_asset_dir'),views.get('background_dir'),level.project.config.get('compiler_game'),level.project.config.get('compiler_dir'),level.project.source):
        if value:
            root=Path(value);roots.extend((root,root/'asset',root.parent/'asset',root.parent))
    for root in roots:
        if (root/'dialogue').is_dir():return root
    return None


NATIVE_SPEAKERS=('mentor_centered','mentor_left','mentor_smile','info_centered','info_left')


def native_mentor_layout(width,height,ui_scale,portrait_aspect):
    """Port of mentor.build in game 2.1.334, VA 0x1403e0040.

    Coordinates are popup-local, including the title bar. Keep transparent
    portrait margins: cropping the original texture changes the native size.
    See docs/ux-audit-2026-10-30/game-dialogue-layout-evidence.md.
    """
    s=ui_scale;m=10*s;title=34*s
    image_height=max(1,.9*height-title-m);image_width=image_height*portrait_aspect
    return {
        'portrait':QRectF(0,height-image_height,image_width,image_height),
        'separator':QRectF(image_width+1.1*m,title+5*m,.2*m,max(0,height-title-10*m)),
        'text':QRectF(image_width+5*m,title+3*m,max(1,width-image_width-10*m),max(1,height-40*s-9*m-title)),
        'button':QRectF((width+image_width-150*s)/2,height-40*s-3*m,150*s,40*s),
        'title':QRectF(0,0,width,.95*title+m),
    }


def dialogue_document(text,size,resources,alignment='left',line_height=None):
    # Only substitute native presentation tags. rich_document escapes all HTML;
    # manual links become underlined labels rather than active external URLs.
    text=re.sub(r'\[link=[^\]]*\](.*?)\[/link\]',lambda m:'[color=#5bcafe]'+m[1]+'[/color]',text,flags=re.S)
    text=text.replace('[tip]','\n提示：').replace('[/tip]','')
    # The game wraps mentor_centered text in [center]...[/center]. Inner
    # alignment scopes override that block and restore it on closing.
    text=re.sub(r'(?m)^[ \t]*(\[/?(?:left|center|right)\])[ \t]*\r?\n',r'\1',text)
    stack=[alignment];lines=[['',alignment]]
    for part in re.split(r'(\[/?(?:left|center|right)\])',text):
        if re.fullmatch(r'\[/?(?:left|center|right)\]',part):
            if part.startswith('[/'):
                if len(stack)>1:stack.pop()
                if not lines[-1][0]:lines[-1][1]=stack[-1]
            else:stack.append(part[1:-1]);lines[-1][1]=stack[-1]
        else:
            fragments=part.split('\n');lines[-1][0]+=fragments[0]
            for fragment in fragments[1:]:lines.append([fragment,stack[-1]])
    document,_=rich_document('\n'.join(line for line,_ in lines),size,resources,default_align=alignment,color='#ffffff')
    if resources.language!='English' and resources.asset:
        latin=UIResources(resources.level);latin.asset=resources.asset
        font=resources.font(size);font.setFamilies([latin.font(size).family(),font.family()]);document.setDefaultFont(font)
    # Convert explicit line breaks to paragraphs without losing character
    # formatting, so scoped alignment survives wrapping and mixed colours.
    for position in range(document.characterCount()-1,-1,-1):
        if document.characterAt(position)=='\u2028':
            cursor=QTextCursor(document);cursor.setPosition(position);cursor.setPosition(position+1,QTextCursor.KeepAnchor);cursor.insertBlock()
    option=document.defaultTextOption();option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere);document.setDefaultTextOption(option)
    block=document.begin()
    for _,align in lines:
        if not block.isValid():break
        cursor=QTextCursor(block);fmt=block.blockFormat();fmt.setAlignment({'left':Qt.AlignLeft,'center':Qt.AlignHCenter,'right':Qt.AlignRight}[align])
        if line_height:fmt.setLineHeight(line_height,QTextBlockFormat.FixedHeight.value)
        cursor.setBlockFormat(fmt);block=block.next()
    return document


class DialogueStage(QWidget):
    continue_requested=Signal()
    close_requested=Signal()
    def __init__(self,resources,parent=None):
        super().__init__(parent);self.resources=resources;self.line=None;self.layout_kind='mentor';self.portrait_source=QPixmap();self.text_document=None
        self.popup_width=1508;self.popup_height=894;self.ui_scale=4/3;self.native_layout={};self.is_last=False
        self.setMinimumSize(420,260)
        self.portrait=QLabel(self);self.portrait.setAlignment(Qt.AlignCenter);self.portrait.setWordWrap(True)
        self.portrait.setStyleSheet('background:transparent;color:#b5c3d8;font-size:18px;')
        self.role_label=QLabel(self);self.role_label.hide()
        self.text_view=QTextBrowser(self);self.text_view.setOpenExternalLinks(False);self.text_view.setOpenLinks(False)
        self.text_view.setStyleSheet('QTextBrowser {background:transparent;border:none;padding:0;color:#ffffff;}');self.text_view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.text_view.setAccessibleName('对话效果预览文本')
        self.continue_button=QPushButton(self);self.continue_button.clicked.connect(self.continue_requested)
        self.close_button=QPushButton(self);self.close_button.setAccessibleName('关闭对话预览');self.close_button.clicked.connect(self.close_requested)
        self.status='';self.reload_resources()
    def reload_resources(self):
        if self.resources.asset:
            # Role captions stay Chinese even when the dialogue uses English.
            ui_resources=UIResources(self.resources.level,'简体中文');ui_resources.asset=self.resources.asset;ui_resources.font(13)
            self.close_button.setIcon(QIcon(str(self.resources.asset/'dialogue/close.png')))
        if self.line:self.set_line(self.line)
        self.update()
    def set_line(self,line,is_last=False):
        self.line=line;speaker=line.speaker
        self.is_last=is_last;self.continue_button.setText('关闭' if is_last else '继续')
        self.layout_kind='mentor' if speaker in NATIVE_SPEAKERS[:3] else 'info'
        self.text_alignment='center' if speaker in {'mentor_centered','info_centered'} else 'left'
        self.role_label.setText(speaker)
        self.portrait_source=QPixmap();self.portrait.clear();self.status=''
        candidates=['mentor_smile.png'] if speaker=='mentor_smile' else ['mentor_neutral.png'] if self.layout_kind=='mentor' else []
        if self.resources.asset:
            for name in candidates:
                image=QPixmap(str(self.resources.asset/'dialogue'/name))
                if not image.isNull():self.portrait_source=image;break
        if speaker not in NATIVE_SPEAKERS:self.status='未知角色或特殊对话类型，未确认其游戏布局；当前仅展示文本。'
        elif self.layout_kind!='info' and self.portrait_source.isNull():self.status='未找到该角色的原版立绘，当前显示占位。'
        unimplemented=sorted(set(re.findall(r'\[/?(box|large|small|table|img)(?:\]|=)',line.text)))
        if unimplemented:self.status+=' 尚未复现的格式标记：'+', '.join(unimplemented)+'。'
        if line.unsupported:self.status='未识别的对话条目，仅展示原文。'
        self.portrait.setVisible(self.layout_kind!='info')
        if self.portrait_source.isNull():self.portrait.setText('导师\n角色立绘占位')
        self.layout_preview();self.update()
    def scene_rect(self):
        scale=min(self.width()/self.popup_width,self.height()/self.popup_height)
        return QRect(round((self.width()-self.popup_width*scale)/2),round((self.height()-self.popup_height*scale)/2),round(self.popup_width*scale),round(self.popup_height*scale))
    def layout_preview(self):
        if not self.line:return
        scene=self.scene_rect();scale=scene.width()/self.popup_width;s=self.ui_scale
        aspect=self.portrait_source.width()/self.portrait_source.height() if not self.portrait_source.isNull() else 1828/2947
        self.native_layout=native_mentor_layout(self.popup_width,self.popup_height,s,aspect)
        if self.layout_kind=='info':
            # info.build, VA 0x1403e1bb0: 10s margins, 34s title,
            # 150s x 40s button, no mentor column or vertical centering.
            self.native_layout['text']=QRectF(10*s,44*s,self.popup_width-20*s,max(1,self.popup_height-104*s))
            self.native_layout['button']=QRectF((self.popup_width-150*s)/2,self.popup_height-50*s,150*s,40*s)
        def box(rect):return QRect(round(scene.x()+rect.x()*scale),round(scene.y()+rect.y()*scale),round(rect.width()*scale),round(rect.height()*scale))
        portrait=box(self.native_layout['portrait']);self.portrait.setGeometry(portrait)
        self.text_view.setGeometry(box(self.native_layout['text']));self.continue_button.setGeometry(box(self.native_layout['button']))
        self.close_button.setGeometry(box(QRectF(self.popup_width-37*s,7*s,30*s,30*s)))
        self.close_button.setIconSize(QSize(round(30*s*scale),round(30*s*scale)))
        self.close_button.setStyleSheet(f'QPushButton {{background:#b93c3c;border:none;border-radius:{9*s*scale}px;color:white;padding:0;}} QPushButton:hover {{background:#ff9393;}}')
        self.close_button.setText('×' if self.close_button.icon().isNull() else '')
        self.continue_button.setStyleSheet(f'QPushButton {{background:#3d4980;color:white;border:none;border-radius:{10*s*scale}px;font-size:{20*s*scale}px;font-weight:700;padding:0;}} QPushButton:hover {{background:#5264a5;}}')
        if not self.portrait_source.isNull():self.portrait.setPixmap(self.portrait_source.scaled(portrait.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
        # Qt font metrics differ from the game's 45 px atlas scaled by s/1.6667.
        # Calibrate glyph size against the supplied Chinese screenshot; retain
        # its native line advance (font + item spacing) separately.
        size=max(1,26*s*.75*scale);text=self.line.text or '（此条对话没有文本）'
        document=dialogue_document(text,size,self.resources,self.text_alignment,37*s*scale)
        # Install the replacement before releasing the old externally-owned doc.
        old=self.text_document;self.text_view.setDocument(document);self.text_document=document
        document.setTextWidth(self.text_view.viewport().width())
        padding=max(0,(self.text_view.viewport().height()-document.size().height())/2) if self.layout_kind=='mentor' else 0
        frame=document.rootFrame();fmt=frame.frameFormat();fmt.setTopMargin(padding);frame.setFrameFormat(fmt)
        self.text_view.verticalScrollBar().setValue(0)
    def resizeEvent(self,event):super().resizeEvent(event);self.layout_preview()
    def paintEvent(self,event):
        painter=QPainter(self);painter.setRenderHint(QPainter.Antialiasing);painter.fillRect(self.rect(),QColor('#171923'));scene=self.scene_rect()
        scale=scene.width()/self.popup_width;radius=10*self.ui_scale*scale
        shape=QPainterPath();shape.addRoundedRect(QRectF(scene).adjusted(1,1,-1,-1),radius,radius)
        painter.save();painter.setClipPath(shape);painter.fillRect(scene,QColor('#303036'))
        painter.fillRect(QRectF(scene.x(),scene.y(),scene.width(),42.3*self.ui_scale*scale),QColor('#3d4980'))
        if self.layout_kind=='mentor' and self.native_layout:
            r=self.native_layout['separator'];painter.fillRect(QRectF(scene.x()+r.x()*scale,scene.y()+r.y()*scale,r.width()*scale,r.height()*scale),QColor('#404040'))
        painter.restore();painter.setPen(QPen(QColor('#000000'),max(1,2*self.ui_scale*scale)));painter.drawPath(shape)


class DialoguePreviewDialog(EditorDialog):
    def __init__(self,level,lines,mode='dialogue',selected=0,views=None,parent=None):
        super().__init__(parent);self.level=level;self.lines=tuple(lines);self.mode=mode;self.views=views if views is not None else {};self.current_index=-1
        self.setWindowTitle(f'关卡对话预览 · {level.title}');self.resize(1180,760);self.setMinimumSize(760,480)
        self.resources=UIResources(level);assets=discover_dialogue_assets(level,self.views)
        if assets:self.resources.asset=assets
        layout=QVBoxLayout(self.content);head=QHBoxLayout();title=QLabel(('进入关卡的对话' if mode=='dialogue' else '完成后的对话')+' · 游戏对话预览');head.addWidget(title,1)
        resources_button=QPushButton('选择游戏资源目录…')
        resources_button.setToolTip('自动识别不到素材时，可选择游戏根目录或 asset 目录，加载对话立绘、字体和关闭图标。')
        resources_button.clicked.connect(self.choose_resources);head.addWidget(resources_button);layout.addLayout(head)
        content=QHBoxLayout();self.entries=QListWidget();self.entries.setAccessibleName('对话预览条目');self.entries.setMinimumWidth(150);self.entries.setMaximumWidth(220)
        for i,line in enumerate(self.lines):
            self.entries.addItem(f'{i+1}. {line.speaker}');self.entries.item(i).setToolTip(line.text)
        content.addWidget(self.entries);self.stage=DialogueStage(self.resources);content.addWidget(self.stage,1);layout.addLayout(content,1)
        self.stage.continue_requested.connect(self.advance);self.stage.close_requested.connect(self.accept)
        dimensions=QHBoxLayout();dimensions.addWidget(QLabel('游戏对话框尺寸'))
        self.width_spin=QSpinBox();self.width_spin.setRange(480,3840);self.width_spin.setValue(1508);dimensions.addWidget(self.width_spin)
        dimensions.addWidget(QLabel('×'));self.height_spin=QSpinBox();self.height_spin.setRange(300,2160);self.height_spin.setValue(894);dimensions.addWidget(self.height_spin)
        dimensions.addWidget(QLabel('UI 缩放'));self.scale_spin=QDoubleSpinBox();self.scale_spin.setRange(50,250);self.scale_spin.setDecimals(2);self.scale_spin.setSuffix('%');self.scale_spin.setValue(400/3);dimensions.addWidget(self.scale_spin);dimensions.addStretch();layout.addLayout(dimensions)
        for spin in (self.width_spin,self.height_spin,self.scale_spin):spin.valueChanged.connect(self.update_dimensions)
        row=QHBoxLayout();self.previous_button=QPushButton('上一条');self.previous_button.clicked.connect(lambda:self.entries.setCurrentRow(self.current_index-1));row.addWidget(self.previous_button)
        self.counter=QLabel();row.addWidget(self.counter);self.next_button=QPushButton('下一条');self.next_button.clicked.connect(lambda:self.entries.setCurrentRow(self.current_index+1));row.addWidget(self.next_button);row.addStretch()
        export=QPushButton('保存效果图…');export.clicked.connect(self.export_image);row.addWidget(export);close=QPushButton('关闭');close.clicked.connect(self.accept);row.addWidget(close);layout.addLayout(row)
        self.entries.currentRowChanged.connect(self.show_line)
        if lines:self.entries.setCurrentRow(min(max(0,selected),len(lines)-1))
        else:self.previous_button.setEnabled(False);self.next_button.setEnabled(False);self.counter.setText('0 / 0')
    def show_line(self,index):
        if not 0<=index<len(self.lines):return
        self.current_index=index;line=self.lines[index]
        self.resources.language='简体中文' if re.search(r'[\u3400-\u9fff]',line.text) else 'English'
        self.stage.set_line(line,index+1==len(self.lines));self.stage.setToolTip(self.stage.status)
        self.counter.setText(f'{index+1} / {len(self.lines)}');self.previous_button.setEnabled(index>0);self.next_button.setEnabled(index+1<len(self.lines))
    def advance(self):
        if self.current_index+1<len(self.lines):self.entries.setCurrentRow(self.current_index+1)
        else:self.accept()
    def update_dimensions(self):
        self.stage.popup_width=self.width_spin.value();self.stage.popup_height=self.height_spin.value();self.stage.ui_scale=self.scale_spin.value()/100
        self.stage.layout_preview();self.stage.update()
    def choose_resources(self):
        directory=QFileDialog.getExistingDirectory(self,'选择游戏目录或 asset 资源目录',str(self.resources.asset or self.level.project.source or ''))
        if not directory:return
        root=Path(directory);asset=next((p for p in (root,root/'asset',root.parent) if (p/'dialogue').is_dir()),None)
        if asset is None:
            EditorMessageBox.warning(self,'资源目录无效','没有找到对话立绘目录，请选择游戏根目录或包含 dialogue 文件夹的 asset 目录。');return
        self.resources.asset=asset;self.views['dialogue_asset_dir']=str(asset);self.stage.reload_resources();self.show_line(self.current_index)
    def save_image(self,path):return self.stage.grab().save(str(path),'PNG')
    def export_image(self):
        path,_=QFileDialog.getSaveFileName(self,'保存当前对话效果图',f'{self.level.id}-{self.current_index+1}.png','PNG 图片 (*.png)')
        if path and not self.save_image(path):EditorMessageBox.warning(self,'保存效果图失败','图片保存失败，请选择可写的路径。')
