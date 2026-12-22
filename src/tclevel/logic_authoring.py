"""Visual authoring commands over the same AST graph used for source parsing."""
from dataclasses import dataclass
import copy
import json
import re
import uuid
from .logic_graph import GraphNode,GraphEdge,GraphSection,RootLink,VariableSymbol,_syntax_data,normalize_syntax_fields
from .simplex_syntax import parse_simplex,SyntaxNode
from .project import ProjectError

def fresh():return uuid.uuid4().hex

@dataclass(frozen=True)
class NodeTemplate:
    key:str
    title:str
    category:str
    source:str
    form:str='expression'

_TEMPLATES=[
 ('number','数值常量','数据','0'),('string','文本常量','数据','"文本"'),('bool','布尔常量','数据','true'),('identifier','读取变量','数据','value'),
 ('input','读取输入','数据','input.a'),('output','读取输出','数据','output.result'),('member','读取成员','数据','value.member'),('index','数组索引','数据','values[0]'),
 ('binary','运算','运算','0 + 0'),
 ('unary','一元运算','运算','!false'),('cast','类型转换','运算','U8 0'),('ternary','条件选值','运算','true ? 0 : 0'),
 ('call','函数调用（值）','函数','str(0)'),('struct','构造结构体','数据','Input {}'),('array','数组','数据','[0]'),
 ('var','声明变量','变量','var value = 0','statement'),('let','声明不可变值','变量','let value = 0','statement'),('assign','设置变量','变量','value = 0','statement'),
 ('global_variable','声明全局变量','变量','var value = 0','global'),('local_variable','声明局部变量','变量','var value = 0','statement'),
 ('global_var_read','读取全局变量','变量','value','expression'),('local_var_read','读取局部变量','变量','value','expression'),
 ('global_var_set','设置全局变量','变量','value = 0','statement'),('local_var_set','设置局部变量','变量','value = 0','statement'),
 ('if','条件分支','流程','if true {\n} else {\n}','statement'),('while','while 循环','流程','while false {\n}','statement'),
 ('for','for 循环','流程','for i in 0..4 {\n}','statement'),('switch','switch 分支','流程','switch 0\n    case 0 {\n    }\n    default {\n    }','statement'),
 ('return','返回','流程','return pass','statement'),('break','跳出循环','流程','break','statement'),('continue','下一次循环','流程','continue','statement'),
 ('call_statement','调用函数','函数','custom_function()','statement'),('ui_text','设置 UI 文本','UI','ui_set_text("target", "text")','statement'),
 ('ui_color','设置 UI 颜色','UI','ui_set_color("target", 4294967295)','statement'),('ui_hidden','设置 UI 隐藏','UI','ui_set_hidden("target", false)','statement'),
 ('ui_position','设置 UI 位置','UI','ui_set_position("target", 0, 0)','statement'),('function','新建函数','函数','def custom_function() None {\n}','function')]
_TEMPLATES += [('cycle','测试周期','数据','cycle'),('to_text','转换为文本','运算','str(0)'),('concat','拼接文本','运算','"" + ""'),('output_is_z','输出高阻状态','数据','output.result_is_z'),('result','测试结果','数据','pass'),('return_input','返回测试输入','流程','return Input {}','statement'),('return_result','返回测试结果','流程','return pass','statement'),('set_error','设置错误提示','UI','set_error("message")','statement')]
_TEMPLATES += [
 ('const','编译期常量','变量','const #VALUE = 0','statement'),
 ('static_if','编译期分支 #if','流程','#if true {\n} else {\n}','statement'),
 ('function_dot','新建 dot 方法','函数','dot custom_method(value: Int) Int { return value }','function'),
 ('function_binary','新建二元重载','函数','binary +(a: Input, b: Input) Input { return a }','function'),
 ('function_unary','新建一元重载','函数','unary -(a: Input) Input { return a }','function'),
 ('function_index_read','新建下标读取','函数','index_read (value: Input, index: Int) Int { return 0 }','function'),
 ('function_index_write','新建下标写入','函数','index_write ($value: Input, index: Int, item: Int) None {}','function'),
 ('type','类型声明','声明','type CustomType Int','global'),
 ('struct_type','定义结构体','声明','type CustomStruct Struct {\n    field1: Int,\n}','global'),
 ('enum_type','定义枚举','声明','type CustomEnum Enum[first, second]','global'),
 ('extern','外部库声明','声明','extern windows_x64 custom_library','global'),
 ('call_conv','调用约定','声明','call_conv x86_64 custom_conv (\narguments: [rcx],\nreturns: [rax],\nstack_alignment: 16,\nshadow_space: 40,\n)','global'),
 ('asm','汇编块（源码）','高级','asm x86_64 {\n}','statement')]
TEMPLATES={r[0]:NodeTemplate(*r) for r in _TEMPLATES if r[0]!='for'}
TEMPLATES.update({
 'parameter':NodeTemplate('parameter','读取函数参数','数据','value'),
 'enum_value':NodeTemplate('enum_value','枚举值','数据','Int 0'),
 'reference':NodeTemplate('reference','传引用','数据','$value'),
 'call_result':NodeTemplate('call_result','调用并保存结果','函数','var result = custom_function()','statement'),
 'array_length':NodeTemplate('array_length','数组长度','数组与结构','values.len()'),
 'array_set':NodeTemplate('array_set','设置数组元素','数组与结构','values[0] = 0','statement'),
 'field_set':NodeTemplate('field_set','设置结构字段','数组与结构','value.field = 0','statement'),
 'method_call':NodeTemplate('method_call','调用对象方法','函数','value.custom_method()','statement'),
 'assert':NodeTemplate('assert','测试断言','流程','if !true {\nset_error("message")\nreturn fail\n}','statement'),
 'count_loop':NodeTemplate('count_loop','计数循环','流程','while false {}','statement'),
})
def library_templates():return [t for t in TEMPLATES.values() if t.key!='for']

def enum_choices(document):
    result={}
    for section in document.sections:
        for node in section.nodes.values():
            if node.kind!='type_decl':continue
            definition=parse_type_definition(node.fields.get('text',''))
            if definition and definition[0]=='enum':result[definition[1]]=definition[2]
    return result

def set_enum_value(document,node_id,type_name,member):
    if member not in enum_choices(document).get(type_name,[]):raise ProjectError('请选择已定义的枚举类型及其成员。')
    section=section_for(document,node_id);node=section.nodes[node_id];value=child(section,node_id,'value')
    if node.kind!='cast' or not value:raise ProjectError('请选择枚举值节点。')
    node.fields.update(type=type_name,workflow_key='enum_value');value.kind='identifier';value.fields={'name':member,'implicit_default':True}

EXPRESSION_KINDS={'number','string','template','bool','test_result','identifier','global_var_read','local_var_read','enum_value','binary','concat','cycle','to_text','unary','ternary','group','tuple','array','call','member','input_read','output_read','output_is_z','index','cast','generic','type_argument','type_construct','struct_literal','field','raw_expression','param'}
STATEMENT_KINDS={'global_var','var','let','const_decl','static_if','asm_decl','extern_decl','call_conv_decl','function','assign','global_var_set','local_var_set','return','break','continue','if','elif','while','for','switch','expression_statement','comment','type_decl','struct_decl','enum_decl','import_decl','module_decl'}
HIDDEN_FIELDS={'span','leading_comments','trailing_comments','implicit_default','ui_binding_unresolved','items','variable_id','variable_scope','declared_type','input_defaults','call_result','result_of','parameter_id','workflow_key','count_loop','workflow_owner','workflow_role'}

BUILTIN_TYPES=['Int']+[f'U{bits}' for bits in range(1,65)]+[f'S{bits}' for bits in range(1,65)]+['Bool','Str']
SIMPLEX_KEYWORDS={'def','dot','binary','unary','index_read','index_write','return','if','else','elif','while','for','in','switch','case','default','break','continue','var','let','const','type','struct','enum','extern','call_conv','asm','true','false','pass','win','fail'}
def declared_types(document):
    result={}
    for section in document.sections:
        for node in section.nodes.values():
            if node.kind not in {'type_decl','struct_decl','enum_decl'}:continue
            parts=str(node.fields.get('text','')).strip().split(None,2)
            if len(parts)<2:continue
            name=parts[0].lstrip('@');declaration=parts[1]
            kind='struct' if declaration.startswith('Struct') else 'enum' if declaration.startswith('Enum') else 'alias'
            result[name]=kind
    return result
def available_struct_types(document):
    return ['Input','Output']+[name for name,kind in declared_types(document).items() if kind=='struct']
def parse_type_definition(text):
    raw=str(text).strip()
    if raw.startswith('type '):raw=raw[5:].lstrip()
    parts=raw.split(None,2)
    if len(parts)<2:return None
    name=parts[0];declaration=parts[1]
    if declaration.startswith('Struct'):
        body=raw.split('{',1)[1].rsplit('}',1)[0] if '{' in raw and '}' in raw else ''
        fields=[]
        for entry in body.split(','):
            if ':' in entry:
                field_name,field_type=entry.split(':',1);fields.append((field_name.strip(),field_type.strip()))
        return 'struct',name,fields
    if declaration.startswith('Enum') and '[' in raw and ']' in raw:
        members=[value.strip() for value in raw.split('[',1)[1].rsplit(']',1)[0].split(',') if value.strip()]
        return 'enum',name,members
    return 'alias',name,[]
def available_types(document):
    types=list(BUILTIN_TYPES)+['Arr[Int]','Arr[U8]','Arr[Bool]','Arr[Str]']
    custom=[]
    for section in document.sections:
        for node in section.nodes.values():
            if node.kind in {'type_decl','struct_decl','enum_decl'}:
                text=str(node.fields.get('text','')).strip();parts=text.split()
                if parts and parts[0].lstrip('@')[:1].isalpha():custom.append(parts[0].lstrip('@'))
            declared_type=str(node.fields.get('type','')).strip()
            if declared_type.startswith('@'):custom.append(declared_type[1:])
        for value in section.fields.values():
            if isinstance(value,str) and value.startswith('@'):custom.append(value[1:])
    types.extend(f'Arr[{name}]' for name in custom)
    types.extend(custom)
    return list(dict.fromkeys(types))

def section_for(document,node_id):
    section=document.section_for_node(node_id)
    if not section:raise ProjectError('节点不在当前关卡中。')
    return section

def children(section,node_id):return sorted([e for e in section.edges if e.source==node_id],key=lambda e:e.ordinal)
def child(section,node_id,role):return next((section.nodes[e.target] for e in children(section,node_id) if e.role==role),None)

def _insert(section,syntax,x,y,implicit=False,depth=0):
    identity=fresh();fields=copy.deepcopy(normalize_syntax_fields(syntax));fields.update(span=None,leading_comments=list(syntax.leading_comments),trailing_comments=list(syntax.trailing_comments))
    if implicit:fields['implicit_default']=True
    if syntax.kind=='array':fields['items']=[_syntax_data(v) for v in syntax.children]
    node=GraphNode(identity,syntax.kind,fields,x-depth*270,y+depth*70);section.nodes[identity]=node
    if syntax.kind!='array':
        for ordinal,(syntax_child,role) in enumerate(zip(syntax.children,syntax.roles)):
            nested=_insert(section,syntax_child,x,y+ordinal*105,True,depth+1)
            section.edges.append(GraphEdge(fresh(),identity,nested,role,ordinal))
    return identity

def _parse_template(template):
    source=template.source
    if template.form=='expression':source='var __blueprint_value = '+source
    elif template.form=='statement':source='def __blueprint_function() None {\n'+source+'\n}'
    result=parse_simplex(source)
    if not result.program or result.diagnostics:raise ProjectError('节点模板无法解析：'+template.key)
    top=result.program.statements[0]
    if template.form=='expression':return top.children[0]
    if template.form=='statement':return next(c for c,r in zip(top.children,top.roles) if r=='body').children[0]
    return top

def _body(section):
    link=next((r for r in section.root_links if r.role=='body'),None)
    return section.nodes.get(link.target) if link else None

def _detach_statement(section,node_id):
    section.edges[:]=[e for e in section.edges if not (e.target==node_id and section.nodes[e.source].kind=='block')]
    section.root_links[:]=[r for r in section.root_links if r.target!=node_id or r.role not in {'statement'}]

def _sequence(section,block_id):return [e.target for e in children(section,block_id) if e.role=='statement']
def _set_sequence(section,block_id,node_ids):
    section.edges[:]=[e for e in section.edges if not (e.source==block_id and e.role=='statement')]
    section.edges.extend(GraphEdge(fresh(),block_id,nid,'statement',i) for i,nid in enumerate(node_ids))

def add_node(document,section_id,key,x=0,y=0,attach=True):
    if key in {'array_length','array_set','field_set','method_call','assert','count_loop'}:
        from .logic_workflows import create_workflow
        return create_workflow(document,section_id,key,x,y,attach)
    template=TEMPLATES.get(key)
    if template is None:raise ProjectError('未知蓝图节点模板。')
    syntax=copy.deepcopy(_parse_template(template))
    if template.form=='function':
        names={s.function for s in document.sections};base=syntax.fields['name'];name=base;index=1
        while name in names and syntax.fields.get('keyword','def') in {'def','dot'}:index+=1;name=base+'_'+str(index)
        fields={k:v for k,v in syntax.fields.items() if k!='name'}
        section=GraphSection(fresh(),name,name,fields,top_index=max([s.top_index for s in document.sections]+[-1])+1)
        for ordinal,(node,role) in enumerate(zip(syntax.children,syntax.roles)):
            identity=_insert(section,node,x,y);section.root_links.append(RootLink(identity,role,ordinal,section.top_index))
        document.sections.append(section);return section.id
    section=next((s for s in document.sections if s.id==section_id),None)
    if template.form=='global':
        section=next((s for s in document.sections if not s.function and s.title=='全局逻辑'),None)
        if section is None:section=GraphSection(fresh(),'全局逻辑',None,top_index=-1);document.sections.insert(0,section)
    if not section:raise ProjectError('请选择函数或全局分区。')
    if syntax.kind=='global_var' and section.function:syntax.kind='var'
    if syntax.kind in {'var','let','global_var','const_decl'}:
        names={n.fields.get('name') for n in section.nodes.values() if n.kind in {'var','let','global_var','const_decl','param'}};name=syntax.fields.get('name') or 'value';base=name;index=1
        while name in names:index+=1;name=base+str(index)
        syntax.fields['name']=name
    identity=_insert(section,syntax,x,y)
    if key=='concat':section.nodes[identity].kind='concat'
    elif key=='to_text':section.nodes[identity].kind='to_text'
    elif key=='cycle':section.nodes[identity].kind='cycle'
    elif key=='input':section.nodes[identity].kind='input_read'
    elif key=='output':section.nodes[identity].kind='output_read'
    elif key=='output_is_z':section.nodes[identity].kind='output_is_z'
    elif key=='result':section.nodes[identity].kind='test_result';section.nodes[identity].fields={'value':'pass','implicit_default':False}
    elif key=='parameter':
        parameters=[section.nodes[r.target] for r in section.root_links if r.role=='param']
        if not parameters:
            section.nodes.pop(identity,None);raise ProjectError('当前函数没有可读取的参数。')
        section.nodes[identity].fields.update(name=parameters[0].fields['name'],parameter_id=parameters[0].id)
    elif key=='call_result':section.nodes[identity].fields['call_result']=True
    elif key=='enum_value':
        choices=enum_choices(document)
        if not choices:
            section.nodes.pop(identity,None);raise ProjectError('请先定义枚举类型，再放置枚举值节点。')
        type_name=next(iter(choices));set_enum_value(document,identity,type_name,choices[type_name][0])
    if syntax.kind in {'global_var','var','let','const_decl'}:
        node=section.nodes[identity];variable_id=fresh();scope='local' if section.function else 'global'
        storage={'global_var':'var','const_decl':'const'}.get(syntax.kind,syntax.kind)
        variable_type=syntax.children[0].fields.get('type','Bool' if syntax.children and syntax.children[0].kind=='bool' else 'Str' if syntax.children and syntax.children[0].kind in {'string','template'} else 'Int')
        node.fields.update(variable_id=variable_id,variable_scope=scope,declared_type=variable_type)
        document.variables[variable_id]=VariableSymbol(variable_id,node.fields.get('name',''),variable_type,storage,scope,section.id if scope=='local' else None,identity)
    if key in {'global_var_read','local_var_read'}:
        section.nodes[identity].kind=key
    elif key in {'global_var_set','local_var_set'}:
        node=section.nodes[identity];node.kind=key
        target=child(section,identity,'target')
        if target:target.kind='global_var_read' if key=='global_var_set' else 'local_var_read'
    if template.form in {'statement','global'} and attach:
        block=_body(section)
        if block:
            sequence=_sequence(section,block.id)
            # A newly placed statement should execute before a final return.
            at=len(sequence)-1 if sequence and section.nodes[sequence[-1]].kind=='return' and syntax.kind!='return' else len(sequence)
            sequence.insert(at,identity);_set_sequence(section,block.id,sequence)
        else:
            top_index=max([r.top_index for s in document.sections for r in s.root_links]+[s.top_index for s in document.sections]+[-1])+1
            section.root_links.append(RootLink(identity,'statement',len(section.root_links),top_index))
    return identity

def validate_graph(document):
    for section in document.sections:
        active=set();visited=set()
        def walk(nid):
            if nid in active:raise ProjectError('连线会形成循环或让分支包含自身。')
            if nid in visited:return
            if nid not in section.nodes:raise ProjectError('连线引用不存在的节点。')
            active.add(nid)
            for edge in children(section,nid):walk(edge.target)
            active.remove(nid);visited.add(nid)
        for nid in section.nodes:walk(nid)
        parents={nid:[] for nid in section.nodes}
        for edge in section.edges:parents[edge.target].append(edge.source)
        expansions={}
        def uses(nid):
            if nid in expansions:return expansions[nid]
            node=section.nodes[nid]
            result=1 if node.kind in STATEMENT_KINDS or not parents[nid] else min(2,sum(uses(parent) for parent in parents[nid]))
            expansions[nid]=result;return result
        for node in section.nodes.values():
            if ((node.kind=='call' and function_name(section,node) not in {'str'}) or _embedded_effectful(node.fields)) and uses(node.id)>1:
                raise ProjectError('此表达式包含函数调用，多个使用点会重复执行。请先“调用并保存结果”，再复用变量读取。')

def _embedded_effectful(fields):
    def effect(value):
        if not isinstance(value,dict):return False
        if value.get('kind')=='call':
            callee=next((c for c,r in zip(value.get('children',[]),value.get('roles',[])) if r=='callee'),{})
            if callee.get('kind')!='identifier' or callee.get('fields',{}).get('name')!='str':return True
        if value.get('kind')=='template' and interpolation(value.get('fields',{}).get('text','')):return True
        return any(effect(c) for c in value.get('children',[]))
    def interpolation(text):
        # Interpolated expressions are compact tokens; function or method calls
        # inside braces must not be duplicated when the text output is shared.
        return bool(re.search(r'\{[^{}]*\(',str(text)))
    return any(effect(item) for item in fields.get('items',[])) or interpolation(fields.get('text',''))

def repeatable_expression(document,section,node_id,seen=None):
    seen=set() if seen is None else seen
    if node_id in seen:return True
    seen.add(node_id);node=section.nodes[node_id]
    if node.kind=='call' and function_name(section,node) not in {'str'}:return False
    if _embedded_effectful(node.fields):return False
    return all(repeatable_expression(document,section,e.target,seen) for e in children(section,node_id))

def protected_workflow_node(section,node_id):
    pending=[node_id];seen=set()
    while pending:
        identity=pending.pop()
        if identity in seen:continue
        seen.add(identity);node=section.nodes.get(identity)
        if node and node.fields.get('workflow_owner'):return True
        for edge in section.edges:
            if edge.target!=identity:continue
            if section.nodes[edge.source].fields.get('count_loop') and edge.role=='condition':return True
            pending.append(edge.source)
    return False

def connect_data(document,producer,consumer,role,ordinal):
    section=section_for(document,consumer)
    if producer not in section.nodes:raise ProjectError('不能跨函数连接数据；请用参数或函数调用传值。')
    source=section.nodes[producer]
    parent=section.nodes[consumer]
    if protected_workflow_node(section,consumer):raise ProjectError('计数循环的初始化和步进由循环属性管理。')
    if parent.fields.get('workflow_key')=='assert' and role=='condition':
        condition=child(section,consumer,'condition')
        operand=next(iter(children(section,condition.id)),None) if condition and condition.kind=='unary' else None
        if not operand:raise ProjectError('断言条件结构无效。')
        return connect_data(document,producer,condition.id,operand.role,operand.ordinal)
    if role=='target' and parent.kind in {'global_var_set','local_var_set'}:
        raise ProjectError('变量设置目标由变量选择器决定，不能连接普通数据。')
    if source.fields.get('call_result') or source.fields.get('workflow_role')=='initializer':
        symbol=document.variables.get(source.fields.get('variable_id'))
        if not symbol:raise ProjectError('调用结果没有绑定变量。')
        if symbol.type=='None':raise ProjectError('此调用没有返回值，请使用“调用函数”。')
        read=next((n for n in section.nodes.values() if n.fields.get('result_of')==producer),None)
        if read is None:
            identity=_insert(section,SyntaxNode('identifier',{'name':symbol.name}),source.x,source.y)
            read=section.nodes[identity];read.kind='local_var_read' if symbol.scope=='local' else 'global_var_read'
            read.fields.update(variable_id=symbol.id,variable_scope=symbol.scope,result_of=source.fields.get('workflow_owner',producer))
        return connect_data(document,read.id,consumer,role,ordinal)
    if parent.kind=='struct_literal' and role=='field':
        wrapper=next((e for e in children(section,consumer) if e.role=='field' and e.ordinal==ordinal),None)
        field=section.nodes.get(wrapper.target) if wrapper else None
        value=next((e for e in children(section,field.id) if e.role=='value'),None) if field else None
        if not field or field.kind!='field' or not value:raise ProjectError('结构字段输入不存在。')
        return connect_data(document,producer,field.id,'value',value.ordinal)
    if source.kind not in EXPRESSION_KINDS:raise ProjectError('此节点不提供表达式值。')
    target=next((e for e in section.edges if e.source==consumer and e.role==role and e.ordinal==ordinal),None)
    if not target:raise ProjectError('目标数据引脚不存在。')
    if section.nodes[target.target].kind=='block':raise ProjectError('执行分支不能连接数据。')
    if any(e.target==producer and e is not target for e in section.edges) and not repeatable_expression(document,section,producer):
        raise ProjectError('此表达式包含函数调用，多个使用点会重复执行。请先“调用并保存结果”，再复用变量读取。')
    from .logic_graph import _syntax_from_graph
    key=f'{role}:{ordinal}';defaults=parent.fields.setdefault('input_defaults',{})
    if key not in defaults:defaults[key]=_syntax_data(_syntax_from_graph(document,section,target.target))
    previous=target.target;target.target=producer
    try:validate_graph(document)
    except Exception:target.target=previous;raise

def disconnect_data(document,producer,consumer,role,ordinal):
    section=section_for(document,consumer)
    if protected_workflow_node(section,consumer):raise ProjectError('计数循环的初始化和步进由循环属性管理。')
    parent=section.nodes[consumer]
    if parent.fields.get('workflow_key')=='assert' and role=='condition':
        condition=child(section,consumer,'condition')
        operand=next(iter(children(section,condition.id)),None) if condition else None
        return disconnect_data(document,producer,condition.id,operand.role,operand.ordinal) if operand else False
    if parent.kind=='struct_literal' and role=='field':
        wrapper=next((e for e in children(section,consumer) if e.role=='field' and e.ordinal==ordinal),None)
        value=child(section,wrapper.target,'value') if wrapper else None
        edge=next((e for e in children(section,wrapper.target) if e.role=='value'),None) if wrapper else None
        return disconnect_data(document,producer,wrapper.target,'value',edge.ordinal) if value and edge else False
    edge=next((e for e in section.edges if e.source==consumer and e.target==producer and e.role==role and e.ordinal==ordinal),None)
    if not edge:return False
    section.edges.remove(edge)
    from .logic_graph import _syntax_data_node
    saved=parent.fields.get('input_defaults',{}).get(f'{role}:{ordinal}')
    if saved:replacement=_syntax_data_node(saved)
    else:
        expected=section.fields.get('return_type') if parent.kind=='return' else None
        replacement=SyntaxNode('struct_literal',{'type':expected}) if expected in {'Input','Output'} or declared_types(document).get(expected)=='struct' else SyntaxNode('identifier',{'name':'pass'}) if expected=='TestResult' else SyntaxNode('string',{'text':'""'}) if parent.kind=='concat' or expected=='Str' else SyntaxNode('bool',{'value':'true'}) if role=='condition' else SyntaxNode('identifier',{'name':'value'}) if role in {'target','callee'} else SyntaxNode('number',{'text':'0'})
    default_id=_insert(section,replacement,parent.x-270,parent.y,True)
    section.edges.append(GraphEdge(fresh(),consumer,default_id,role,ordinal))
    validate_graph(document);return True

@dataclass(frozen=True)
class ConnectionRef:
    kind:str
    section_id:str
    source_id:str=''
    target_id:str=''
    block_id:str=''
    role:str=''
    ordinal:int=0

def disconnect_connection(document,reference):
    section=next((s for s in document.sections if s.id==reference.section_id),None)
    if not section:return False
    if reference.kind=='data':
        return disconnect_data(document,reference.source_id,reference.target_id,reference.role,reference.ordinal)
    if reference.kind=='sequence':
        block=section.nodes.get(reference.block_id)
        if not block or block.kind!='block':return False
        sequence=_sequence(section,block.id)
        if reference.target_id not in sequence:return False
        from .logic_workflows import detach_counted_loop
        if detach_counted_loop(document,reference.target_id):return True
        sequence.remove(reference.target_id);_set_sequence(section,block.id,sequence);validate_graph(document);return True
    if reference.kind in {'case','elif'}:
        if reference.target_id not in section.nodes:return False
        if reference.kind=='elif':
            target=reference.target_id
            incoming=next((e for e in section.edges if e.target==target and e.role=='else'),None)
            continuation=next((e for e in section.edges if e.source==target and e.role=='else'),None)
            if incoming:
                section.edges.remove(incoming)
                if continuation:
                    continuation.source=incoming.source;continuation.role=incoming.role;continuation.ordinal=incoming.ordinal
            section.edges[:]=[e for e in section.edges if e.source!=target]
            section.nodes.pop(target,None);validate_graph(document);return True
        delete_nodes(document,[reference.target_id]);validate_graph(document);return True
    return False

def connect_exec(document,source,port,target):
    if source==target:raise ProjectError('执行引脚不能连接回自身；请使用循环节点。')
    section=section_for(document,target)
    if protected_workflow_node(section,target):raise ProjectError('不能单独移动计数循环的初始化或步进。')
    if section.nodes[target].kind not in STATEMENT_KINDS:raise ProjectError('执行线只能连接语句节点。')
    if source==section.id:
        block=_body(section);position=0
    elif source in section.nodes:
        node=section.nodes[source]
        if port.startswith('case:'):
            case=section.nodes.get(port.split(':',1)[1]);block=child(section,case.id,'body') if case else None;position=0
        elif port in {'then','else','body'}:block=child(section,source,port);position=0
        else:
            edge=next((e for e in section.edges if e.target==source and section.nodes[e.source].kind=='block'),None)
            block=section.nodes[edge.source] if edge else None;sequence=_sequence(section,block.id) if block else [];position=sequence.index(source)+1 if source in sequence else 0
    else:raise ProjectError('执行来源不属于当前函数。')
    if not block:raise ProjectError('请把执行线接在函数入口、分支或已经连接的语句之后。')
    if source in section.nodes and section.nodes[source].fields.get('count_loop') and port=='body':position=max(1,position)
    from .logic_workflows import attach_counted_loop
    if attach_counted_loop(document,target,block.id,position):return
    _detach_statement(section,target);sequence=_sequence(section,block.id)
    if source in sequence and port not in {'then','else','body'}:position=sequence.index(source)+1
    sequence.insert(min(position,len(sequence)),target);_set_sequence(section,block.id,sequence);validate_graph(document)

def delete_nodes(document,node_ids):
    node_ids=list(dict.fromkeys(node_ids));removed=set(node_ids)
    for nid in list(node_ids):
        section=document.section_for_node(nid)
        if not section:continue
        if protected_workflow_node(section,nid) and section.nodes[nid].fields.get('workflow_owner') not in removed:raise ProjectError('请删除整个计数循环，不能单独删除初始化或步进。')
        metadata=section.nodes[nid].fields.get('count_loop')
        if not metadata:continue
        roots=[metadata['initializer_id']]+[e.target for e in children(section,nid)];pending=list(roots);group={nid}
        while pending:
            value=pending.pop()
            if value in group:continue
            group.add(value);pending.extend(e.target for e in children(section,value))
            nested=section.nodes[value].fields.get('count_loop')
            if nested:pending.append(nested['initializer_id'])
        preserve={e.target for e in section.edges if e.target in group and e.source not in group and e.target!=nid and section.nodes[e.target].kind in EXPRESSION_KINDS}
        preserve.update(r.target for r in section.root_links if r.role=='param' and r.target in group)
        pending=list(preserve)
        while pending:
            value=pending.pop()
            for edge in children(section,value):
                if edge.target not in preserve:preserve.add(edge.target);pending.append(edge.target)
        for value in group-preserve-removed:removed.add(value);node_ids.append(value)
    removed_sections={section.id for section in document.sections if section.id in removed}
    for variable_id,symbol in list(document.variables.items()):
        if symbol.owner_function_id in removed_sections:
            document.variables.pop(variable_id,None)
    for variable_id,symbol in list(document.variables.items()):
        if symbol.declaration_node_id not in removed:continue
        references=[node for section in document.sections for node in section.nodes.values()
            if node.fields.get('variable_id')==variable_id and node.id!=symbol.declaration_node_id and node.id not in removed]
        if references:raise ProjectError('变量仍被引用，不能删除：'+symbol.name)
        document.variables.pop(variable_id,None)
    for nid in node_ids:
        section=document.section_for_node(nid)
        if not section:
            document.sections[:]=[s for s in document.sections if s.id!=nid];continue
        for edge in list(section.edges):
            if edge.target!=nid:continue
            if edge.source in removed:continue
            parent=section.nodes[edge.source]
            if parent.kind=='block' or (parent.kind=='switch' and section.nodes[nid].kind=='case'):section.edges.remove(edge)
            else:
                disconnect_data(document,nid,edge.source,edge.role,edge.ordinal)
        section.edges[:]=[e for e in section.edges if e.source!=nid]
        section.root_links[:]=[r for r in section.root_links if r.target!=nid];section.nodes.pop(nid,None)

def function_name(section,node):
    if node.kind=='expression_statement':node=child(section,node.id,'expression') or node
    elif node.fields.get('call_result'):node=child(section,node.id,'value') or node
    if node.kind=='call':
        callee=child(section,node.id,'callee')
        if callee and callee.kind=='identifier':return callee.fields.get('name','')
    return None


def _default_expression(type_name):
    if type_name=='Bool':source='false'
    elif type_name=='Str':source='""'
    elif type_name.startswith('Arr[') and type_name.endswith(']'):
        source=f'array(<{type_name[4:-1]}>, 0)'
    else:source=f'{type_name} 0'
    parsed=parse_simplex('var __default = '+source)
    if not parsed.program or parsed.diagnostics:raise ProjectError('变量类型无效。')
    return parsed.program.statements[0].children[0]


def _is_numeric_type(type_name):
    return type_name=='Int' or (type_name[:1] in {'U','S'} and type_name[1:].isdigit())


def _replace_expression(section,parent_id,role,ordinal,syntax):
    edge=next((item for item in section.edges if item.source==parent_id and item.role==role and item.ordinal==ordinal),None)
    if not edge:return False
    old_ids=set();stack=[edge.target]
    while stack:
        node_id=stack.pop()
        if node_id in old_ids or node_id not in section.nodes:continue
        old_ids.add(node_id);stack.extend(item.target for item in section.edges if item.source==node_id)
    external_roots={link.target for link in section.root_links if link.target in old_ids}
    external_roots.update(item.target for item in section.edges
        if item is not edge and item.target in old_ids and item.source not in old_ids)
    preserved=set();stack=list(external_roots)
    while stack:
        node_id=stack.pop()
        if node_id in preserved or node_id not in section.nodes:continue
        preserved.add(node_id);stack.extend(item.target for item in section.edges if item.source==node_id)
    removable=old_ids-preserved
    section.edges[:]=[item for item in section.edges if item is edge or (item.source not in removable and item.target not in removable)]
    for node_id in removable:section.nodes.pop(node_id,None)
    parent=section.nodes[parent_id]
    edge.target=_insert(section,syntax,parent.x-270,parent.y,True)
    return True


def _apply_variable_type(section,parent_id,type_name):
    values=children(section,parent_id)
    value_edge=next((edge for edge in values if edge.role=='value'),None)
    if not value_edge:return
    value=section.nodes.get(value_edge.target)
    compatible=bool(value) and (
        value.kind=='bool' and type_name=='Bool'
        or value.kind in {'string','template'} and type_name=='Str'
        or value.kind=='array' and type_name.startswith('Arr[')
        or value.kind in {'cast','type_construct'} and value.fields.get('type')==type_name
    )
    if compatible:return
    numeric_cast=bool(value and value.kind=='cast' and _is_numeric_type(type_name)
        and _is_numeric_type(str(value.fields.get('type',''))))
    if numeric_cast:value.fields['type']=type_name
    else:_replace_expression(section,parent_id,value_edge.role,value_edge.ordinal,_default_expression(type_name))


def _variable_references(document,variable_id):
    return [(section,n) for section in document.sections for n in section.nodes.values()
        if n.fields.get('variable_id')==variable_id and n.id!=document.variables[variable_id].declaration_node_id]


def add_variable(document,name,type,storage,scope,owner_function_id=None):
    name=name.strip()
    if not name:raise ProjectError('变量名称不能为空。')
    if storage not in {'var','let','const'}:raise ProjectError('变量存储类别无效。')
    if scope not in {'global','local'}:raise ProjectError('变量作用域无效。')
    if storage=='const' and not name.startswith('#'):name='#'+name
    if not name.lstrip('#').replace('_','a').isalnum() or name.lstrip('#')[:1].isdigit():raise ProjectError('变量名称无效。')
    if scope=='local':
        section=next((s for s in document.sections if s.id==owner_function_id and s.function),None)
        if not section:raise ProjectError('局部变量必须选择一个已有蓝图函数。')
    else:
        section=next((s for s in document.sections if not s.function),None)
        if section is None:
            section=GraphSection(fresh(),'全局逻辑',None,{},top_index=-1);document.sections.insert(0,section)
    if any(symbol.name==name and symbol.scope==scope and symbol.owner_function_id==(section.id if scope=='local' else None) for symbol in document.variables.values()):
        raise ProjectError('当前作用域已有同名变量。')
    expression=_default_expression(type)
    kind='const_decl' if storage=='const' else 'var' if storage=='var' else 'let'
    if scope=='global':kind='const_decl' if storage=='const' else 'let' if storage=='let' else 'global_var'
    syntax=SyntaxNode(kind,{'name':name,'type':None},[expression],['value'])
    x=max([n.x for n in section.nodes.values()]+[0])+300;y=max([n.y for n in section.nodes.values()]+[0])
    identity=_insert(section,syntax,x,y)
    variable_id=fresh();node=section.nodes[identity];node.fields.update(variable_id=variable_id,variable_scope=scope,declared_type=type)
    document.variables[variable_id]=VariableSymbol(variable_id,name,type,storage,scope,section.id if scope=='local' else None,identity)
    if scope=='global':
        section.root_links.append(RootLink(identity,'statement',len(section.root_links),max([r.top_index for s in document.sections for r in s.root_links]+[section.top_index])+1))
    else:
        block=_body(section)
        if not block:raise ProjectError('函数缺少语句块。')
        sequence=_sequence(section,block.id)
        at=len(sequence)-1 if sequence and section.nodes[sequence[-1]].kind=='return' else len(sequence)
        sequence.insert(at,identity);_set_sequence(section,block.id,sequence)
    return variable_id


def rename_variable(document,variable_id,name):
    symbol=document.variables.get(variable_id)
    if not symbol:raise ProjectError('变量不存在。')
    declaration=document.section_for_node(symbol.declaration_node_id)
    if declaration and declaration.nodes[symbol.declaration_node_id].fields.get('workflow_owner'):raise ProjectError('计数变量由循环节点管理，不能单独改名。')
    name=name.strip()
    if not name:raise ProjectError('变量名称不能为空。')
    if symbol.storage=='const' and not name.startswith('#'):name='#'+name
    if any(other.id!=variable_id and other.name==name and other.scope==symbol.scope and other.owner_function_id==symbol.owner_function_id for other in document.variables.values()):
        raise ProjectError('当前作用域已有同名变量。')
    symbol.name=name
    for section in document.sections:
        node=section.nodes.get(symbol.declaration_node_id)
        if node:node.fields['name']=name
        for candidate in section.nodes.values():
            if candidate.fields.get('variable_id')==variable_id:candidate.fields['name']=name


def change_variable_type(document,variable_id,type):
    symbol=document.variables.get(variable_id)
    if not symbol:raise ProjectError('变量不存在。')
    _default_expression(type)
    symbol.type=type
    for section in document.sections:
        declaration=section.nodes.get(symbol.declaration_node_id)
        if declaration:
            declaration.fields['declared_type']=type
            _apply_variable_type(section,declaration.id,type)
        for node in list(section.nodes.values()):
            if node.kind not in {'global_var_set','local_var_set'} or node.fields.get('variable_id')!=variable_id:continue
            _apply_variable_type(section,node.id,type)


def delete_variable(document,variable_id):
    symbol=document.variables.get(variable_id)
    if not symbol:raise ProjectError('变量不存在。')
    references=_variable_references(document,variable_id)
    if references:
        labels=[f'{section.title}/{node.id[:8]}' for section,node in references]
        raise ProjectError('变量仍被引用，不能删除：'+'、'.join(labels))
    delete_nodes(document,[symbol.declaration_node_id])
    document.variables.pop(variable_id,None)


def _outgoing_edges(section,node_id,role=None):
    return sorted([e for e in section.edges if e.source==node_id and (role is None or e.role==role)],key=lambda e:e.ordinal)


def bind_variable_node(document,node_id,variable_id):
    section=section_for(document,node_id);symbol=document.variables.get(variable_id)
    if not symbol:raise ProjectError('变量不存在。')
    if symbol.scope=='local' and symbol.owner_function_id!=section.id:raise ProjectError('局部变量只能在其所属函数中读取。')
    node=section.nodes[node_id];node.fields.update(name=symbol.name,variable_id=symbol.id,variable_scope=symbol.scope)
    if node.kind in {'assign','global_var_set','local_var_set'}:
        node.kind='local_var_set' if symbol.scope=='local' else 'global_var_set'
        targets=[edge for edge in children(section,node.id) if edge.role=='target']
        if targets:
            target=section.nodes[targets[0].target];target.fields.update(name=symbol.name,variable_id=symbol.id,variable_scope=symbol.scope)
            target.kind='local_var_read' if symbol.scope=='local' else 'global_var_read'
    else:node.kind='local_var_read' if symbol.scope=='local' else 'global_var_read'
    return node.id


def add_parameter(document,section_id,name,typ):
    section=next(s for s in document.sections if s.id==section_id)
    if not section.function:raise ProjectError('只有函数可以添加参数。')
    params=[section.nodes[r.target] for r in section.root_links if r.role=='param']
    if any(p.fields.get('name')==name for p in params):raise ProjectError('参数名重复。')
    syntax=SyntaxNode('param',{'name':name,'type':typ})
    identity=_insert(section,syntax,0,0)
    body=[r for r in section.root_links if r.role!='param']
    section.root_links=[r for r in section.root_links if r.role=='param']+[RootLink(identity,'param',len(params),section.top_index)]+body
    for i,r in enumerate(section.root_links):r.ordinal=i
    return identity


def add_argument(document,node_id):
    section=section_for(document,node_id);node=section.nodes[node_id]
    if node.kind=='expression_statement':node=child(section,node_id,'expression') or node
    if node.kind!='call':raise ProjectError('请先选择函数调用节点。')
    existing=children(section,node.id);identity=_insert(section,SyntaxNode('number',{'text':'0'}),node.x-280,node.y,True)
    section.edges.append(GraphEdge(fresh(),node.id,identity,'argument',max([e.ordinal for e in existing]+[-1])+1))
    return identity


BUILTIN_FUNCTION_ARITY={'str':1,'set_error':1,'ui_set_text':2,'ui_set_color':2,'ui_set_hidden':2,'ui_set_position':3}
from .host_api import HOST_FUNCTIONS
BUILTIN_FUNCTION_ARITY.update({name:len(spec.parameters) for name,spec in HOST_FUNCTIONS.items()})

def call_parameter_counts(document,name):
    counts={BUILTIN_FUNCTION_ARITY[name]} if name in BUILTIN_FUNCTION_ARITY else set()
    if name in HOST_FUNCTIONS and HOST_FUNCTIONS[name].arities:counts=set(HOST_FUNCTIONS[name].arities)
    for section in document.sections:
        if section.function!=name:continue
        counts.add(sum(1 for link in section.root_links if link.role=='param'))
    return sorted(counts)


def infer_call_parameter_count(document,node_id,name):
    section=section_for(document,node_id);node=section.nodes[node_id]
    if node.kind=='expression_statement':node=child(section,node_id,'expression') or node
    elif node.fields.get('call_result'):node=child(section,node_id,'value') or node
    current=sum(1 for edge in children(section,node.id) if edge.role=='argument')
    counts=call_parameter_counts(document,name)
    return current if current in counts else counts[0] if counts else current


def set_call_argument_count(document,node_id,count):
    section=section_for(document,node_id);node=section.nodes[node_id]
    if node.kind=='expression_statement':node=child(section,node_id,'expression') or node
    elif node.fields.get('call_result'):node=child(section,node_id,'value') or node
    if node.kind!='call':raise ProjectError('请先选择函数调用节点。')
    arguments=sorted([edge for edge in children(section,node.id) if edge.role=='argument'],key=lambda edge:edge.ordinal)
    if len(arguments)>count:section.edges[:]=[edge for edge in section.edges if edge not in arguments[count:]]
    for _ in range(max(0,count-len(arguments))):add_argument(document,node.id)
    arguments=sorted([edge for edge in children(section,node.id) if edge.role=='argument'],key=lambda edge:edge.ordinal)
    for ordinal,edge in enumerate(arguments):edge.ordinal=ordinal


def duplicate_nodes(document,node_ids,dx=40,dy=80):
    result=[];mapping={};owners={}
    def clone(section,identity):
        if identity in mapping:return mapping[identity]
        node=section.nodes[identity];new=copy.deepcopy(node);new.id=fresh();new.x+=dx;new.y+=dy
        mapping[identity]=new.id;owners[identity]=section;section.nodes[new.id]=new
        for edge in list(children(section,identity)):
            section.edges.append(GraphEdge(fresh(),new.id,clone(section,edge.target),edge.role,edge.ordinal))
        # A counted loop's initializer is an execution sibling, not an AST child.
        metadata=node.fields.get('count_loop')
        if metadata:
            initializer=metadata.get('initializer_id')
            if initializer not in section.nodes:raise ProjectError('计数循环缺少初始化节点，不能复制。')
            clone(section,initializer)
        return new.id
    selected=[]
    for nid in dict.fromkeys(node_ids):
        section=section_for(document,nid)
        if section.nodes[nid].kind in {'block','param'}:continue
        selected.append((section,nid));result.append(clone(section,nid))
    symbol_mapping={}
    for old_id,new_id in mapping.items():
        section=owners[old_id];node=section.nodes[new_id];old_symbol=document.variables.get(node.fields.get('variable_id'))
        if not old_symbol or old_symbol.declaration_node_id!=old_id:continue
        names={v.name for v in document.variables.values() if v.scope==old_symbol.scope and v.owner_function_id==old_symbol.owner_function_id}
        names.update(n.fields.get('name') for n in section.nodes.values() if n.kind=='param')
        base=old_symbol.name;name=base+'_copy';index=2
        while name in names:name=base+'_copy'+str(index);index+=1
        symbol_id=fresh();new_symbol=copy.deepcopy(old_symbol);new_symbol.id=symbol_id;new_symbol.name=name;new_symbol.declaration_node_id=new_id
        document.variables[symbol_id]=new_symbol;symbol_mapping[old_symbol.id]=new_symbol
        node.fields.update(variable_id=symbol_id,name=name)
    for old_id,new_id in mapping.items():
        node=owners[old_id].nodes[new_id];old_var=owners[old_id].nodes[old_id].fields.get('variable_id')
        if old_var in symbol_mapping:
            symbol=symbol_mapping[old_var];node.fields.update(variable_id=symbol.id,name=symbol.name)
        if node.fields.get('result_of') in mapping:node.fields['result_of']=mapping[node.fields['result_of']]
        if node.fields.get('workflow_owner') in mapping:node.fields['workflow_owner']=mapping[node.fields['workflow_owner']]
        metadata=node.fields.get('count_loop')
        if metadata:
            for key in ('initializer_id','increment_id'):
                metadata[key]=mapping.get(metadata[key],metadata[key])
            symbol=symbol_mapping.get(metadata.get('counter_symbol_id'))
            if symbol:metadata.update(counter_symbol_id=symbol.id,index=symbol.name)
    for section,nid in selected:
        original=section.nodes[nid];identity=mapping[nid]
        if original.kind not in STATEMENT_KINDS:continue
        parent=next((section.nodes[e.source] for e in section.edges if e.target==nid and section.nodes[e.source].kind=='block'),None)
        # A copied ancestor already owns this node, and drafts stay disconnected.
        if parent and parent.id in mapping:continue
        block=parent
        if block:
            sequence=_sequence(section,block.id);at=sequence.index(nid)+1 if nid in sequence else 0
            from .logic_workflows import attach_counted_loop
            if attach_counted_loop(document,identity,block.id,at):continue
            sequence.insert(at,identity);_set_sequence(section,block.id,sequence)
        elif any(link.target==nid for link in section.root_links):
            index=max([r.top_index for s in document.sections for r in s.root_links]+[0])+1
            section.root_links.append(RootLink(identity,'statement',len(section.root_links),index))
    return result

def paste_nodes(document,snapshot,node_ids,dx=50,dy=80):
    """Clone the captured graph rather than the possibly edited/deleted originals."""
    temporary=copy.deepcopy(snapshot);original_ids=set(temporary.node_ids())
    result=duplicate_nodes(temporary,node_ids,dx,dy);new_ids=set(temporary.node_ids())-original_ids
    new_symbols={key:s for key,s in temporary.variables.items() if s.declaration_node_id in new_ids}
    for old in temporary.sections:
        target=next((s for s in document.sections if s.id==old.id),None)
        chosen=[nid for nid in result if nid in old.nodes]
        if not chosen:continue
        if target is None:raise ProjectError('原函数已经删除，不能把节点粘贴到其他函数。')
        for nid in new_ids & old.nodes.keys():
            node=old.nodes[nid];variable=node.fields.get('variable_id')
            if variable and variable not in document.variables and variable not in new_symbols:raise ProjectError('复制节点引用的原变量已被删除，请重新绑定变量。')
        target.nodes.update({nid:old.nodes[nid] for nid in new_ids & old.nodes.keys()})
        target.edges.extend(e for e in old.edges if e.source in new_ids)
        for nid in chosen:
            if old.nodes[nid].kind not in STATEMENT_KINDS:continue
            parent=next((e.source for e in old.edges if e.target==nid and old.nodes[e.source].kind=='block'),None)
            if parent in new_ids:continue
            if parent is None and not any(link.target==nid for link in old.root_links):continue
            block=_body(target)
            if block:
                sequence=_sequence(target,block.id);at=len(sequence)-1 if sequence and target.nodes[sequence[-1]].kind=='return' else len(sequence)
                from .logic_workflows import attach_counted_loop
                if attach_counted_loop(document,nid,block.id,at):continue
                sequence.insert(at,nid);_set_sequence(target,block.id,sequence)
            else:
                index=max([r.top_index for s in document.sections for r in s.root_links]+[0])+1
                target.root_links.append(RootLink(nid,'statement',len(target.root_links),index))
    for symbol in new_symbols.values():
        names={s.name for s in document.variables.values() if s.scope==symbol.scope and s.owner_function_id==symbol.owner_function_id}
        owner=next((section for section in document.sections if section.id==symbol.owner_function_id),None)
        if owner:names.update(node.fields.get('name') for node in owner.nodes.values() if node.kind=='param')
        base=symbol.name;name=base;index=2
        while name in names:name=base+str(index);index+=1
        if name!=symbol.name:
            symbol.name=name
            for section in document.sections:
                for node in section.nodes.values():
                    if node.fields.get('variable_id')==symbol.id:node.fields['name']=name
                    metadata=node.fields.get('count_loop')
                    if metadata and metadata.get('counter_symbol_id')==symbol.id:metadata['index']=name
        document.variables[symbol.id]=symbol
    return result

def synchronize_metadata(document):
    from .logic_graph import _infer_graph_type
    for section in document.sections:
        for node in section.nodes.values():
            symbol=document.variables.get(node.fields.get('variable_id'))
            if symbol and symbol.declaration_node_id==node.id:
                value=child(section,node.id,'value')
                if value:
                    symbol.type=_infer_graph_type(document,section,value.id,document.variables)
                    if 'declared_type' in node.fields:node.fields['declared_type']=symbol.type


def arrange_nodes(document,section_id=None):
    for section in document.sections:
        if section_id and section.id!=section_id:continue
        line=[0];seen=set()
        def visit(nid,depth):
            if nid in seen:return
            seen.add(nid);node=section.nodes[nid]
            if node.kind in {'block','param'}:
                for e in children(section,nid):visit(e.target,depth)
                return
            node.x=320-depth*300;node.y=line[0]*150;line[0]+=1
            for e in children(section,nid):visit(e.target,depth+1 if section.nodes[e.target].kind!='block' else depth)
        for root in section.root_links:visit(root.target,0)
        for nid in list(section.nodes):
            if nid not in seen:visit(nid,1)


def add_case(document,node_id):
    section=section_for(document,node_id)
    if section.nodes[node_id].kind!='switch':raise ProjectError('请先选择 switch 节点。')
    cases=[e for e in children(section,node_id) if e.role=='case']
    from .logic_graph import _syntax_from_graph
    from .simplex_printer import _expression
    used={_expression(_syntax_from_graph(document,section,v.id)) for e in cases if (v:=child(section,e.target,'value'))}
    value=0
    while str(value) in used:value+=1
    syntax=SyntaxNode('case',{'default':False},[SyntaxNode('number',{'text':str(value)}),SyntaxNode('block')],['value','body'])
    source=section.nodes[node_id];identity=_insert(section,syntax,source.x+320,source.y+180+value*150)
    at=next((e.ordinal for e in cases if section.nodes[e.target].fields.get('default')),max([e.ordinal for e in children(section,node_id)]+[0])+1)
    for e in section.edges:
        if e.source==node_id and e.ordinal>=at:e.ordinal+=1
    section.edges.append(GraphEdge(fresh(),node_id,identity,'case',at));return identity


def set_switch_case_value(document,case_id,text):
    section=section_for(document,case_id);case=section.nodes[case_id]
    if case.kind!='case' or case.fields.get('default'):raise ProjectError('默认分支没有 case 值。')
    parsed=parse_simplex('var __switch_case = '+text)
    if not parsed.program or parsed.diagnostics:raise ProjectError('case 值表达式无效。')
    syntax=parsed.program.statements[0].children[0]
    if not _replace_expression(section,case_id,'value',0,syntax):raise ProjectError('case 节点缺少值输入。')


def set_array_values(document,node_id,values):
    section=section_for(document,node_id);node=section.nodes[node_id]
    if node.kind!='array':raise ProjectError('请选择一个数组节点。')
    items=[]
    for index,text in enumerate(values,1):
        parsed=parse_simplex('var __array_item = '+text)
        if not parsed.program or parsed.diagnostics:raise ProjectError(f'数组第 {index} 项表达式无效。')
        items.append(_syntax_data(parsed.program.statements[0].children[0]))
    node.fields['items']=items


def _typed_struct_field_value(type_name,value):
    type_name=type_name.strip();value=value.strip()
    if not value:
        if type_name=='Bool':return 'false'
        if type_name=='Str':return '""'
        if type_name.startswith('Arr[') and type_name.endswith(']'):return f'array(<{type_name[4:-1]}>, 0)'
        return f'{type_name} 0'
    if _is_numeric_type(type_name):
        if value==type_name or value.startswith(type_name+' ') or value.startswith(type_name+'('):return value
        return f'{type_name} {value}' if re.fullmatch(r'[+-]?(?:\d[\d_]*|0x[0-9a-fA-F_]+|0b[01_]+)',value) else f'{type_name} ({value})'
    if type_name=='Str':
        return value if value.startswith(('"',"'",'`')) else json.dumps(value,ensure_ascii=False)
    if type_name=='Bool':return value
    if type_name.startswith('Arr['):return value if value.startswith(('[','array(')) else _typed_struct_field_value(type_name,'')
    return value if value.startswith(type_name) else value


def set_struct_fields(document,node_id,type_name,fields):
    section=section_for(document,node_id);node=section.nodes[node_id]
    if node.kind!='struct_literal':raise ProjectError('请选择一个结构构造节点。')
    type_name=type_name.strip()
    if not type_name:raise ProjectError('结构类型不能为空。')
    if type_name in SIMPLEX_KEYWORDS:raise ProjectError('结构类型不能使用关键字：'+type_name)
    known_kind=declared_types(document).get(type_name)
    if type_name in BUILTIN_TYPES or type_name.startswith('Arr[') or known_kind in {'enum','alias'}:
        raise ProjectError('构造结构体类型必须是 Input、Output 或已声明的 Struct 类型。')
    names=[];body=[]
    for field_type,field_name,value in fields:
        field_type=field_type.strip()
        field_name=field_name.strip()
        if not field_type:raise ProjectError('结构字段类型不能为空。')
        if not field_name:raise ProjectError('结构字段名不能为空。')
        if field_name in names:raise ProjectError('结构字段名重复：'+field_name)
        names.append(field_name);body.append(f'{field_name}: {_typed_struct_field_value(field_type,value)}')
    parsed=parse_simplex(f'var __struct = {type_name} {{'+', '.join(body)+'}')
    if not parsed.program or parsed.diagnostics:raise ProjectError('结构类型或字段值表达式无效。')
    syntax=parsed.program.statements[0].children[0]
    if syntax.kind!='struct_literal':raise ProjectError('结构类型或字段值表达式无效。')
    from .logic_graph import _syntax_from_graph
    from .simplex_printer import _expression
    previous={section.nodes[e.target].fields.get('name'):section.nodes[e.target] for e in children(section,node.id) if e.role=='field'}
    # Keep unchanged field inputs, including their original wire and saved default.
    # Replaced values remain available as drafts or producers for other consumers.
    section.edges[:]=[e for e in section.edges if not (e.source==node.id and e.role=='field')]
    node.fields['type']=type_name;node.fields.pop('items',None)
    for ordinal,field in enumerate(syntax.children):
        old=previous.pop(field.fields.get('name'),None)
        value=child(section,old.id,'value') if old else None
        replacement=next((c for c,r in zip(field.children,field.roles) if r=='value'),None)
        original_text=str(fields[ordinal][2]).strip()
        if value and replacement and _expression(_syntax_from_graph(document,section,value.id)) in {_expression(replacement),original_text}:child_id=old.id
        else:
            if old:previous[old.id]=old
            child_id=_insert(section,field,node.x,node.y,True)
        section.edges.append(GraphEdge(fresh(),node.id,child_id,'field',ordinal))
    for old in previous.values():
        section.edges[:]=[e for e in section.edges if e.source!=old.id];section.nodes.pop(old.id,None)


def set_type_definition(document,node_id,name,kind,entries):
    section=section_for(document,node_id);node=section.nodes[node_id]
    if node.kind!='type_decl':raise ProjectError('请选择一个类型定义节点。')
    name=name.strip()
    if not name:raise ProjectError('类型名称不能为空。')
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name):raise ProjectError('类型名称格式无效。')
    if name in SIMPLEX_KEYWORDS:raise ProjectError('类型名称不能使用关键字：'+name)
    old_definition=parse_type_definition(node.fields.get('text',''));old_name=old_definition[1] if old_definition else None
    if name!=old_name and (name in declared_types(document) or name in BUILTIN_TYPES or name in {'Input','Output'}):
        raise ProjectError('类型名称已存在：'+name)
    if kind=='struct':
        body=[]
        for field_type,field_name in entries:
            field_type=field_type.strip();field_name=field_name.strip()
            if not field_type or not field_name:raise ProjectError('结构字段类型和名称不能为空。')
            body.append(f'    {field_name}: {field_type},')
        text=name+' Struct {\n'+'\n'.join(body)+'\n}'
    elif kind=='enum':
        members=[str(value).strip() for value in entries if str(value).strip()]
        if not members:raise ProjectError('枚举至少需要一个值。')
        text=name+' Enum['+', '.join(members)+']'
    else:raise ProjectError('不支持的类型定义。')
    parsed=parse_simplex('type '+text)
    if not parsed.program or parsed.diagnostics:raise ProjectError('类型定义无效。')
    node.fields['text']=text


def remove_switch_case(document,switch_id,case_id):
    section=section_for(document,switch_id)
    if section.nodes[switch_id].kind!='switch':raise ProjectError('请选择一个 switch 节点。')
    cases=[edge for edge in children(section,switch_id) if edge.role=='case']
    if len(cases)<=1:raise ProjectError('switch 至少需要保留一个 case。')
    if case_id not in {edge.target for edge in cases}:raise ProjectError('该 case 不属于当前 switch。')
    disconnect_connection(document,ConnectionRef('case',section.id,switch_id,case_id))


def add_elif(document,node_id):
    section=section_for(document,node_id);node=section.nodes[node_id]
    if node.kind not in {'if','elif'}:raise ProjectError('请选择运行时 if / elif 分支。')
    existing=next((e for e in children(section,node_id) if e.role=='else'),None)
    syntax=SyntaxNode('elif',children=[SyntaxNode('bool',{'value':'false'}),SyntaxNode('block')],roles=['condition','body'])
    identity=_insert(section,syntax,node.x+320,node.y+180)
    if existing:
        section.edges.append(GraphEdge(fresh(),identity,existing.target,'else',2));existing.target=identity
    else:section.edges.append(GraphEdge(fresh(),node_id,identity,'else',2))
    return identity


def set_scalar_field(document,node_id,key,text):
    section=section_for(document,node_id);node=section.nodes[node_id]
    if protected_workflow_node(section,node_id):raise ProjectError('计数循环的初始化和步进由循环属性管理。')
    if node.kind=='identifier' and key=='name' and not re.fullmatch(r'#?[A-Za-z_][A-Za-z0-9_]*',str(text)):
        raise ProjectError('此名称不会产生有效 Simplex，请输入有效标识符。')
    if node.kind=='test_result' and key=='value':
        if text not in {'pass','win','fail'}:raise ProjectError('测试结果只能是 pass、win 或 fail。')
        node.fields['value']=text;return
    if node.kind=='number' and key in {'text','value'}:
        parsed=parse_simplex('var __value = '+text)
        if not parsed.program or parsed.diagnostics:raise ProjectError('数值或表达式语法无效。')
        syntax=parsed.program.statements[0].children[0];new_id=_insert(section,syntax,node.x,node.y)
        replacement=section.nodes.pop(new_id);replacement.id=node_id;section.nodes[node_id]=replacement
        section.edges[:]=[e for e in section.edges if e.source!=node_id]
        for edge in section.edges:
            if edge.source==new_id:edge.source=node_id
    elif node.kind=='string' and key in {'text','value'}:node.fields['value']=text
    else:node.fields[key]=text
