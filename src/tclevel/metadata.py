"""Native declaration tokens and lossless span edits, shared with ui.txt."""
from dataclasses import dataclass
import json
import re
import copy


class ParseError(ValueError):
    def __init__(self,message,line=1,column=1):
        self.reason=message;self.line=line;self.column=column;super().__init__(f'第 {line} 行，第 {column} 列：{message}')


class Symbol(str):pass
class NativeMap(dict):pass


@dataclass
class Localized:
    key:str
    text:str


@dataclass
class Token:
    kind:str
    value:object
    start:int
    end:int
    line:int
    column:int


def tokenize(text):
    result=[];i=0;line=1;column=1
    while i<len(text):
        start=i;start_line=line;start_column=column;char=text[i]
        if char.isspace() or char=='\ufeff':
            if char=='\n':line+=1;column=1
            else:column+=1
            i+=1;continue
        if text.startswith('//',i):
            end=text.find('\n',i);end=len(text) if end<0 else end;column+=end-i;i=end;continue
        if char in '"`':
            quote=char;i+=1;escaped=False
            while i<len(text):
                if text[i]==quote and not escaped:break
                if text[i]=='\n':line+=1;column=0
                if quote=='"' and text[i]=='\\' and not escaped:escaped=True
                else:escaped=False
                i+=1;column+=1
            if i>=len(text):raise ParseError('字符串没有结束。',start_line,start_column)
            i+=1;column+=2;raw=text[start:i]
            if quote=='`':value=raw[1:-1]
            else:
                try:value=json.loads(raw)
                except ValueError as error:raise ParseError('字符串转义无效。',start_line,start_column) from error
            result.append(Token('string',value,start,i,start_line,start_column));continue
        match=re.match(r'-?(?:0[xX][0-9a-fA-F_]+|\d[\d_]*(?:\.\d+)?)',text[i:])
        if match:
            raw=match[0];clean=raw.replace('_','');value=float(clean) if '.' in clean else int(clean,16 if 'x' in clean.lower() else 10)
            i+=len(raw);column+=len(raw);result.append(Token('number',value,start,i,start_line,start_column));continue
        match=re.match(r'[A-Za-z_][A-Za-z_0-9.]*',text[i:])
        if match:
            raw=match[0];i+=len(raw);column+=len(raw);result.append(Token('symbol',Symbol(raw),start,i,start_line,start_column));continue
        if char in '=,:[](){};':
            i+=1;column+=1;result.append(Token(char,char,start,i,start_line,start_column));continue
        raise ParseError(f'无法识别的字符 {char!r}。',line,column)
    return result


class ValueParser:
    def __init__(self,tokens,text):self.tokens=tokens;self.text=text;self.pos=0
    def fail(self,message,token=None):
        token=token or (self.tokens[min(self.pos,len(self.tokens)-1)] if self.tokens else None)
        raise ParseError(message,token.line if token else 1,token.column if token else 1)
    def take(self,kind=None):
        if self.pos>=len(self.tokens):self.fail('声明没有结束。')
        token=self.tokens[self.pos]
        if kind and token.kind!=kind:self.fail(f'应为 {kind}。',token)
        self.pos+=1;return token
    def value(self):
        token=self.take()
        if token.kind in {'string','number'}:return token.value
        if token.kind=='symbol':
            if token.value in ('true','false'):return token.value=='true'
            return token.value
        if token.kind in {'[','(','{'}:
            closing={'[':']','(':')','{':'}'}[token.kind];values=[];pairs=[]
            while self.pos<len(self.tokens) and self.tokens[self.pos].kind!=closing:
                value=self.value()
                if token.kind=='{' or (token.kind=='[' and self.pos<len(self.tokens) and self.tokens[self.pos].kind==':'):
                    self.take(':');pairs.append((value,self.value()))
                else:values.append(value)
                if self.pos<len(self.tokens) and self.tokens[self.pos].kind==',':self.pos+=1
                elif self.pos>=len(self.tokens):self.fail(f'缺少 {closing}。',token)
                elif self.tokens[self.pos].kind!=closing and self.tokens[self.pos].line<=self.tokens[self.pos-1].line:self.fail('项目之间缺少逗号或换行。',token)
            if self.pos>=len(self.tokens):self.fail(f'缺少 {closing}。',token)
            self.take(closing)
            if token.kind=='{' or pairs:
                if values:self.fail('列表不能混合键值项与普通项。',token)
                return NativeMap(pairs) if token.kind=='[' else dict(pairs)
            if token.kind=='(':
                if len(values)==2 and isinstance(values[0],int) and isinstance(values[1],str):
                    key_token=self.tokens[next(i for i,t in enumerate(self.tokens) if t.start==token.end or t.start>=token.end)]
                    return Localized(self.text[key_token.start:key_token.end],values[1])
                return tuple(values)
            return values
        self.fail('无效配置值。',token)


def format_value(value):
    if isinstance(value,Localized):
        if '`' in value.text:raise ValueError('原版本地化文本使用反引号作为分隔符，内容中请使用其他引号。')
        return f'({value.key}, `{value.text}`)'
    if isinstance(value,Symbol):return str(value)
    if isinstance(value,bool):return 'true' if value else 'false'
    if isinstance(value,str):return json.dumps(value,ensure_ascii=False)
    if isinstance(value,(int,float)):return str(value)
    if isinstance(value,dict):
        left,right=('[',']') if isinstance(value,NativeMap) else ('{','}')
        return left+', '.join(f'{format_value(k)}: {format_value(v)}' for k,v in value.items())+right
    if isinstance(value,(list,tuple)):
        left,right=('(',')') if isinstance(value,tuple) else ('[',']')
        return left+', '.join(format_value(v) for v in value)+right
    raise ValueError(f'不能保存的配置值：{type(value).__name__}')


def display_value(value):return value.text if isinstance(value,Localized) else value


class MetaDocument:
    def __init__(self,text,entries):self.text=text;self.entries=entries

    @classmethod
    def parse(cls,text):
        parser=ValueParser(tokenize(text),text);entries={}
        while parser.pos<len(parser.tokens):
            name=parser.take('symbol');parser.take('=');start=parser.pos;value=parser.value()
            if str(name.value) in entries:parser.fail(f'重复字段 {name.value}。',name)
            entries[str(name.value)]=(value,parser.tokens[start].start,parser.tokens[parser.pos-1].end)
            if parser.pos<len(parser.tokens) and parser.tokens[parser.pos].kind==';':parser.pos+=1
        return cls(text,entries)

    def get(self,key,default=None):return copy.deepcopy(display_value(self.entries[key][0])) if key in self.entries else default
    def get_raw(self,key,default=None):return copy.deepcopy(self.entries[key][0]) if key in self.entries else default

    def set(self,key,value):
        if not re.fullmatch(r'[A-Za-z_]\w*',key):raise ValueError('无效字段名。')
        if key in self.entries:
            previous,start,end=self.entries[key]
            if isinstance(previous,Localized) and isinstance(value,str):value=Localized(previous.key,value)
            elif (isinstance(previous,Symbol) and isinstance(value,str)
                  and re.fullmatch(r'[A-Za-z_][A-Za-z_0-9.]*',value)
                  and value not in {'true','false'}):value=Symbol(value)
            if value==previous:return
            text=self.text[:start]+format_value(value)+self.text[end:]
        else:
            newline='\r\n' if '\r\n' in self.text else '\n'
            text=self.text+('' if not self.text or self.text.endswith('\n') else newline)+f'{key} = {format_value(value)}'+newline
        document=self.parse(text);self.text,self.entries=document.text,document.entries

    def render(self):return self.text

    def remove(self,key):
        if key not in self.entries:return
        _,start,end=self.entries[key];tokens=tokenize(self.text)
        name=next(t for i,t in reversed(list(enumerate(tokens))) if t.start<start and t.kind=='symbol' and str(t.value)==key and i+1<len(tokens) and tokens[i+1].kind=='=')
        document=self.parse(self.text[:name.start]+self.text[end:]);self.text,self.entries=document.text,document.entries

    def validate_fields(self):
        integers={'size','background','tests','cycle_past_fail','max_gate','max_delay','arch_input_word_size'}
        booleans={'no_score','no_panel','no_controls','no_state_ui','optional','immutable_isa','forced_wire_speed','complete_on_load'}
        strings={'title','kind','hint_kind','next_level','shared_data_folder','test_assembly_component','copy_solution_to_foundry'}
        lists={'dialogue','post_mortem','unlocks_components','unlocks_pages','unlocks_special','test_instruction_count'}
        for key,(raw,start,end) in self.entries.items():
            value=display_value(raw);valid=True;expected=''
            if key in integers:valid=isinstance(value,int) and not isinstance(value,bool);expected='整数'
            elif key in booleans:valid=isinstance(value,bool);expected='true 或 false'
            elif key in strings:valid=isinstance(value,str);expected='文本或标识符'
            elif key in lists:valid=isinstance(value,list);expected='列表'
            elif key=='copy_solution_to_level':valid=isinstance(value,list) and all(isinstance(item,str) for item in value);expected='关卡 ID 列表'
            elif key in {'components_available','modify_component_budget'}:
                valid=(isinstance(value,dict) and all(isinstance(k,str) and isinstance(v,int) and not isinstance(v,bool) for k,v in value.items())) or value==[];expected='元件标识符到整数的映射'
            if not valid:raise ParseError(f'{key} 应为{expected}。',self.text.count('\n',0,start)+1)
