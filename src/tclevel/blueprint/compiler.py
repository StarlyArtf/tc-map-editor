"""Deterministic printing of typed IR; no source or game files are written."""
import hashlib
import json
from .analysis import analyze
from .ir import Declare,Assign,If,Return,CallStatement
from .model import GenerationResult,SourceSpan,BlueprintDiagnostic

def local_name(value):return 'bp_'+hashlib.sha256(value.encode()).hexdigest()[:24]

def string_literal(value):
    if '\\' in value:raise ValueError('此原版编译器不接受标准反斜杠转义；当前不支持字符串中的字面反斜杠。')
    if any(ord(c)<32 and c not in '\n\r\t' for c in value):raise ValueError('字符串含不支持的控制字符。')
    return json.dumps(value,ensure_ascii=False)

class Printer:
    def __init__(self):self.lines=[];self.spans=[];self.pending=[]
    def emit(self,text,origin=None,depth=0):
        line='    '*depth+text;self.lines.append(line);number=len(self.lines)
        if origin:self.spans.append(SourceSpan(number,depth*4+1,number,len(line)+1,origin.graph_id,origin.node_id,origin.port_id))
        for value,o in self.pending:
            pos=line.find(value)
            if o and pos>=0:self.spans.append(SourceSpan(number,pos+1,number,pos+len(value)+1,o.graph_id,o.node_id,o.port_id))
        self.pending.clear()
    def expr(self,e):
        op=e.op;args=[self.expr(a) for a in e.args]
        if op=='literal':
            if e.type=='Str':value=string_literal(e.value)
            elif e.type=='Bool':value='true' if e.value else 'false'
            else:value=(e.type+' ' if e.type!='Int' else '')+str(e.value)
        elif op=='cycle':value='cycle'
        elif op=='field':value='.'.join(e.value)
        elif op=='local':value=local_name(e.value)
        elif op=='result':value=e.value
        elif op=='input':value='Input {'+', '.join(f'{name}: {arg}' for name,arg in zip(e.value,args))+'}'
        elif op=='convert':value=f'{e.type} ({args[0]})'
        elif op=='to_text':value=f'str({args[0]})'
        elif op=='concat':value=f'({args[0]} + {args[1]})'
        elif op=='select':value=f'({args[0]} ? {args[1]} : {args[2]})'
        elif op=='operator':
            symbol={'and':'&&','or':'||','not':'!'}.get(e.value,e.value)
            value=f'({symbol}({args[0]}))' if len(args)==1 else f'(({args[0]}) {symbol} ({args[1]}))'
            if e.type.startswith('U'):value=f'{e.type} ({value})'
        else:raise ValueError('未知中间表达式。')
        self.pending.append((value,e.origin));return value
    def block(self,block,depth):
        for s in block.statements:
            if isinstance(s,Declare):
                default='""' if s.type=='Str' else 'false' if s.type=='Bool' else f'{s.type} 0' if s.type!='Int' else '0'
                self.emit(f'var {local_name(s.name)} = {self.expr(s.value) if s.value is not None else default}',s.origin,depth)
            elif isinstance(s,Assign):self.emit(f'{local_name(s.name)} = {self.expr(s.value)}',s.origin,depth)
            elif isinstance(s,Return):self.emit(f'return {self.expr(s.value)}',s.origin,depth)
            elif isinstance(s,CallStatement):self.emit(f'{s.name}('+', '.join(self.expr(a) for a in s.args)+')',s.origin,depth)
            elif isinstance(s,If):
                self.emit(f'if {self.expr(s.condition)} {{',s.origin,depth);self.block(s.then_block,depth+1)
                self.emit('} else {',s.origin,depth);self.block(s.else_block,depth+1);self.emit('}',s.origin,depth)
    def program(self,program):
        for f in sorted(program.functions,key=lambda f:0 if f.name=='get_input' else 1):
            signature='get_input(cycle: Int) Input' if f.name=='get_input' else 'check_output(cycle: Int, input: Input, output: Output) TestResult'
            self.emit('def '+signature+' {',f.origin);self.block(f.body,1);self.emit('}',f.origin);self.emit('')
        return '\n'.join(self.lines)

def compile_blueprint(document,context):
    analysis=analyze(document,context)
    result=GenerationResult(None,list(analysis.diagnostics),[],context.fingerprint)
    if analysis.program is None:return result
    if {f.name for f in analysis.program.functions}!={'get_input','check_output'}:
        result.diagnostics.append(BlueprintDiagnostic('MISSING_FUNCTION','蓝图必须包含获取输入和检查输出两个函数图。'));return result
    printer=Printer()
    try:result.source=printer.program(analysis.program);result.spans=printer.spans
    except ValueError as error:result.diagnostics.append(BlueprintDiagnostic('SOURCE_ENCODING',str(error)))
    return result
