"""Lossless native ui.txt blocks and token-span edits, without a Qt dependency."""
from dataclasses import dataclass,field
import copy
import re
from .metadata import tokenize,ValueParser,ParseError,Localized,Symbol,display_value,format_value


COMMON={'id','hidden'}
# Verified against the unmodified installed game, not its runtime script API.
ATTRIBUTES={'text':COMMON|{'x','y','v_align','text','size','color'},
    'image':COMMON|{'x','y','h_align','v_align','file'},
    'table':COMMON|{'x','y','h_align','v_align','size','color','spacing_x','spacing_y','full_history','_0','_1','_z','color_row_header','size_row_header'},
    'disassembly_text_description':COMMON|{'y','size','default_text','width'}}

def native_value(key,value):
    if key in {'h_align','v_align'}:
        choices={'left','center','right'} if key=='h_align' else {'top','middle','bottom'}
        if str(value) not in choices:raise ValueError('无效的原版对齐方式。')
        return Symbol(str(value))
    if key in {'color','color_row_header'} and (type(value) is not int or not 0<=value<=0xffffffff):
        raise ValueError('颜色必须是 0xRRGGBBAA 格式的 32 位无符号整数。')
    return value


def _tokens(source,start,end):
    try:tokens=tokenize(source[start:end])
    except ParseError as error:raise ParseError(error.reason,error.line+source.count('\n',0,start),error.column) from error
    line_offset=source.count('\n',0,start);last=source.rfind('\n',0,start);column_offset=start-last-1
    for token in tokens:
        if token.line==1:token.column+=column_offset
        token.line+=line_offset;token.start+=start;token.end+=start
    return tokens


def _find_marker(text,start,marker='['):
    quote=None;escaped=False;i=start
    while i<len(text):
        char=text[i]
        if quote:
            if char==quote and not escaped:quote=None
            escaped=bool(char=='\\' and quote=='"' and not escaped);i+=1;continue
        if text.startswith('//',i):
            newline=text.find('\n',i)
            if newline<0:return -1
            i=newline+1;continue
        if text.startswith(marker,i):return i
        if char in '"`':quote=char
        i+=1
    return -1


def _header_end(text,start):
    quote=None;escaped=False;depth=1
    for i in range(start+1,len(text)):
        char=text[i]
        if quote:
            if char==quote and not escaped:quote=None
            escaped=bool(char=='\\' and quote=='"' and not escaped);continue
        if char in '"`':quote=char
        elif char=='[':depth+=1
        elif char==']':
            depth-=1
            if not depth:return i+1
    raise ParseError('UI 声明缺少结束括号或字符串引号。',text.count('\n',0,start)+1)


@dataclass
class UIWidget:
    uid:str
    kind:str
    attrs:dict
    attr_spans:dict
    start:int
    header_end:int
    end:int
    rows:list=field(default_factory=list)
    cell_spans:list=field(default_factory=list)
    body_start:int=0
    body_end:int=0
    duplicate_spans:dict=field(default_factory=dict)
    @property
    def export_id(self):return self.get('id')
    @property
    def known(self):return self.kind in ATTRIBUTES
    def get(self,key,default=None):return display_value(self.attrs.get(key,default))


class UILayoutDocument:
    def __init__(self,text,widgets):self.text=text;self.widgets=widgets;self.history=[];self.future=[]
    @classmethod
    def parse(cls,text):
        widgets=[];cursor=0;seen=set()
        while True:
            start=_find_marker(text,cursor)
            if start<0:break
            end=_header_end(text,start)
            if text.startswith('[/',start):raise ParseError('没有对应开始声明的 UI 结束标记。',text.count('\n',0,start)+1)
            parser=ValueParser(_tokens(text,start+1,end-1),text);kind=str(parser.take('symbol').value);attrs={};spans={};duplicates={}
            while parser.pos<len(parser.tokens):
                key=parser.take('symbol');value=True;value_start=key.start;value_end=key.end
                if parser.pos<len(parser.tokens) and parser.tokens[parser.pos].kind=='=':
                    parser.take('=');value_start=parser.tokens[parser.pos].start if parser.pos<len(parser.tokens) else key.end
                    value=parser.value();value_end=parser.tokens[parser.pos-1].end
                name=str(key.value)
                if name in attrs:duplicates.setdefault(name,[]).append(spans[name])
                attrs[name]=value;spans[name]=(key.start,key.end,value_start,value_end)
            widget=UIWidget(f'widget_{len(widgets)}',kind,attrs,spans,start,end,end)
            widget.duplicate_spans=duplicates
            if kind=='table':
                close=_find_marker(text,end,'[/table]')
                if close<0:raise ParseError('table 缺少 [/table]。',text.count('\n',0,start)+1)
                widget.body_start=end;widget.body_end=close;widget.end=close+len('[/table]')
                body=ValueParser(_tokens(text,end,close),text);row=[];row_spans=[]
                while body.pos<len(body.tokens):
                    first=body.tokens[body.pos];value=body.value();last=body.tokens[body.pos-1]
                    row.append(value);row_spans.append((first.start,last.end))
                    comma=body.pos<len(body.tokens) and body.tokens[body.pos].kind==','
                    if comma:body.pos+=1
                    following=body.tokens[body.pos] if body.pos<len(body.tokens) else None
                    newline=following is None or '\n' in text[last.end:following.start]
                    if not comma and not newline:body.fail('表格单元格之间缺少逗号。',following)
                    if newline:widget.rows.append(row);widget.cell_spans.append(row_spans);row=[];row_spans=[]
                if row:widget.rows.append(row);widget.cell_spans.append(row_spans)
            elif kind not in ATTRIBUTES:
                close=_find_marker(text,end,f'[/{kind}]')
                if close>=0:widget.end=close+len(kind)+3
            identifier=widget.export_id
            if identifier:
                if not isinstance(identifier,str):raise ParseError('控件 id 必须是文本。',text.count('\n',0,start)+1)
                if identifier in seen:raise ParseError(f'重复控件 id：{identifier}',text.count('\n',0,start)+1)
                seen.add(identifier)
            for key,value in attrs.items():
                if key in {'x','y','size','spacing_x','spacing_y','width'} and (not isinstance(value,(int,float)) or isinstance(value,bool)):
                    raise ParseError(f'{key} 必须是数字。',text.count('\n',0,spans[key][0])+1)
                if key in {'hidden','full_history'} and not isinstance(value,bool):raise ParseError(f'{key} 必须是布尔值。',text.count('\n',0,start)+1)
            widgets.append(widget);cursor=widget.end
        return cls(text,widgets)
    def render(self):return self.text
    def widget(self,uid):
        for widget in self.widgets:
            if widget.uid==uid:return widget
        raise ValueError('UI 控件不存在。')
    def _load(self,text):
        parsed=self.parse(text);self.text,self.widgets=parsed.text,parsed.widgets
    def _commit(self,text):
        parsed=self.parse(text)
        if text==self.text:return
        self.history.append(self.text);self.future.clear();self.text,self.widgets=parsed.text,parsed.widgets
    def undo(self):
        if self.history:self.future.append(self.text);self._load(self.history.pop())
    def redo(self):
        if self.future:self.history.append(self.text);self._load(self.future.pop())
    def update_widget(self,uid,changes):
        widget=self.widget(uid);edits=[];insert=[]
        for key,value in changes.items():
            if key not in ATTRIBUTES.get(widget.kind,COMMON):raise ValueError(f'{widget.kind} 不支持可视化编辑属性 {key}。')
            value=native_value(key,value)
            previous=widget.attrs.get(key)
            if isinstance(previous,Localized) and isinstance(value,str):value=Localized(previous.key,value)
            if key in widget.attrs:
                if value==previous:continue
                for name_start,name_end,start,end in widget.duplicate_spans.get(key,[])+[widget.attr_spans[key]]:
                    if key in {'full_history','hidden'} and not value and (key=='full_history' or start==name_start):edits.append((name_start,end,''))
                    else:edits.append((start,end,format_value(value)))
            elif key=='full_history':
                if value:insert.append('full_history')
            else:insert.append(f'{key}={format_value(value)}')
        if insert:edits.append((widget.header_end-1,widget.header_end-1,' '+' '.join(insert)))
        text=self.text
        for start,end,value in sorted(edits,reverse=True):text=text[:start]+value+text[end:]
        self._commit(text);return self.widget(uid)
    def update_cell(self,uid,row,column,value):
        widget=self.widget(uid);previous=widget.rows[row][column]
        if isinstance(previous,Localized) and isinstance(value,str):value=Localized(previous.key,value)
        start,end=widget.cell_spans[row][column];self._commit(self.text[:start]+format_value(value)+self.text[end:])
    def set_rows(self,uid,rows):
        widget=self.widget(uid)
        if widget.kind!='table':raise ValueError('只有 table 支持单元格。')
        newline='\r\n' if '\r\n' in self.text else '\n'
        body=newline+newline.join(', '.join(format_value(v) for v in row) for row in rows)+newline
        self._commit(self.text[:widget.body_start]+body+self.text[widget.body_end:])
    def add_widget(self,kind,attrs=None,localize=None):
        if kind not in ATTRIBUTES:raise ValueError('不能创建未知原版 UI 控件。')
        attrs=dict(attrs or {});attrs.setdefault('id',self.unique_id(kind));attrs.setdefault('y',0)
        if 'x' in ATTRIBUTES[kind]:attrs.setdefault('x',0)
        if kind=='text':attrs.setdefault('text',localize('text','新的文本') if localize else '新的文本');attrs.setdefault('size',33)
        elif kind=='image':attrs.setdefault('file','image.png')
        elif kind=='table':attrs.setdefault('size',27)
        else:attrs.setdefault('default_text',localize('default_text','汇编说明') if localize else '汇编说明');attrs.setdefault('size',33);attrs.setdefault('width',1000)
        if set(attrs)-ATTRIBUTES[kind]:raise ValueError('声明包含该控件不支持的属性。')
        attrs={key:native_value(key,value) for key,value in attrs.items()}
        newline='\r\n' if '\r\n' in self.text else '\n'
        block='['+kind+' '+ ' '.join(key if key=='full_history' and value is True else f'{key}={format_value(value)}' for key,value in attrs.items())+']'+newline
        if kind=='table':
            cells=[localize(f'table[0][{index}]',value) if localize else value for index,value in enumerate(('项目','数值'))]
            block+=', '.join(format_value(value) for value in cells)+newline+'[/table]'+newline
        self._commit(self.text+('' if not self.text or self.text.endswith('\n') else newline)+block);return self.widgets[-1]
    def unique_id(self,prefix):
        used={widget.export_id for widget in self.widgets};index=1
        while f'{prefix}_{index}' in used:index+=1
        return f'{prefix}_{index}'
    def copy_widget(self,uid,new_localization_id=None):
        widget=self.widget(uid);block=self.text[widget.start:widget.end];copy_doc=self.parse(block)
        copy_doc.update_widget(copy_doc.widgets[0].uid,{'id':self.unique_id(widget.export_id or widget.kind)})
        if new_localization_id:
            identifiers=set()
            for copied in copy_doc.widgets:
                for value in copied.attrs.values():
                    if isinstance(value,Localized):identifiers.add(value.key)
                for row in copied.rows:
                    for value in row:
                        if isinstance(value,Localized):identifiers.add(value.key)
            mapping={identifier:new_localization_id(identifier) for identifier in identifiers}
            text=copy_doc.text
            for old,new in mapping.items():text=text.replace(old,new)
            copy_doc._load(text)
        newline='\r\n' if '\r\n' in self.text else '\n';self._commit(self.text+newline+copy_doc.render()+newline);return self.widgets[-1]
    def remove_widget(self,uid):
        widget=self.widget(uid);self._commit(self.text[:widget.start]+self.text[widget.end:])
    def reference_impacts(self,identifier,scripts):
        result=[]
        for file,text in scripts.items():
            for number,line in enumerate(text.splitlines(),1):
                code=line.split('//',1)[0]
                if 'ui_set_' not in code:continue
                if identifier and re.search(r'["`]'+re.escape(identifier)+r'(?:\[\d+\]\[\d+\])?["`]',code):result.append({'file':file,'line':number,'id':identifier,'dynamic':False})
                if re.search(r'ui_set_\w+\s*\(\s*(?!["`])\w',code) or re.search(r'ui_set_\w+\s*\(\s*`[^`]*\{',code):result.append({'file':file,'line':number,'id':identifier,'dynamic':True})
        return result
