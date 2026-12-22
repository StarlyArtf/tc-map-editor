"""Generic syntax-tree graph used by both text and visual logic editors."""
from dataclasses import asdict,dataclass,field
import copy
import json
import uuid

from .simplex_syntax import SourceSpan,SyntaxNode,SyntaxProgram


FORMAT_VERSION=2
PARSER_VERSION=5


@dataclass
class GraphNode:
    id:str
    kind:str
    fields:dict=field(default_factory=dict)
    x:float=0
    y:float=0


@dataclass
class GraphEdge:
    id:str
    source:str
    target:str
    role:str
    ordinal:int


@dataclass
class RootLink:
    target:str
    role:str
    ordinal:int
    top_index:int


@dataclass
class GraphSection:
    id:str
    title:str
    function:str|None
    fields:dict=field(default_factory=dict)
    root_links:list=field(default_factory=list)
    nodes:dict=field(default_factory=dict)
    edges:list=field(default_factory=list)
    top_index:int=0


@dataclass
class VariableSymbol:
    id:str
    name:str
    type:str
    storage:str
    scope:str
    owner_function_id:str|None
    declaration_node_id:str


@dataclass
class LogicGraphDocument:
    sections:list=field(default_factory=list)
    source_digest:str=''
    format_version:int=FORMAT_VERSION
    parser_version:int=PARSER_VERSION
    trailing_comments:list=field(default_factory=list)
    variables:dict=field(default_factory=dict)

    def all_nodes(self):
        return {node.id:node for section in self.sections for node in section.nodes.values()}

    def node_ids(self):
        return self.all_nodes().keys()

    def section_for_node(self,node_id):
        for section in self.sections:
            if node_id in section.nodes:return section
        return None

    def dump_bytes(self):
        value=asdict(self)
        return json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False).encode('utf-8')


def _span_dict(span):
    return asdict(span) if span else None


def _span(value):
    return SourceSpan(**value) if value else None


def _stable_id(kind,path):
    return uuid.uuid5(uuid.NAMESPACE_URL,'tclevel/logic/'+kind+'/'+path).hex


def _string_content(text):
    if len(text)>=2 and text[0]=='"':
        try:return json.loads(text)
        except ValueError:return text[1:-1]
    if len(text)>=2 and text[0]=="'":
        return text[1:-1].replace("\\'","'").replace('\\\\','\\')
    return text


def normalize_syntax_fields(syntax):
    fields={key:value for key,value in syntax.fields.items()}
    if syntax.kind=='number':fields={'value':fields.get('text','0')}
    elif syntax.kind=='string':fields={'value':_string_content(fields.get('text',''))}
    return fields


def _syntax_data(node):
    return {
        'kind':node.kind,'fields':node.fields,
        'children':[_syntax_data(child) for child in node.children],
        'roles':list(node.roles),'span':_span_dict(node.span),
        'leading_comments':list(node.leading_comments),
        'trailing_comments':list(node.trailing_comments),
    }


def _syntax_data_node(value):
    return SyntaxNode(
        value['kind'],value.get('fields',{}),
        [_syntax_data_node(child) for child in value.get('children',[])],
        value.get('roles',[]),_span(value.get('span')),
        tuple(value.get('leading_comments',())),tuple(value.get('trailing_comments',())),
    )


class _Projector:
    def __init__(self,previous=None):
        self.previous=previous.all_nodes() if previous else {}
        self.previous_parser=previous.parser_version if previous else PARSER_VERSION
        self.y_counter={}

    def node(self,syntax,section,path,depth=0,ordinal=0):
        stable=_stable_id(syntax.kind,section.id+'/'+path)
        if syntax.kind=='binary' and syntax.fields.get('op')=='+' and len(syntax.children)==2 and all(child.kind in {'string','template'} for child in syntax.children):node_kind='concat'
        elif syntax.kind=='member':node_kind=_member_read_kind(section,syntax)
        elif syntax.kind=='identifier':node_kind=_identifier_read_kind(section,syntax)
        elif syntax.kind=='call':node_kind=_call_read_kind(syntax)
        else:node_kind=syntax.kind
        fields=normalize_syntax_fields(syntax)
        fields['leading_comments']=list(syntax.leading_comments)
        fields['trailing_comments']=list(syntax.trailing_comments)
        fields['span']=_span_dict(syntax.span)
        if syntax.kind=='array':fields['items']=[_syntax_data(child) for child in syntax.children]
        old=self.previous.get(stable)
        literal_key='value' if syntax.kind=='string' else 'text'
        if old and old.fields.get('ui_binding_unresolved') and old.fields.get(literal_key)==fields.get(literal_key):fields['ui_binding_unresolved']=True
        # Reparsed source owns expression semantics. A graph-selected type is
        # already emitted as a cast; retaining it here would undo source edits
        # that intentionally remove the cast or change this expression.
        if old:
            x,y=old.x,old.y
        else:
            x=float(depth*300);y=float(self.y_counter.get(depth,0)*150);self.y_counter[depth]=self.y_counter.get(depth,0)+1
        item=GraphNode(stable,node_kind,fields,x,y);section.nodes[stable]=item
        children=[] if syntax.kind=='array' else list(zip(syntax.children,syntax.roles))
        for index,(child,role) in enumerate(children):
            child_item=self.node(child,section,path+f'/{index}:{role}',depth+1,index)
            section.edges.append(GraphEdge(
                _stable_id('edge',section.id+'/'+path+f'/{index}'),
                stable,child_item.id,role,index,
            ))
        return item


def _rename_shape(node,self_name,root=False):
    if node.kind=='group':return _rename_shape(node.children[0],self_name)
    fields=dict(node.fields)
    if root:fields.pop('name',None)
    elif node.kind=='identifier' and fields.get('name')==self_name:fields['name']='$self'
    return (node.kind,json.dumps(fields,sort_keys=True,ensure_ascii=False),tuple(node.roles),tuple(_rename_shape(c,self_name) for c in node.children))


def _renamed_functions(program,previous):
    if previous is None:return {}
    old_sections=sorted([s for s in previous.sections if s.function],key=lambda s:s.top_index)
    new_functions=[n for n in program.statements if n.kind=='function']
    old_keys={(s.function,s.fields.get('keyword') or 'def') for s in old_sections}
    new_keys={(n.fields['name'],n.fields.get('keyword','def')) for n in new_functions}
    try:old_functions=[n for n in graph_to_program(previous).statements if n.kind=='function']
    except (ValueError,KeyError,RecursionError):return {}
    old=[(s,n) for s,n in zip(old_sections,old_functions) if (s.function,s.fields.get('keyword') or 'def') not in new_keys]
    new=[n for n in new_functions if (n.fields['name'],n.fields.get('keyword','def')) not in old_keys]
    matches={}
    for node in new:
        shape=_rename_shape(node,node.fields['name'],True)
        candidates=[(s,n) for s,n in old if _rename_shape(n,s.function,True)==shape]
        if len(candidates)==1:matches[id(node)]=candidates[0]
    # Identical empty bodies can be ambiguous; never guess between multiple renames.
    return {key:pair for key,pair in matches.items() if sum(other[0].id==pair[0].id for other in matches.values())==1}


def _outgoing(section,node_id,role=None):
    edges=[edge for edge in section.edges if edge.source==node_id and (role is None or edge.role==role)]
    return sorted(edges,key=lambda edge:edge.ordinal)


def _member_read_kind(section,syntax):
    if syntax.kind!='member' or not syntax.children:return 'member'
    base=syntax.children[0]
    if base.kind!='identifier':return 'member'
    name=base.fields.get('name','')
    parameter_type=None
    for link in section.root_links:
        if link.role!='param' or link.target not in section.nodes:continue
        parameter=section.nodes[link.target]
        if parameter.fields.get('name')==name:
            parameter_type=parameter.fields.get('type');break
    if name=='input' and parameter_type=='Input':return 'input_read'
    if name=='output' and parameter_type=='Output':
        if syntax.fields.get('name','').endswith('_is_z'):return 'output_is_z'
        return 'output_read'
    return 'member'


def _identifier_read_kind(section,syntax):
    name=syntax.fields.get('name','')
    if name!='cycle':return 'identifier'
    for link in section.root_links:
        if link.role!='param' or link.target not in section.nodes:continue
        parameter=section.nodes[link.target]
        if parameter.fields.get('name')=='cycle' and parameter.fields.get('type')=='Int':return 'cycle'
    return 'identifier'


def _call_read_kind(syntax):
    callee=next((child for child,role in zip(syntax.children,syntax.roles) if role=='callee'),None)
    arguments=[child for child,role in zip(syntax.children,syntax.roles) if role in {'argument','arg'}]
    return 'to_text' if callee and callee.kind=='identifier' and callee.fields.get('name')=='str' and len(arguments)==1 else 'call'


def _parameter_type(section,name):
    for link in section.root_links:
        if link.role!='param' or link.target not in section.nodes:continue
        parameter=section.nodes[link.target]
        if parameter.fields.get('name')==name:return parameter.fields.get('type')
    return None


def _function_return_type(document,name):
    return next((section.fields.get('return_type') for section in document.sections if section.function==name),None)


def _struct_field_type(document,type_name,field_name):
    for section in document.sections:
        for node in section.nodes.values():
            if node.kind!='type_decl':continue
            text=str(node.fields.get('text','')).strip()
            prefix=type_name+' Struct {'
            if not text.startswith(prefix) or not text.endswith('}'):continue
            body=text[len(prefix):-1]
            for entry in body.split(','):
                if ':' not in entry:continue
                name,field_type=entry.split(':',1)
                if name.strip()==field_name:return field_type.strip()
    return None


def _infer_graph_type(document,section,node_id,symbols,seen=None):
    seen=set() if seen is None else set(seen)
    if node_id in seen:return 'Int'
    seen.add(node_id)
    node=section.nodes.get(node_id)
    if not node:return 'Int'
    if node.kind in {'cast','type_construct'}:return node.fields.get('type') or 'Int'
    if node.kind=='bool':return 'Bool'
    if node.kind=='test_result':return 'TestResult'
    if node.kind in {'string','template','concat','to_text'}:return 'Str'
    if node.kind in {'number','cycle'}:return 'Int'
    if node.kind=='output_is_z':return 'Bool'
    if node.kind=='struct_literal':return node.fields.get('type') or 'Int'
    if node.kind=='field':
        value_edge=next((edge for edge in _outgoing(section,node_id) if edge.role=='value'),None)
        return _infer_graph_type(document,section,value_edge.target,symbols,seen) if value_edge else 'Int'
    if node.kind=='array':
        item_type='Int'
        items=node.fields.get('items') or []
        if items:
            first=items[0]
            if first.get('kind') in {'cast','type_construct'}:item_type=first.get('fields',{}).get('type','Int')
            elif first.get('kind')=='bool':item_type='Bool'
            elif first.get('kind') in {'string','template'}:item_type='Str'
        return f'Arr[{item_type}]'
    if node.kind in {'global_var_read','local_var_read'}:
        symbol=symbols.get(node.fields.get('variable_id'))
        return symbol.type if symbol else 'Int'
    if node.kind=='identifier':
        variable_id=node.fields.get('variable_id')
        if variable_id in symbols:return symbols[variable_id].type
        name=node.fields.get('name','')
        parameter_type=_parameter_type(section,name)
        if parameter_type:return parameter_type
        for symbol in symbols.values():
            if symbol.name==name and (symbol.scope=='global' or symbol.owner_function_id==section.id):return symbol.type
        return 'Int'
    edges=_outgoing(section,node_id)
    if node.kind=='member':
        base_type=_infer_graph_type(document,section,edges[0].target,symbols,seen) if edges else None
        return _struct_field_type(document,base_type,node.fields.get('name','')) or ('Bool' if str(node.fields.get('name','')).endswith('_is_z') else 'Int')
    if node.kind in {'input_read','output_read'}:
        return 'Int'
    if node.kind=='binary':
        op=str(node.fields.get('op',''))
        left=_infer_graph_type(document,section,next((edge.target for edge in edges if edge.role=='left'),''),symbols,seen) if edges else 'Int'
        right=_infer_graph_type(document,section,next((edge.target for edge in edges if edge.role=='right'),''),symbols,seen) if edges else 'Int'
        override=node.fields.get('type')
        if override:return override
        if op in {'==','!=','<','<=','>','>=','&&','||'}:return 'Bool'
        if op=='+' and 'Str' in {left,right}:return 'Str'
        return left if left==right else 'Int'
    if node.kind in {'compare','boolean'}:return 'Bool'
    if node.kind=='unary':
        if node.fields.get('op')=='!':return 'Bool'
        return _infer_graph_type(document,section,edges[0].target,symbols,seen) if edges else 'Int'
    if node.kind=='ternary':
        true_edge=next((edge for edge in edges if edge.role=='true'),None)
        false_edge=next((edge for edge in edges if edge.role=='false'),None)
        return _infer_graph_type(document,section,true_edge.target,symbols,seen) if true_edge else _infer_graph_type(document,section,false_edge.target,symbols,seen) if false_edge else 'Int'
    if node.kind=='index' and edges:
        base_type=_infer_graph_type(document,section,edges[0].target,symbols,seen)
        if base_type.startswith('Arr[') and base_type.endswith(']'):return base_type[4:-1]
        return 'Int'
    if node.kind=='call':
        callee=next((edge for edge in edges if edge.role=='callee'),None)
        name=section.nodes[callee.target].fields.get('name','') if callee else ''
        if name=='str':return 'Str'
        from .host_api import HOST_FUNCTIONS
        if name in HOST_FUNCTIONS:
            result=HOST_FUNCTIONS[name].result
            if result=='@Size':
                arguments=sorted((edge for edge in edges if edge.role=='argument'),key=lambda e:e.ordinal)
                if len(arguments)>2:return section.nodes[arguments[2].target].fields.get('type') or 'Int'
                return 'Int'
            return result
        return _function_return_type(document,name) or 'Int'
    if node.kind in {'group','reroute'} and edges:
        return _infer_graph_type(document,section,edges[0].target,symbols,seen)
    return node.fields.get('type') or 'Int'


def _register_variables(document,previous=None):
    symbols={}
    old_nodes=previous.all_nodes() if previous else {}
    old_symbols=previous.variables if previous and getattr(previous,'variables',None) else {}
    for section in document.sections:
        scope='global' if section.function is None else 'local'
        for node in section.nodes.values():
            if node.kind not in {'global_var','var','let','const_decl'}:continue
            old_node=old_nodes.get(node.id)
            variable_id=old_node.fields.get('variable_id') if old_node else None
            if variable_id not in old_symbols:variable_id=None
            if variable_id is None:
                variable_id=uuid.uuid5(uuid.NAMESPACE_URL,'tclevel/variable/'+node.id).hex
            value_edges=_outgoing(section,node.id,'value')
            variable_type=_infer_graph_type(document,section,value_edges[0].target,symbols) if value_edges else 'Int'
            storage={'global_var':'var','const_decl':'const'}.get(node.kind,node.kind)
            symbol=VariableSymbol(variable_id,node.fields.get('name',''),variable_type,storage,scope,section.id if scope=='local' else None,node.id)
            symbols[variable_id]=symbol
            node.fields['variable_id']=variable_id
            node.fields['variable_scope']=scope
            if old_node and old_node.fields.get('declared_type'):node.fields['declared_type']=old_node.fields['declared_type']
    document.variables=symbols
    globals_by_name={symbol.name:symbol for symbol in symbols.values() if symbol.scope=='global'}
    for section in document.sections:
        params={section.nodes[link.target].fields.get('name') for link in section.root_links if link.role=='param' and link.target in section.nodes}
        parameter_ids={section.nodes[r.target].fields.get('name'):r.target for r in section.root_links if r.role=='param'}
        environment=dict(globals_by_name);environment.update({name:None for name in params})
        def bind(nid,visible,role='',parameters=None):
            parameters=parameter_ids if parameters is None else parameters
            node=section.nodes[nid]
            if node.kind in {'identifier','cycle','local_var_read','global_var_read','test_result'} and role!='callee':
                name=node.fields.get('name',node.fields.get('value','cycle' if node.kind=='cycle' else ''))
                symbol=visible.get(name)
                if symbol:
                    node.fields.update(variable_id=symbol.id,variable_scope=symbol.scope,name=symbol.name)
                    node.kind='local_var_read' if symbol.scope=='local' else 'global_var_read'
                    node.fields.pop('parameter_id',None)
                elif name in parameters:
                    node.fields['parameter_id']=parameters[name]
                    if node.kind in {'local_var_read','global_var_read'}:node.kind='identifier';node.fields.pop('variable_id',None);node.fields.pop('variable_scope',None)
                    if node.kind=='cycle' and section.nodes[parameters[name]].fields.get('type')!='Int':node.kind='identifier'
                elif name in {'pass','win','fail'} and name not in visible:
                    node.kind='test_result';node.fields={'value':name,**{k:v for k,v in node.fields.items() if k in {'span','leading_comments','trailing_comments'}}}
                elif node.kind in {'global_var_read','local_var_read'}:
                    node.kind='identifier';node.fields.pop('variable_id',None);node.fields.pop('variable_scope',None)
            edges=_outgoing(section,nid)
            if node.kind=='function':
                nested=dict(visible);nested_parameters=dict(parameters)
                for edge in edges:
                    if edge.role=='param':
                        param=section.nodes[edge.target];nested[param.fields['name']]=None;nested_parameters[param.fields['name']]=param.id
                for edge in edges:
                    if edge.role!='param':bind(edge.target,nested,edge.role,nested_parameters)
                return
            if node.kind=='block':
                local=dict(visible)
                for edge in edges:bind(edge.target,local,edge.role,parameters)
                return
            for edge in edges:bind(edge.target,visible,edge.role,parameters)
            if node.kind in {'var','let','global_var','const_decl'}:
                symbol=symbols.get(node.fields.get('variable_id'))
                if symbol:visible[symbol.name]=symbol
            if node.kind in {'input_read','output_read','output_is_z'}:
                base=next((section.nodes[e.target] for e in edges if e.role=='target'),None)
                if base and base.kind in {'local_var_read','global_var_read'}:node.kind='member'
                if base and base.fields.get('parameter_id') in section.nodes:
                    expected='Input' if node.kind=='input_read' else 'Output'
                    if section.nodes[base.fields['parameter_id']].fields.get('type')!=expected:node.kind='member'
        for link in sorted(section.root_links,key=lambda item:item.ordinal):
            if link.role!='param':bind(link.target,environment,link.role)
        for node in list(section.nodes.values()):
            if node.kind!='assign':continue
            targets=_outgoing(section,node.id,'target')
            if not targets:continue
            target=section.nodes.get(targets[0].target)
            if not target or target.kind not in {'global_var_read','local_var_read'}:continue
            symbol=symbols.get(target.fields.get('variable_id'))
            if not symbol:continue
            node.kind='local_var_set' if symbol.scope=='local' else 'global_var_set'
            node.fields['variable_id']=symbol.id
            node.fields['variable_scope']=symbol.scope


def program_to_graph(program,previous=None):
    document=LogicGraphDocument(trailing_comments=list(program.trailing_comments))
    projector=_Projector(previous)
    globals_section=None;occurrences={};renamed=_renamed_functions(program,previous)
    for top_index,statement in enumerate(program.statements):
        if statement.kind=='function':
            name=statement.fields['name'];occurrence=occurrences.get(name,0);occurrences[name]=occurrence+1
            pair=renamed.get(id(statement));old=pair[0] if pair else None
            def comments(n):return tuple(n.leading_comments)+tuple(c for child in n.children for c in comments(child))+tuple(n.trailing_comments)
            if old is not None and comments(pair[1])==comments(statement):
                section=copy.deepcopy(old);section.function=name;section.title=name;section.top_index=top_index
                section.fields['span']=_span_dict(statement.span)
                reachable=set()
                def visit(nid):
                    if nid in reachable:return
                    reachable.add(nid)
                    for edge in old.edges:
                        if edge.source==nid:visit(edge.target)
                for link in old.root_links:visit(link.target)
                section.nodes={nid:n for nid,n in section.nodes.items() if nid in reachable}
                section.edges=[e for e in section.edges if e.source in reachable and e.target in reachable]
                for link in section.root_links:link.top_index=top_index
                for node in section.nodes.values():
                    if node.kind=='identifier' and node.fields.get('name')==old.function:node.fields['name']=name
                    node.fields['span']=None
                document.sections.append(section);continue
            section_id=old.id if old is not None else _stable_id('section','function/'+name+('/'+str(occurrence) if occurrence else ''))
            section=GraphSection(
                section_id,statement.fields['name'],statement.fields['name'],
                {
                    'return_type':statement.fields.get('return_type'),
                    'keyword':statement.fields.get('keyword'),
                    'leading_comments':list(statement.leading_comments),
                    'trailing_comments':list(statement.trailing_comments),
                    'span':_span_dict(statement.span),
                },
                top_index=top_index,
            )
            for index,(child,role) in enumerate(zip(statement.children,statement.roles)):
                item=projector.node(child,section,f'{index}:{role}',1,index)
                section.root_links.append(RootLink(item.id,role,index,top_index))
            document.sections.append(section)
        else:
            if globals_section is None:
                globals_section=GraphSection(
                    _stable_id('section','globals'),'全局逻辑',None,{},top_index=top_index
                )
                document.sections.append(globals_section)
            item=projector.node(statement,globals_section,f'{top_index}:global',0,top_index)
            globals_section.root_links.append(RootLink(item.id,'statement',len(globals_section.root_links),top_index))
    if previous:
        for section in document.sections:
            old=next((s for s in previous.sections if s.id==section.id),None)
            if old is None:
                candidates=[s for s in previous.sections if s.function==section.function and s.fields.get('keyword')==section.fields.get('keyword')]
                if len(candidates)==1:old=candidates[0]
            if old and 'layout' in old.fields:section.fields['layout']=copy.deepcopy(old.fields['layout'])
    document.sections.sort(key=lambda section:section.top_index)
    if previous:
        from .logic_references import ui_arguments
        unresolved={address for n,address in ui_arguments(previous) if n.fields.get('ui_binding_unresolved')}
        for node,address in ui_arguments(document):
            if address in unresolved:node.fields['ui_binding_unresolved']=True
    _register_variables(document,previous)
    return document


def _syntax_from_graph(document,section,node_id,edge_index=None,memo=None):
    if memo is None:memo={}
    if node_id in memo:return memo[node_id]
    if edge_index is None:
        edge_index={}
        for edge in section.edges:edge_index.setdefault(edge.source,[]).append(edge)
        for edges in edge_index.values():edges.sort(key=lambda edge:edge.ordinal)
    node=section.nodes[node_id]
    graph_only={'leading_comments','trailing_comments','span','items','implicit_default','ui_binding_unresolved','variable_id','variable_scope','declared_type','input_defaults','call_result','result_of','parameter_id','workflow_key','count_loop','workflow_owner','workflow_role'}
    fields={key:value for key,value in node.fields.items() if key not in graph_only}
    if node.kind=='number':fields={'text':str(fields.get('value','0'))}
    elif node.kind=='string':fields={'text':json.dumps(fields.get('value',''),ensure_ascii=False)}
    elif node.kind=='test_result':fields={'name':node.fields.get('value','pass')}
    elif node.kind=='param':fields={'name':node.fields.get('name','')}
    if node.kind=='array':
        children=[_syntax_data_node(value) for value in node.fields.get('items',[])];roles=['item']*len(children)
    else:
        edges=edge_index.get(node_id,[])
        children=[]
        for edge in edges:
            if node.kind=='function' and edge.role=='param':
                param=section.nodes[edge.target];children.append(SyntaxNode('param',{k:v for k,v in param.fields.items() if k in {'name','type','reference'}},span=_span(param.fields.get('span'))))
            else:children.append(_syntax_from_graph(document,section,edge.target,edge_index,memo))
        roles=[edge.role for edge in edges]
    if node.kind=='concat':
        fields={'op':'+'};kind='binary'
    elif node.kind=='binary':
        fields={'op':node.fields.get('op','+')};kind='binary'
    elif node.kind in {'input_read','output_read','output_is_z'}:
        kind='member'
    elif node.kind=='cycle':
        fields={'name':'cycle'};kind='identifier'
    elif node.kind=='to_text':
        kind='call'
    elif node.kind=='test_result':kind='identifier'
    elif node.kind=='param':kind='identifier'
    elif node.kind in {'global_var_read','local_var_read'}:
        symbol=document.variables.get(node.fields.get('variable_id'))
        fields={'name':symbol.name if symbol else node.fields.get('name','')}
        kind='identifier'
    elif node.kind in {'global_var_set','local_var_set'}:
        fields={'op':node.fields.get('op','=')}
        kind='assign'
    else:kind=node.kind
    result=SyntaxNode(
        kind,fields,children,roles,_span(node.fields.get('span')),
        tuple(node.fields.get('leading_comments',())),tuple(node.fields.get('trailing_comments',())),
    )
    if node.kind=='binary' and node.fields.get('type'):
        result=SyntaxNode('cast',{'type':node.fields['type']},[result],['value'])
    memo[node_id]=result;return result


def graph_to_program(document):
    top=[]
    for section in sorted(document.sections,key=lambda value:value.top_index):
        if section.function:
            children=[];roles=[]
            for link in sorted(section.root_links,key=lambda value:value.ordinal):
                if link.role=='param':
                    param=section.nodes[link.target]
                    children.append(SyntaxNode('param',{k:v for k,v in param.fields.items() if k in {'name','type','reference'}},span=_span(param.fields.get('span'))))
                else:children.append(_syntax_from_graph(document,section,link.target))
                roles.append(link.role)
            fields={'name':section.function,'return_type':section.fields.get('return_type')}
            if section.fields.get('keyword'):fields['keyword']=section.fields['keyword']
            top.append((section.top_index,SyntaxNode(
                'function',fields,children,roles,_span(section.fields.get('span')),
                tuple(section.fields.get('leading_comments',())),tuple(section.fields.get('trailing_comments',())),
            )))
        else:
            for link in sorted(section.root_links,key=lambda value:value.top_index):
                top.append((link.top_index,_syntax_from_graph(document,section,link.target)))
    statements=[node for _,node in sorted(top,key=lambda item:item[0])]
    return SyntaxProgram(statements,trailing_comments=tuple(document.trailing_comments))


def _migrate_v1_document(document):
    for section in document.sections:
        for node in section.nodes.values():
            if node.kind=='number' and 'text' in node.fields:
                node.fields['value']=node.fields.pop('text')
            elif node.kind=='string' and 'text' in node.fields:
                node.fields['value']=_string_content(node.fields.pop('text'))
    document.format_version=FORMAT_VERSION;document.parser_version=PARSER_VERSION
    _register_variables(document)
    return document


def load_graph_document(data):
    value=json.loads(data.decode('utf-8-sig'))
    version=value.get('format_version',1)
    if version not in {1,FORMAT_VERSION}:raise ValueError('不支持此逻辑图版本。')
    sections=[]
    for raw in value.get('sections',[]):
        nodes={key:GraphNode(**node) for key,node in raw.get('nodes',{}).items()}
        edges=[GraphEdge(**edge) for edge in raw.get('edges',[])]
        roots=[RootLink(**link) for link in raw.get('root_links',[])]
        sections.append(GraphSection(raw['id'],raw['title'],raw.get('function'),raw.get('fields',{}),roots,nodes,edges,raw.get('top_index',0)))
    variables={key:VariableSymbol(**symbol) for key,symbol in value.get('variables',{}).items()}
    document=LogicGraphDocument(sections,value.get('source_digest',''),FORMAT_VERSION,value.get('parser_version',PARSER_VERSION),value.get('trailing_comments',[]),variables)
    if version==1:
        _migrate_v1_document(document)
    return document
