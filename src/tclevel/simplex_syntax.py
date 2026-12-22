"""Lossless-position Simplex lexer and parser.

The parser deliberately stores a small generic syntax tree rather than
interpreting the language.  This keeps every source construct graphable and
lets the printer own canonical formatting.
"""
from dataclasses import dataclass,field
import re


@dataclass(frozen=True)
class SourceSpan:
    start:int
    end:int
    start_line:int
    start_column:int
    end_line:int
    end_column:int


@dataclass(frozen=True)
class Token:
    kind:str
    text:str
    span:SourceSpan


@dataclass(frozen=True)
class SyntaxDiagnostic:
    code:str
    message:str
    span:SourceSpan
    severity:str='error'


@dataclass
class SyntaxNode:
    kind:str
    fields:dict=field(default_factory=dict)
    children:list=field(default_factory=list)
    roles:list=field(default_factory=list)
    span:SourceSpan|None=None
    leading_comments:tuple=()
    trailing_comments:tuple=()


@dataclass
class SyntaxProgram:
    statements:list
    source:str=''
    trailing_comments:tuple=()
    span:SourceSpan|None=None


@dataclass
class ParseResult:
    program:SyntaxProgram|None
    diagnostics:list
    tokens:list


_MULTI_OPS=(
    '<<=','>>=','**=','+=','-=','*=','/=','%=','&=','|=','^=',
    '==','!=','<=','>=','&&','||','<<','>>','->','::','**','..',
)
_SINGLE_OPS=set('{}()[],:;.+-*/%&|^~!<>=?$@')
_TYPE_RE=re.compile(r'(?:U|S)\d+|Int|Bool|Str|Char|Input|Output|TestResult|None')
_ASSIGN_OPS={'=','+=','-=','*=','/=','%=','&=','|=','^=','<<=','>>='}
# Recovered from compile.dll frontend: bitwise/additive and shift/multiplicative share precedence.
_BINARY_PRECEDENCE={
    '||':1,'&&':2,
    '<':3,'>':3,'<=':3,'>=':3,'==':3,'!=':3,
    '+':4,'-':4,'|':4,'^':4,'&':4,
    '*':5,'/':5,'%':5,'<<':5,'>>':5,
}


class _Lexer:
    def __init__(self,source):
        self.source=source
        self.length=len(source)
        self.offset=0
        self.line=1
        self.column=1
        self.tokens=[]
        self.diagnostics=[]

    def span(self,start,start_line,start_column):
        return SourceSpan(start,self.offset,start_line,start_column,self.line,self.column)

    def advance(self,count=1):
        for _ in range(count):
            if self.offset>=self.length:return
            char=self.source[self.offset]
            self.offset+=1
            if char=='\n':
                self.line+=1;self.column=1
            else:self.column+=1

    def emit(self,kind,text,start,line,column):
        self.tokens.append(Token(kind,text,self.span(start,line,column)))

    def tokenize(self):
        while self.offset<self.length:
            char=self.source[self.offset]
            if char in ' \t\f':
                if char!=' ':self.diagnostics.append(SyntaxDiagnostic('INVALID_WHITESPACE','原版 Simplex 不接受 Tab 或换页符，请使用空格。',SourceSpan(self.offset,self.offset+1,self.line,self.column,self.line,self.column+1)))
                self.advance();continue
            if char=='\r':self.advance();continue
            if char=='\n':
                start,line,column=self.offset,self.line,self.column
                self.advance();self.emit('NEWLINE','\n',start,line,column);continue
            if self.source.startswith('//',self.offset):
                start,line,column=self.offset,self.line,self.column
                while self.offset<self.length and self.source[self.offset] not in '\r\n':self.advance()
                self.emit('COMMENT',self.source[start:self.offset],start,line,column);continue
            if self.source.startswith('/*',self.offset):
                start,line,column=self.offset,self.line,self.column
                self.advance(2);depth=1
                while self.offset<self.length and depth:
                    if self.source.startswith('/*',self.offset):depth+=1;self.advance(2)
                    elif self.source.startswith('*/',self.offset):depth-=1;self.advance(2)
                    else:self.advance()
                if depth:
                    self.diagnostics.append(SyntaxDiagnostic('UNCLOSED_COMMENT','块注释没有闭合。',self.span(start,line,column)))
                self.emit('COMMENT',self.source[start:self.offset],start,line,column);continue
            if char in {'"',"'"}:
                self.string(char);continue
            if char=='`':
                self.template();continue
            if char.isdigit() or (char=='-' and self.offset+1<self.length and self.source[self.offset+1].isdigit()):
                self.number();continue
            if char=='#' and self.offset+1<self.length and (self.source[self.offset+1].isalpha() or self.source[self.offset+1]=='_'):
                start,line,column=self.offset,self.line,self.column
                self.advance(2)
                while self.offset<self.length and (self.source[self.offset].isalnum() or self.source[self.offset]=='_'):self.advance()
                self.emit('ENUM',self.source[start:self.offset],start,line,column);continue
            if char.isalpha() or char=='_':
                start,line,column=self.offset,self.line,self.column
                self.advance()
                while self.offset<self.length and (self.source[self.offset].isalnum() or self.source[self.offset]=='_'):self.advance()
                self.emit('IDENT',self.source[start:self.offset],start,line,column);continue
            op=next((value for value in _MULTI_OPS if self.source.startswith(value,self.offset)),None)
            if op:
                start,line,column=self.offset,self.line,self.column
                self.advance(len(op));self.emit('OP',op,start,line,column);continue
            start,line,column=self.offset,self.line,self.column
            self.advance()
            kind='OP' if char in _SINGLE_OPS else 'UNKNOWN'
            self.emit(kind,char,start,line,column)
            if kind=='UNKNOWN':self.diagnostics.append(SyntaxDiagnostic('UNKNOWN_CHARACTER',f'无法识别字符 {char!r}。',self.tokens[-1].span))
        position=SourceSpan(self.length,self.length,self.line,self.column,self.line,self.column)
        self.tokens.append(Token('EOF','',position))
        return self.tokens,self.diagnostics

    def string(self,quote):
        start,line,column=self.offset,self.line,self.column
        self.advance()
        closed=False
        while self.offset<self.length:
            char=self.source[self.offset]
            if char=='\\':
                self.advance()
                if self.offset<self.length:self.advance()
                continue
            self.advance()
            if char==quote:
                closed=True;break
            if char in '\r\n':break
        if not closed:self.diagnostics.append(SyntaxDiagnostic('UNCLOSED_STRING','字符串没有闭合。',self.span(start,line,column)))
        self.emit('STRING',self.source[start:self.offset],start,line,column)

    def template(self):
        start,line,column=self.offset,self.line,self.column
        self.advance();closed=False
        while self.offset<self.length:
            char=self.source[self.offset]
            if char=='\\':
                self.advance()
                if self.offset<self.length:self.advance()
                continue
            self.advance()
            if char=='`':closed=True;break
        if not closed:self.diagnostics.append(SyntaxDiagnostic('UNCLOSED_TEMPLATE','模板字符串没有闭合。',self.span(start,line,column)))
        self.emit('TEMPLATE',self.source[start:self.offset],start,line,column)

    def number(self):
        start,line,column=self.offset,self.line,self.column
        if self.source[self.offset]=='-':self.advance()
        if self.source.startswith(('0x','0X'),self.offset):
            self.advance(2)
            while self.offset<self.length and (self.source[self.offset].isdigit() or self.source[self.offset].lower() in 'abcdef_'):self.advance()
        elif self.source.startswith(('0b','0B'),self.offset):
            self.advance(2)
            while self.offset<self.length and self.source[self.offset] in '01_':self.advance()
        else:
            while self.offset<self.length and (self.source[self.offset].isdigit() or self.source[self.offset]=='_'):self.advance()
            if self.offset<self.length and self.source[self.offset]=='.' and self.offset+1<self.length and self.source[self.offset+1].isdigit():
                self.advance()
                while self.offset<self.length and (self.source[self.offset].isdigit() or self.source[self.offset]=='_'):self.advance()
                self.diagnostics.append(SyntaxDiagnostic('FLOAT_LITERAL','原版 Simplex 不支持浮点字面量。',self.span(start,line,column)))
        self.emit('NUMBER',self.source[start:self.offset],start,line,column)


class _Parser:
    def __init__(self,tokens,lexer_diagnostics,source):
        self.tokens=tokens
        self.position=0
        self.diagnostics=list(lexer_diagnostics)
        self.source=source
        self.pending_comments=[]

    def token(self,offset=0):
        return self.tokens[min(self.position+offset,len(self.tokens)-1)]

    def text(self,offset=0):
        return self.token(offset).text

    def kind(self,offset=0):
        return self.token(offset).kind

    def advance(self):
        token=self.token();self.position+=1;return token

    def at(self,text):
        return self.text()==text

    def match(self,text):
        if self.at(text):self.advance();return True
        return False

    def error(self,code,message,token=None):
        token=token or self.token()
        self.diagnostics.append(SyntaxDiagnostic(code,message,token.span))
        raise _ParseFailure()

    def expect(self,text):
        if not self.at(text):self.error('EXPECTED_TOKEN',f'需要 {text!r}，实际为 {self.text()!r}。')
        return self.advance()

    def expect_kind(self,kind,description):
        if self.kind()!=kind:self.error('EXPECTED_TOKEN',f'需要{description}，实际为 {self.text()!r}。')
        return self.advance()

    def skip_soft_newlines(self):
        while self.kind()=='NEWLINE':self.advance()

    def collect_layout(self):
        while True:
            if self.kind()=='NEWLINE':self.advance();continue
            if self.kind()=='COMMENT':self.pending_comments.append(self.advance().text);continue
            break

    def take_comments(self):
        comments=tuple(self.pending_comments);self.pending_comments.clear();return comments

    def span_from(self,start_token,end_token=None):
        start=start_token.span;end=(end_token or self.tokens[max(0,self.position-1)]).span
        return SourceSpan(start.start,end.end,start.start_line,start.start_column,end.end_line,end.end_column)

    def parse(self):
        statements=[]
        try:
            while True:
                self.collect_layout()
                if self.kind()=='EOF':break
                statement=self.parse_statement(top_level=True)
                if statement:
                    statement.leading_comments=statement.leading_comments or self.take_comments()
                    statements.append(statement)
                if self.kind() not in {'NEWLINE','EOF','COMMENT'} and not self.at('}'):
                    self.error('UNEXPECTED_TOKEN',f'语句结束后出现多余内容 {self.text()!r}。')
                while self.kind()=='COMMENT':
                    comment=self.advance().text
                    if statements:statements[-1].trailing_comments=statements[-1].trailing_comments+(comment,)
                if self.kind()=='NEWLINE':self.advance()
        except _ParseFailure:return None
        trailing=tuple(self.pending_comments)
        self.pending_comments.clear()
        span=SourceSpan(0,len(self.source),1,1,self.token().span.end_line,self.token().span.end_column)
        return SyntaxProgram(statements,self.source,trailing,span)

    def parse_statement(self,top_level=False):
        if self.kind()=='COMMENT':
            comment=self.advance()
            return SyntaxNode('comment',{'text':comment.text},span=comment.span,leading_comments=())
        if self.top_level_keyword(('def','dot','binary','unary','index_read','index_write')):
            return self.parse_function()
        if self.top_level_keyword('var'):
            return self.parse_declaration('global_var' if top_level else 'var',top_level=top_level)
        if self.top_level_keyword('const'):
            return self.parse_declaration('const_decl',top_level=True)
        if self.top_level_keyword('let'):
            return self.parse_declaration('let')
        if self.at('#if'):return self.parse_if(static=True)
        if self.top_level_keyword('if'):
            return self.parse_if()
        if self.top_level_keyword('while'):
            return self.parse_while()
        if self.top_level_keyword('switch'):
            return self.parse_switch()
        if self.top_level_keyword('return'):
            return self.parse_return()
        if self.top_level_keyword('break'):
            token=self.advance();return SyntaxNode('break',span=token.span)
        if self.top_level_keyword('continue'):
            token=self.advance();return SyntaxNode('continue',span=token.span)
        if self.top_level_keyword(('type','import','extern','call_conv','asm')):
            return self.parse_raw_declaration()
        if self.at('{'):
            return self.parse_block()
        return self.parse_assignment()

    def top_level_keyword(self,value):
        if self.kind()!='IDENT':return False
        if isinstance(value,tuple):return self.text() in value
        return self.text()==value

    def parse_function(self):
        start=self.advance()
        if start.text in {'index_read','index_write'}:name=start.text
        elif start.text in {'binary','unary'}:
            if self.kind()!='OP':self.error('EXPECTED_OPERATOR','运算符重载需要运算符。')
            name=self.advance().text
        else:name=self.expect_kind('IDENT','函数名').text
        self.expect('(')
        params=[]
        if not self.at(')'):
            while True:
                param=self.parse_parameter()
                params.append(param)
                if not self.match(',') or self.at(')'):break
        self.expect(')')
        return_type=self.parse_type()
        body=self.parse_block()
        fields={'name':name,'return_type':return_type}
        if start.text!='def':fields['keyword']=start.text
        return SyntaxNode('function',fields,params+[body],['param']*len(params)+['body'],self.span_from(start))

    def parse_parameter(self):
        reference=self.match('$');start=self.expect_kind('IDENT','参数名')
        self.expect(':');type_name=self.parse_type();fields={'name':start.text,'type':type_name}
        if reference:fields['reference']=True
        return SyntaxNode('param',fields,span=self.span_from(start))

    def parse_type(self):
        if self.kind() not in {'IDENT','OP'}:
            self.error('EXPECTED_TYPE','需要类型名称。')
        start=self.advance();text=start.text
        if text=='@':text+=''+self.expect_kind('IDENT','泛型类型名').text
        if self.at('['):
            self.advance();text+='['+self.parse_type();self.expect(']');text+=']'
        if self.at('<'):self.error('INVALID_TYPE_SYNTAX','类型参数使用 Arr[T] 或 @T，不支持 Type<T>。')
        return text

    def parse_declaration(self,kind,top_level=False):
        start=self.advance()
        name_token=self.token()
        if name_token.kind not in {'IDENT','ENUM'}:self.error('EXPECTED_NAME',f'{kind} 需要名称。')
        self.advance();name=name_token.text
        type_name=None;value=None
        if self.at(':'):self.error('VAR_TYPE_ANNOTATION','var / let 使用 = 推断类型；请在值上使用类型转换。')
        self.expect('=');value=self.parse_expression(stop={'NEWLINE','}',';'})
        return SyntaxNode(kind,{'name':name,'type':type_name},[value] if value else [],['value'] if value else [],self.span_from(start))

    def parse_if(self,static=False):
        start=self.advance();condition=self.parse_expression(stop={'{'})
        then_block=self.parse_block();children=[condition,then_block];roles=['condition','then']
        else_block=self.parse_else_tail()
        if else_block:
            children.append(else_block);roles.append('else')
        return SyntaxNode('static_if' if static else 'if',children=children,roles=roles,span=self.span_from(start))

    def parse_else_tail(self):
        saved=self.position
        if self.match('else'):
            return self.parse_if() if self.at('if') else self.parse_block()
        if self.match('elif'):
            condition=self.parse_expression(stop={'{'});body=self.parse_block()
            node=SyntaxNode('elif',children=[condition,body],roles=['condition','body'],span=condition.span)
            continuation=self.parse_else_tail()
            if continuation:
                node.children.append(continuation);node.roles.append('else')
            return node
        self.position=saved;return None

    def parse_while(self):
        start=self.advance();condition=self.parse_expression(stop={'{'})
        body=self.parse_block()
        return SyntaxNode('while',children=[condition,body],roles=['condition','body'],span=self.span_from(start))

    def parse_for(self):
        start=self.advance();header=[];depth=0
        while self.kind()!='EOF':
            if self.at('{') and depth==0:break
            token=self.advance();header.append(token)
        body=self.parse_block() if self.at('{') else None
        children=[SyntaxNode('raw_expression',{'text':self.source[header[0].span.start:header[-1].span.end] if header else ''},span=self.span_from(start))]+([body] if body else [])
        return SyntaxNode('for',children=children,roles=['header']+(['body'] if body else []),span=self.span_from(start))

    def parse_switch(self):
        start=self.advance();expression=self.parse_expression(stop={'NEWLINE'})
        self.collect_layout();cases=[]
        switch_column=start.span.start_column
        while self.top_level_keyword(('case','default')):
            case_start=self.advance()
            value=None if case_start.text=='default' else self.parse_expression(stop={'{'})
            block=self.parse_block()
            case_children=[block] if value is None else [value,block]
            case_roles=['body'] if value is None else ['value','body']
            cases.append(SyntaxNode('case',{'default':value is None},children=case_children,roles=case_roles,span=self.span_from(case_start)))
            saved=self.position;self.collect_layout()
            if self.top_level_keyword(('case','default')):continue
            self.position=saved;break
        if not cases:self.error('EMPTY_SWITCH','switch 至少需要一个 case。',start)
        return SyntaxNode('switch',children=[expression]+cases,roles=['expression']+['case']*len(cases),span=self.span_from(start))

    def parse_return(self):
        start=self.advance()
        if self.kind() in {'NEWLINE','EOF'} or self.at('}'):return SyntaxNode('return',span=start.span)
        value=self.parse_expression(stop={'NEWLINE','}',';'})
        return SyntaxNode('return',children=[value],roles=['value'],span=self.span_from(start))

    def parse_block(self):
        start=self.expect('{');statements=[]
        while True:
            self.collect_layout()
            if self.at('}'):
                self.advance();break
            if self.kind()=='EOF':self.error('UNCLOSED_BLOCK','代码块没有闭合。',start)
            statement=self.parse_statement()
            if statement:
                statement.leading_comments=statement.leading_comments or self.take_comments();statements.append(statement)
            if self.kind() not in {'NEWLINE','COMMENT','EOF'} and not self.at('}'):
                self.error('UNEXPECTED_TOKEN',f'语句结束后出现多余内容 {self.text()!r}。')
            while self.kind()=='COMMENT':
                if statements:statements[-1].trailing_comments=statements[-1].trailing_comments+(self.advance().text,)
                else:self.pending_comments.append(self.advance().text)
            if self.kind()=='NEWLINE':self.advance()
        return SyntaxNode('block',children=statements,roles=['statement']*len(statements),span=self.span_from(start))

    def parse_raw_declaration(self):
        start=self.advance();kind=start.text;depth=0
        while self.kind()!='EOF':
            if self.kind()=='NEWLINE' and depth==0:break
            token=self.advance()
            if token.text in {'{','[','('}:depth+=1
            elif token.text in {'}',']',')'}:
                depth-=1
                if depth<0:self.error('UNEXPECTED_TOKEN','声明括号不匹配。',token)
                if depth==0 and token.text in {'}',')'}:break
        if depth:self.error('UNCLOSED_DECLARATION','声明或汇编块没有闭合。',start)
        text=self.source[start.span.end:self.tokens[max(0,self.position-1)].span.end].strip()
        return SyntaxNode(f'{kind}_decl',{'text':text},span=self.span_from(start))

    def parse_assignment(self):
        start=self.token();left=self.parse_expression(stop={'NEWLINE','}',';'})
        if self.text() in _ASSIGN_OPS:
            op=self.advance().text;right=self.parse_expression(stop={'NEWLINE','}',';'})
            return SyntaxNode('assign',{'op':op},[left,right],['target','value'],self.span_from(start))
        return SyntaxNode('expression_statement',children=[left],roles=['expression'],span=self.span_from(start))

    def parse_expression(self,min_precedence=0,stop=None):
        stop=set(stop or ());self.skip_soft_newlines()
        left=self.parse_prefix(stop)
        while True:
            token=self.token()
            if token.kind=='COMMENT' and token.text.startswith('/*'):
                left.trailing_comments=left.trailing_comments+(self.advance().text,);continue
            if token.kind in stop or token.text in stop or token.kind in {'NEWLINE','EOF'} or token.text in {')',']','}',',',';'}:break
            if token.text=='(':
                left=self.parse_call(left);continue
            if token.text=='[':
                self.advance()
                index=self.parse_expression(stop={']'});self.expect(']')
                left=SyntaxNode('index',children=[left,index],roles=['target','index'],span=left.span);continue
            if token.text=='.':
                self.advance()
                if self.kind() not in {'IDENT','STRING'}:self.error('EXPECTED_MEMBER','需要成员名或外部符号字符串。')
                name=self.advance().text
                left=SyntaxNode('member',{'name':name},[left],['target'],self.span_from(self.tokens[max(0,self.position-len(name)-3)]))
                continue
            if token.text=='?':
                if min_precedence>0:break
                self.advance();yes=self.parse_expression(stop={':'});self.expect(':');no=self.parse_expression(min_precedence)
                left=SyntaxNode('ternary',children=[left,yes,no],roles=['condition','true','false'],span=left.span);continue
            precedence=_BINARY_PRECEDENCE.get(token.text)
            if precedence is None or precedence<min_precedence:break
            op=self.advance().text;right=self.parse_expression(precedence+1,stop)
            left=SyntaxNode('binary',{'op':op},[left,right],['left','right'],left.span)
        return left

    def parse_prefix(self,stop):
        comments=[]
        while self.kind()=='COMMENT':
            comments.append(self.advance().text);self.skip_soft_newlines()
        node=self.parse_prefix_core(stop)
        if comments:node.leading_comments=tuple(comments)+node.leading_comments
        return node

    def parse_prefix_core(self,stop):
        token=self.token()
        if token.text=='@':
            start=self.advance();typ='@'+self.expect_kind('IDENT','泛型类型名').text
            value=self.parse_expression(12,stop);return SyntaxNode('cast',{'type':typ},[value],['value'],self.span_from(start))
        if token.text=='<':
            start=self.advance();typ=self.parse_type();self.expect('>')
            if self.starts_expression(self.token(),allow_paren=True):
                value=self.parse_expression(12,stop);return SyntaxNode('cast',{'type':'<'+typ+'>'},[value],['value'],self.span_from(start))
            return SyntaxNode('type_argument',{'type':typ},span=self.span_from(start))
        if token.kind in {'NUMBER','STRING','TEMPLATE'}:
            self.advance();kind='number' if token.kind=='NUMBER' else 'template' if token.kind=='TEMPLATE' else 'string'
            return SyntaxNode(kind,{'text':token.text},span=token.span)
        if token.kind=='ENUM':
            self.advance();return SyntaxNode('enum_value',{'text':token.text},span=token.span)
        if token.text in {'!','~','-','+','$'}:
            self.advance();value=self.parse_expression(12,stop)
            return SyntaxNode('unary',{'op':token.text},[value],['value'],token.span)
        if token.text=='(':
            start=self.advance();values=[]
            if not self.at(')'):
                while True:
                    values.append(self.parse_expression(stop={',',')'}))
                    self.skip_soft_newlines()
                    if not self.match(','):break
                    self.skip_soft_newlines()
            self.expect(')')
            if len(values)==1:return SyntaxNode('group',children=values,roles=['value'],span=self.span_from(start))
            return SyntaxNode('tuple',children=values,roles=['item']*len(values),span=self.span_from(start))
        if token.text=='[':
            start=self.advance();values=[]
            if not self.at(']'):
                while True:
                    values.append(self.parse_expression(stop={',',']'}))
                    self.argument_layout(values)
                    # A typed first element may start on the next line: [U1\n 1, 0].
                    first=values[-1]
                    if (len(values)==1 and first.kind=='identifier' and
                            _TYPE_RE.fullmatch(first.fields['name']) and
                            self.starts_expression(self.token(),allow_paren=True)):
                        value=self.parse_expression(stop={',',']'})
                        values[-1]=SyntaxNode('cast',{'type':first.fields['name']},[value],['value'],
                                             SourceSpan(first.span.start,value.span.end,first.span.start_line,
                                                        first.span.start_column,value.span.end_line,value.span.end_column),
                                             first.leading_comments,first.trailing_comments)
                        self.argument_layout(values)
                    if not self.match(','):break
                    self.argument_layout(values)
                    if self.at(']'):break
            self.expect(']')
            if len(values)==1 and values[0].kind=='identifier' and values[0].fields['name'][:1].isupper() and self.starts_expression(self.token(),allow_paren=True):
                value=self.parse_expression(12,stop);return SyntaxNode('type_construct',{'type':'['+values[0].fields['name']+']'},[value],['value'],self.span_from(start))
            return SyntaxNode('array',children=values,roles=['item']*len(values),span=self.span_from(start))
        if token.kind!='IDENT':self.error('EXPECTED_EXPRESSION',f'这里需要表达式，实际为 {token.text!r}。')
        self.advance()
        if token.text in {'true','false'}:
            return SyntaxNode('bool',{'value':token.text},span=token.span)
        if self.at('[') and self.kind(1)=='IDENT' and self.text(2)==']' and self.starts_expression(self.tokens[min(self.position+3,len(self.tokens)-1)],allow_paren=True):
            self.advance();type_name=self.advance().text;self.expect(']')
            if self.starts_expression(self.token(),allow_paren=True):
                value=self.parse_expression(12,stop)
                return SyntaxNode('type_construct',{'type':f'{token.text}[{type_name}]'},[value],['value'],self.span_from(token))
        if (token.text[:1].isupper() or _TYPE_RE.fullmatch(token.text)) and self.starts_expression(self.token(),allow_paren=True):
            value=self.parse_expression(12,stop)
            return SyntaxNode('cast',{'type':token.text},[value],['value'],self.span_from(token))
        generic=None
        if self.at('<') and self.looks_like_type_argument() and self.text(3)=='(':self.error('UNSUPPORTED_GENERIC_CALL','原版不支持 f<Type>(...)；请传入 <Type> 类型值或使用类型推断。')
        if self.at('{') and (_TYPE_RE.fullmatch(token.text) or token.text[:1].isupper()):
            fields=self.parse_struct_fields()
            return SyntaxNode('struct_literal',{'type':token.text},fields,['field']*len(fields),self.span_from(token))
        node=SyntaxNode('identifier',{'name':token.text},span=token.span)
        if generic:node=SyntaxNode('generic',{'type':generic},[node],['target'],node.span)
        return node

    def starts_expression(self,token,allow_paren=False):
        if token.kind in {'NUMBER','STRING','TEMPLATE','ENUM','IDENT'}:return True
        return allow_paren and token.text in {'(','[','!','~','-','+'}

    def looks_like_type_argument(self):
        return self.text()=='<' and self.kind(1)=='IDENT' and self.text(2)=='>'

    def parse_generic_argument(self):
        self.expect('<');value=self.parse_type();self.expect('>');return value

    def parse_struct_fields(self):
        self.expect('{');fields=[]
        while True:
            self.skip_soft_newlines()
            if self.at('}'):self.advance();break
            start=self.expect_kind('IDENT','字段名');self.expect(':');value=self.parse_expression(stop={',','}','NEWLINE'})
            fields.append(SyntaxNode('field',{'name':start.text},[value],['value'],self.span_from(start)))
            self.skip_soft_newlines()
            if self.match(','):continue
            if self.at('}'):continue
            self.error('EXPECTED_TOKEN','结构体字段需要逗号或右花括号。')
        return fields

    def argument_layout(self,values):
        while self.kind() in {'COMMENT','NEWLINE'}:
            token=self.advance()
            if token.kind=='COMMENT' and values:values[-1].trailing_comments=values[-1].trailing_comments+(token.text,)

    def parse_call(self,callee):
        self.expect('(');args=[]
        self.skip_soft_newlines()
        if not self.at(')'):
            while True:
                if self.at('<'):
                    value=self.parse_generic_argument()
                    args.append(SyntaxNode('type_argument',{'type':value},span=self.tokens[max(0,self.position-3)].span))
                else:args.append(self.parse_expression(stop={',',')'}))
                self.argument_layout(args)
                if not self.match(','):break
                self.argument_layout(args)
                if self.at(')'):break
        self.expect(')')
        return SyntaxNode('call',children=[callee]+args,roles=['callee']+['argument']*len(args),span=callee.span)


class _ParseFailure(Exception):
    pass


def parse_simplex(source):
    """Parse Simplex text into a source-preserving generic syntax tree."""
    tokens,lexer_diagnostics=_Lexer(source).tokenize()
    parser=_Parser(tokens,lexer_diagnostics,source)
    program=parser.parse()
    return ParseResult(program,parser.diagnostics,tokens)
