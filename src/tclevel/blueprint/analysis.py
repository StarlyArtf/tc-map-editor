"""Resolve a graph into structured typed code, without generating source."""
from dataclasses import dataclass
from .model import BlueprintDiagnostic,valid_type,validate_structure
from .registry import node_definition
from .ir import (Origin,Expression,Block,Declare,Assign,If,Return,CallStatement,Function,Program,AnalysisResult)

@dataclass(frozen=True)
class Port:
    name:str
    direction:str
    type:str

def node_ports(node,graph,context):
    k=node.kind;p=node.properties;t=p.get('type','Int');inputs=[];outputs=[]
    if k in {'entry_input','entry_check'}:outputs=[('exec','Exec')]
    elif k=='return_input':inputs=[('exec','Exec')]+[(f.name,f'U{f.width}') for f in context.io.inputs]
    elif k=='return_result':inputs=[('exec','Exec')]
    elif k in {'const','cycle','local_read','input_field','output_field','output_is_z'}:
        if k=='cycle':t='Int'
        elif k=='local_read':t=graph.variables.get(p.get('variable')).type if p.get('variable') in graph.variables else 'Int'
        elif k in {'input_field','output_field','output_is_z'}:
            f=context.field(p.get('binding',{}).get('component_id'),'in' if k=='input_field' else 'out');t='Bool' if k=='output_is_z' else f'U{f.width}'
        outputs=[('value',t)]
    elif k in {'arithmetic','compare','bitwise','boolean'}:
        op=p.get('op','+');operand='Bool' if k=='boolean' else t
        inputs=[('a',operand)]
        if op not in {'not','~'}:inputs.append(('b','Int' if op in {'<<','>>'} else operand))
        outputs=[('value','Bool' if k in {'compare','boolean'} else t)]
    elif k in {'convert','to_text','reroute'}:
        inputs=[('value',p.get('from_type','Int') if k!='reroute' else t)];outputs=[('value','Str' if k=='to_text' else t)]
    elif k=='select':inputs=[('condition','Bool'),('true',t),('false',t)];outputs=[('value',t)]
    elif k=='concat':inputs=[('a','Str'),('b','Str')];outputs=[('value','Str')]
    elif k=='branch':inputs=[('exec','Exec'),('condition','Bool')];outputs=[('true','Exec'),('false','Exec')]
    elif k=='merge':inputs=[('true','Exec'),('false','Exec')];outputs=[('exec','Exec')]
    elif k in {'local_declare','local_set'}:
        t=graph.variables.get(p.get('variable')).type if p.get('variable') in graph.variables else 'Int'
        inputs=[('exec','Exec'),('value',t)];outputs=[('exec','Exec')]
    elif k in {'set_error','ui_text','ui_color','ui_hidden','ui_position'}:
        fields={'set_error':[('text','Str')],'ui_text':[('text','Str')],'ui_color':[('color','Int')],
                'ui_hidden':[('hidden','Bool')],'ui_position':[('x','Int'),('y','Int')]}
        inputs=[('exec','Exec')]+fields[k];outputs=[('exec','Exec')]
    return [Port(n,'in',t) for n,t in inputs]+[Port(n,'out',t) for n,t in outputs]

class AnalysisError(Exception):pass

class GraphAnalysis:
    def __init__(self,g,context,diagnostics):
        self.g=g;self.context=context;self.diagnostics=diagnostics;self.incoming={};self.outgoing={};self.used=set();self.expression_stack=set();self.ports={}
    def error(self,code,message,node=None,port=None):
        self.diagnostics.append(BlueprintDiagnostic(code,message,self.g.id,node.id if isinstance(node,object) and hasattr(node,'id') else node,port));raise AnalysisError()
    def origin(self,n,port=None):return Origin(self.g.id,n.id,port)
    def constant(self,value,t,n,port=None):
        valid=(t=='Bool' and type(value)==bool) or (t=='Str' and isinstance(value,str)) or (t=='Int' and type(value)==int and -(1<<63)<=value<(1<<63))
        if t.startswith('U') and valid_type(t):valid=type(value)==int and 0<=value<(1<<int(t[1:]))
        if not valid:self.error('INVALID_CONSTANT','常量与类型不符或超出范围。',n,port)
        return Expression('literal',t,value=value,origin=self.origin(n,port))
    def input(self,n,port,t,assigned,declared):
        edge=self.incoming.get((n.id,port))
        if edge:
            source=self.g.nodes[edge.source[0]];value=self.expression(source,assigned,declared)
            if value.type!=t:self.error('TYPE_MISMATCH',f'{port} 需要 {t}，实际为 {value.type}；请显式转换。',n,port)
            return value
        if port in n.properties:return self.constant(n.properties[port],t,n,port)
        self.error('MISSING_INPUT','请连接或填写必需输入：'+port,n,port)
    def expression(self,n,assigned,declared):
        if n.disabled:self.error('DISABLED_REACHABLE','数据路径使用了被禁用的节点。',n)
        if n.id in self.expression_stack:self.error('DATA_CYCLE','数据连线形成循环。',n)
        self.expression_stack.add(n.id);self.used.add(n.id)
        try:
            k=n.kind;p=n.properties;t=p.get('type','Int');origin=self.origin(n,'value')
            if k=='const':return self.constant(p.get('value'),t,n,'value')
            if k=='cycle':return Expression('cycle','Int',origin=origin)
            if k in {'input_field','output_field','output_is_z'}:
                if self.g.function!='check_output':self.error('ILLEGAL_EFFECT','获取输入图不能读取尚未产生的测试输入/输出。',n)
                binding=p.get('binding',{});direction='in' if k=='input_field' else 'out'
                if binding.get('unresolved'):self.error('MISSING_BINDING','跨关卡粘贴的引用需要重新选择。',n)
                f=self.context.field(binding.get('component_id'),direction)
                if binding.get('direction',direction)!=direction or binding.get('width',f.width)!=f.width:self.error('MISSING_BINDING','接口方向或位宽已经改变，请重新选择。',n)
                typ='Bool' if k=='output_is_z' else f'U{f.width}'
                return Expression('field',typ,value=('input' if direction=='in' else 'output',f.name+('_is_z' if k=='output_is_z' else '')),origin=origin)
            if k=='local_read':
                var=self.g.variables.get(p.get('variable'))
                if not var or var.id not in declared:self.error('UNDECLARED_LOCAL','局部变量尚未声明。',n)
                if var.id not in assigned:self.error('UNINITIALIZED_LOCAL','此路径的局部变量尚未赋值。',n)
                return Expression('local',var.type,value=var.id,origin=origin)
            if k in {'arithmetic','bitwise','compare','boolean'}:
                op=p.get('op','+')
                choices={'arithmetic':{'+','-','*','/','%'},'bitwise':{'&','|','^','<<','>>','~'},'compare':{'==','!=','<','<=','>','>='},'boolean':{'and','or','not'}}
                if op not in choices[k] or (k!='boolean' and not (t=='Int' or t.startswith('U'))):self.error('INVALID_OPERATOR','运算符或类型不适用于此节点。',n)
                ports=[v for v in self.ports[n.id] if v.direction=='in'];args=tuple(self.input(n,v.name,v.type,assigned,declared) for v in ports)
                if op in {'/','%'} and args[1].op=='literal' and args[1].value==0:self.error('INVALID_CONSTANT','常量除数不能为零。',n,'b')
                if op in {'<<','>>'} and args[1].op=='literal' and not 0<=args[1].value<64:self.error('INVALID_CONSTANT','移位数量必须在 0–63。',n,'b')
                return Expression('operator','Bool' if k in {'compare','boolean'} else t,args,op,origin)
            if k in {'convert','to_text','reroute'}:
                v=self.input(n,'value',p.get('from_type','Int') if k!='reroute' else t,assigned,declared)
                if k=='convert' and not ((v.type=='Int' or v.type.startswith('U')) and (t=='Int' or t.startswith('U'))):self.error('TYPE_MISMATCH','数值转换只接受整数类型。',n)
                return v if k=='reroute' else Expression(k,'Str' if k=='to_text' else t,(v,),origin=origin)
            if k=='select':return Expression('select',t,tuple(self.input(n,key,typ,assigned,declared) for key,typ in [('condition','Bool'),('true',t),('false',t)]),origin=origin)
            if k=='concat':return Expression('concat','Str',tuple(self.input(n,key,'Str',assigned,declared) for key in ['a','b']),origin=origin)
            self.error('INVALID_EXPRESSION','此节点不能提供数据。',n)
        except ValueError as error:self.error('MISSING_BINDING',str(error),n)
        finally:self.expression_stack.discard(n.id)
    def next(self,n,port='exec'):
        edges=self.outgoing.get((n.id,port),[])
        if len(edges)>1:self.error('CROSS_BRANCH','同一执行输出不能直接分叉，请使用条件分支。',n,port)
        return edges[0].target[0] if edges else None
    def prepare(self):
        duplicate_inputs=[];reachable={self.g.entry};changed=True
        while changed:
            before=len(reachable)
            for edge in self.g.edges:
                if edge.source[0] in reachable and edge.source[1] in {'exec','true','false'}:reachable.add(edge.target[0])
                if edge.target[0] in reachable and edge.source[1] not in {'exec','true','false'}:reachable.add(edge.source[0])
            changed=len(reachable)!=before
        for n in self.g.nodes.values():
            if n.id not in reachable:continue
            try:self.ports[n.id]=node_ports(n,self.g,self.context)
            except ValueError as error:self.error('MISSING_BINDING',str(error),n)
            if any(not valid_type(p.type) and p.type!='Exec' for p in self.ports[n.id]):self.error('TYPE_MISMATCH','未知引脚类型。',n)
        for edge in self.g.edges:
            if edge.source[0] not in reachable or edge.target[0] not in reachable:continue
            a,b=edge.source,edge.target
            source=next((p for p in self.ports[a[0]] if p.direction=='out' and p.name==a[1]),None)
            target=next((p for p in self.ports[b[0]] if p.direction=='in' and p.name==b[1]),None)
            if source is None or target is None:self.error('INVALID_PORT','连线的引脚不存在。',b[0],b[1])
            if (b[0],b[1]) in self.incoming:duplicate_inputs.append(b)
            self.incoming[b]=edge
            if source.type=='Exec':self.outgoing.setdefault(a,[]).append(edge)
        # Detect execution cycles before data/assignment errors obscure them.
        active=set();done=set()
        def visit(nid):
            if nid in active:self.error('EXEC_CYCLE','执行线形成循环；第一版不支持回边。',nid)
            if nid in done:return
            active.add(nid)
            for (node,port),edges in self.outgoing.items():
                if node==nid:
                    if len(edges)>1:self.error('CROSS_BRANCH','同一执行输出不能直接分叉。',nid,port)
                    for e in edges:visit(e.target[0])
            active.remove(nid);done.add(nid)
        if self.g.entry:visit(self.g.entry)
        if duplicate_inputs:self.error('MULTIPLE_INPUT','同一输入只能连接一条线。',*duplicate_inputs[0])
    def walk(self,nid,assigned,declared,stop=None):
        statements=[];region=set();assigned=set(assigned);declared=set(declared)
        while nid and nid!=stop:
            if nid in region:self.error('EXEC_CYCLE','执行循环。',nid)
            n=self.g.nodes[nid];region.add(nid);self.used.add(nid);p=n.properties;k=n.kind;o=self.origin(n)
            if n.disabled:self.error('DISABLED_REACHABLE','执行路径上的节点被禁用，请先断开或重新连接。',n)
            if k in {'entry_input','entry_check'}:
                if n.id!=self.g.entry or k!=('entry_input' if self.g.function=='get_input' else 'entry_check'):self.error('INVALID_ENTRY','函数入口不匹配。',n)
            elif k=='return_input':
                if self.g.function!='get_input':self.error('TYPE_MISMATCH','检查图必须返回测试结果。',n)
                args=tuple(self.input(n,f.name,f'U{f.width}',assigned,declared) for f in self.context.io.inputs)
                statements.append(Return(Expression('input','Input',args,tuple(f.name for f in self.context.io.inputs),o),o));return Block(statements),assigned,declared,True,region
            elif k=='return_result':
                if self.g.function!='check_output' or p.get('result','pass') not in {'pass','win','fail'}:self.error('TYPE_MISMATCH','测试返回值无效。',n)
                statements.append(Return(Expression('result','TestResult',value=p.get('result','pass'),origin=o),o));return Block(statements),assigned,declared,True,region
            elif k=='branch':
                cond=self.input(n,'condition','Bool',assigned,declared);merge=p.get('merge');join=self.g.nodes.get(merge)
                if merge and (not join or join.kind!='merge' or join.properties.get('branch')!=n.id):self.error('INVALID_MERGE','分支缺少配对合流节点。',n)
                left=self.walk(self.next(n,'true'),assigned,declared,merge);right=self.walk(self.next(n,'false'),assigned,declared,merge)
                if left[4]&right[4]:self.error('CROSS_BRANCH','分支在配对合流点之前交叉。',n)
                statements.append(If(cond,left[0],right[0],o));region|=left[4]|right[4]
                if left[3] and right[3]:return Block(statements),assigned,declared,True,region
                if not merge:self.error('MISSING_RETURN','每条分支必须返回或进入配对合流点。',n)
                states=[s[1] for s in [left,right] if not s[3]];assigned=set.intersection(*states)&declared
                self.used.add(merge);region.add(merge);nid=self.next(join);continue
            elif k=='merge':self.error('INVALID_MERGE','合流点只能由配对分支进入。',n)
            elif k in {'local_declare','local_set'}:
                var=self.g.variables.get(p.get('variable'))
                if not var:self.error('UNDECLARED_LOCAL','请选择局部变量。',n)
                has_value=(n.id,'value') in self.incoming or 'value' in p
                if k=='local_declare':
                    if var.id in declared:self.error('DUPLICATE_LOCAL','局部变量重复声明。',n)
                    value=self.input(n,'value',var.type,assigned,declared) if has_value else None
                    statements.append(Declare(var.id,var.type,value,o));declared.add(var.id)
                    if value is not None:assigned.add(var.id)
                else:
                    if var.id not in declared:self.error('UNDECLARED_LOCAL','赋值前必须声明局部变量。',n)
                    statements.append(Assign(var.id,self.input(n,'value',var.type,assigned,declared),o));assigned.add(var.id)
            elif k in {'set_error','ui_text','ui_color','ui_hidden','ui_position'}:
                if self.g.function=='get_input':self.error('ILLEGAL_EFFECT','获取输入图不能修改 UI 或设置错误信息。',n)
                args=[]
                if k.startswith('ui_'):
                    binding=p.get('binding',{});address=self.context.ui_address(binding)
                    if k=='ui_text' and binding.get('kind') not in {'text','table'}:self.error('MISSING_BINDING','此控件不能设置普通文本。',n)
                    args.append(self.constant(address,'Str',n))
                for port in self.ports[n.id]:
                    if port.direction=='in' and port.type!='Exec':args.append(self.input(n,port.name,port.type,assigned,declared))
                name={'set_error':'set_error','ui_text':'ui_set_text','ui_color':'ui_set_color','ui_hidden':'ui_set_hidden','ui_position':'ui_set_position'}[k]
                statements.append(CallStatement(name,tuple(args),o))
            else:self.error('INVALID_EXECUTION','此节点不能连接到执行路径。',n)
            nid=self.next(n)
        if stop and nid==stop:return Block(statements),assigned,declared,False,region
        self.error('MISSING_RETURN','执行路径缺少返回节点。',nid)
    def run(self):
        self.prepare()
        if self.g.entry is None:self.error('INVALID_ENTRY','请设置函数入口。')
        block,*_=self.walk(self.g.entry,set(),set())
        for n in self.g.nodes.values():
            if n.id not in self.used and n.kind!='comment':self.diagnostics.append(BlueprintDiagnostic('UNUSED_NODE','未使用的节点不会生成代码。',self.g.id,n.id,severity='warning'))
        return Function(self.g.function,block,self.origin(self.g.nodes[self.g.entry]))

def analyze(document,context):
    diagnostics=[];functions=[]
    try:validate_structure(document)
    except ValueError as error:return AnalysisResult(None,[BlueprintDiagnostic('INVALID_DOCUMENT',str(error))],context.fingerprint)
    for graph in document.graphs.values():
        try:functions.append(GraphAnalysis(graph,context,diagnostics).run())
        except AnalysisError:pass
        except ValueError as error:diagnostics.append(BlueprintDiagnostic('MISSING_BINDING',str(error),graph.id))
    return AnalysisResult(None if any(d.severity=='error' for d in diagnostics) else Program(functions),diagnostics,context.fingerprint)
