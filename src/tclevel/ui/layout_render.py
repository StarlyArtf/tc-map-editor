"""Native-coordinate UI measurement using original fonts and image resources."""
from pathlib import Path
import html
import re
from PySide6.QtCore import QRectF,QSizeF,QUrl
from PySide6.QtGui import QFont,QFontDatabase,QImage,QTextDocument,QColor,QTextOption,QGuiApplication
from .property_controls import discover_background_dir
from ..project import within,ProjectError
from ..metadata import display_value


_FONTS={}


class UIResources:
    def __init__(self,level,language='English'):
        self.level=level;self.language=language
        source=Path(level.project.source).parent/'asset' if level.project.source else None
        if not source or not source.is_dir():
            backgrounds=discover_background_dir(level.project.source);source=backgrounds.parent if backgrounds else None
        self.asset=source;self.font_available=False
    def image_path(self,relative):
        if not relative:return None
        filename=Path(relative)
        if filename.is_absolute():return None
        paths=[self.level.path/filename]
        shared=self.level.metadata.get('shared_data_folder','') if self.level.metadata else ''
        if shared:paths.append(self.level.project.campaign/shared/filename)
        paths.append(self.level.project.campaign/filename)
        for candidate in paths:
            try:
                path=within(candidate,self.level.project.campaign)
                if path.is_file():return path
            except ProjectError:continue
        return None
    def font(self,size=33,bold=False):
        prefix={'English':'NoroshiCode','简体中文':'NotoSansSC','繁體中文':'NotoSansTC','日本語':'NotoSansJP'}.get(self.language,'NoroshiCode')
        path=self.asset/'font'/f'{prefix}_{"Bold" if bold else "Regular"}.ttf' if self.asset else None
        family='Consolas'
        if path and path.is_file():
            key=str(path)
            if key not in _FONTS:
                identity=QFontDatabase.addApplicationFont(key);families=QFontDatabase.applicationFontFamilies(identity);_FONTS[key]=families[0] if families else None
            if _FONTS[key]:family=_FONTS[key];self.font_available=True
        font=QFont(family)
        # Noroshi glyph extents were calibrated against unpatched 2.1.334 at
        # sizes 27 and 60. Qt and the native rasterizer still differ in AA.
        if self.font_available and prefix=='NoroshiCode':
            dpi=QGuiApplication.primaryScreen().logicalDotsPerInchY() if QGuiApplication.primaryScreen() else 96
            font.setPointSizeF(max(1,size*.95)*72/dpi);font.setHintingPreference(QFont.PreferNoHinting)
        else:font.setPixelSize(max(1,round(size)))
        font.setBold(bold);return font
    def icon(self,kind):
        name={'T':'ON','F':'OFF','Z':'Z','_1':'ON','_0':'OFF','_z':'Z','E':'E'}.get(kind)
        if self.asset and name:
            path=self.asset/'bbcode'/f'{name}.png'
            if path.exists():return QImage(str(path))
        return QImage()


def rich_document(text,size,resources,color='#ece9dc',bold=False,default_align='left'):
    document=QTextDocument();document.setDocumentMargin(0);document.setDefaultFont(resources.font(size,bold))
    text=str(display_value(text));alignment=default_align
    matches=re.findall(r'\[(left|right|center)\]',text)
    if matches:alignment=matches[-1]
    body=html.escape(text)
    for tag in ['left','right','center']:body=body.replace(f'[{tag}]','').replace(f'[/{tag}]','')
    body=re.sub(r'\[color=(#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?|[A-Za-z]+)\]',r'<span style="color:\1">',body).replace('[/color]','</span>')
    for tag in ['b','i','u']:body=body.replace(f'[{tag}]',f'<{tag}>').replace(f'[/{tag}]',f'</{tag}>')
    for tag in ['T','F','Z','_1','_0','_z','E']:
        image=resources.icon(tag)
        if not image.isNull():
            uri=QUrl('tcicon://'+tag);document.addResource(QTextDocument.ImageResource,uri,image)
            # Native state icons scale with the font; original textures are 30 px.
            edge=size*30/27
            body=body.replace(f'[{tag}]',f'<img src="{uri.toString()}" width="{edge}" height="{edge}" />')
        else:
            replacement={'T':'●','F':'○','Z':'●','_1':'1','_0':'0','_z':'Z','E':'!'}.get(tag,tag)
            body=body.replace(f'[{tag}]',replacement)
    body=body.replace('\n','<br/>')
    document.setHtml(f'<div style="color:{color}; margin:0; padding:0; white-space:pre-wrap; text-align:{alignment}">{body}</div>')
    option=document.defaultTextOption();option.setWrapMode(QTextOption.NoWrap);document.setDefaultTextOption(option);document.setTextWidth(-1)
    return document,alignment


def css_color(value,default='#ece9dc'):
    if type(value) is int:return f'rgba({value>>24&255},{value>>16&255},{value>>8&255},{(value&255)/255:.3f})'
    return value if isinstance(value,str) and QColor(value).isValid() else default

class WidgetRendering:
    def __init__(self,widget,resources,preview=None):
        self.widget=widget;self.resources=resources;self.documents=[];self.image=QImage();self.missing=False
        size=widget.get('size',33);bold=widget.get('font','normal') in {'bold','font_bold'}
        color=css_color(widget.get('color','#ece9dc'))
        if widget.kind=='image':
            path=resources.image_path(widget.get('file',''));self.image=QImage(str(path)) if path else QImage()
            self.missing=self.image.isNull();width,height=(self.image.width(),self.image.height()) if not self.missing else (160,100)
        elif widget.kind=='table':
            rows=widget.rows;count=max((len(row) for row in rows),default=0);widths=[0.0]*count;heights=[];documents=[]
            for row in rows:
                line=[]
                for column,value in enumerate(row):
                    cell_color=css_color(widget.get('color_row_header','#E49F44')) if column==0 else color
                    cell_size=widget.get('size_row_header',size) if column==0 else size
                    document,align=rich_document(value,cell_size,resources,cell_color,bold,'right' if column==0 else 'left')
                    widths[column]=max(widths[column],document.idealWidth());line.append((document,align))
                heights.append(max((d.size().height() for d,_ in line),default=size));documents.append(line)
            gap_x=widget.get('spacing_x',18);gap_y=widget.get('spacing_y',0);y=0
            for row,line in enumerate(documents):
                x=0
                for column,(document,align) in enumerate(line):
                    document.setTextWidth(widths[column]);self.documents.append((document,QRectF(x,y,widths[column],heights[row])));x+=widths[column]+gap_x
                y+=heights[row]+gap_y
            width=sum(widths)+gap_x*max(0,count-1);height=max(size,y-gap_y)
        else:
            key='default_text' if widget.kind=='disassembly_text_description' else 'text'
            text=preview if preview is not None else widget.get(key,f'未知控件：{widget.kind}')
            document,_=rich_document(text,size,resources,color,bold)
            if widget.kind=='disassembly_text_description':
                option=document.defaultTextOption();option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere);document.setDefaultTextOption(option);document.setTextWidth(widget.get('width',1000))
            width=max(10,document.size().width());height=max(10,document.size().height());self.documents.append((document,QRectF(0,0,width,height)))
        horizontal={'left':0,'center':.5,'right':1}.get(widget.get('h_align','center'),.5)
        vertical={'top':0,'middle':.5,'bottom':1}.get(widget.get('v_align','middle'),.5)
        self.rect=QRectF(-width*horizontal,-height*vertical,width,height)
    def paint(self,painter):
        if self.widget.kind=='image' and not self.missing:painter.drawImage(self.rect,self.image);return
        painter.save();painter.translate(self.rect.topLeft())
        for document,rect in self.documents:
            painter.save();painter.translate(rect.topLeft());document.drawContents(painter);painter.restore()
        painter.restore()
