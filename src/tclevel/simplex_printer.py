"""Canonical Simplex printer for the generic syntax tree."""
from .simplex_syntax import SyntaxNode


from .simplex_syntax import _BINARY_PRECEDENCE as _PRECEDENCE


def _indent(text,depth):
    prefix='    '*depth
    return '\n'.join(prefix+line if line else line for line in text.splitlines())


def _node(node,role=None,index=0):
    if node is None:return None
    if role is None:return node
    current=0
    for child,child_role in zip(node.children,node.roles):
        if child_role==role:
            if current==index:return child
            current+=1
    return None


def _comment_lines(node):
    return [*node.leading_comments,*node.trailing_comments]


def _expression(node,parent_precedence=0):
    value=_expression_core(node,parent_precedence)
    before=''.join(comment+('\n' if comment.startswith('//') else ' ') for comment in node.leading_comments)
    after=''.join(' '+comment+('\n' if comment.startswith('//') else '') for comment in node.trailing_comments)
    return before+value+after


def _expression_core(node,parent_precedence=0):
    kind=node.kind
    if kind in {'number','string','template','enum_value','identifier','bool','param'}:
        return node.fields.get('text',node.fields.get('name',node.fields.get('value','')))
    if kind=='raw_expression':return node.fields.get('text','')
    if kind=='group':return '('+_expression(node.children[0])+')'
    if kind=='tuple':return '('+', '.join(_expression(child) for child in node.children)+')'
    if kind=='array':return '['+', '.join(_expression(child) for child in node.children)+(',' if node.children else '')+']'
    if kind=='struct_literal':
        fields=', '.join(_expression(child) for child in node.children)
        return f"{node.fields['type']} {{"+fields+'}'
    if kind=='type_construct':return f"{node.fields['type']} "+_expression(node.children[0],12)
    if kind=='cast':return f"{node.fields['type']} "+_expression(node.children[0],12)
    if kind=='unary':
        value='('+_expression(node.children[0])+')' if node.children[0].kind in {'binary','ternary'} else _expression(node.children[0],12)
        return node.fields['op']+(' ' if node.fields['op'] in {'-','+'} else '')+value
    if kind=='binary':
        precedence=_PRECEDENCE[node.fields['op']]
        left=_expression(node.children[0],precedence)
        right=_expression(node.children[1],precedence+1)
        text=f'{left} {node.fields["op"]} {right}'
        return f'({text})' if precedence<parent_precedence else text
    if kind=='ternary':
        text=f'{_expression(node.children[0],1)} ? {_expression(node.children[1],1)} : {_expression(node.children[2],1)}'
        return f'({text})' if parent_precedence else text
    if kind=='call':
        return _expression(node.children[0],13)+'('+', '.join(_expression(child) for child in node.children[1:])+')'
    if kind=='member':return _expression(node.children[0],13)+'.'+node.fields['name']
    if kind=='index':return _expression(node.children[0],13)+'['+_expression(node.children[1])+']'
    if kind=='generic':return _expression(node.children[0],13)+'<'+node.fields['type']+'>'
    if kind=='type_argument':return '<'+node.fields['type']+'>'
    if kind=='field':return node.fields['name']+': '+_expression(node.children[0])
    raise ValueError(f'不能打印表达式节点：{kind}')


def _statements(nodes,depth):
    lines=[]
    for node in nodes:lines.extend(_statement(node,depth))
    return lines


def _block(node,depth):
    return ['    '*depth+'{']+_statements(node.children,depth+1)+['    '*depth+'}']


def _with_comments(lines,node,depth):
    prefix='    '*depth
    return [prefix+comment for comment in node.leading_comments]+lines+[prefix+comment for comment in node.trailing_comments]


def _statement(node,depth):
    prefix='    '*depth;kind=node.kind;lines=[]
    if kind=='comment':lines=[prefix+node.fields['text']]
    elif kind=='function':
        params=[]
        body=None
        for child,role in zip(node.children,node.roles):
            if role=='param':params.append(('$' if child.fields.get('reference') else '')+child.fields['name']+': '+child.fields['type'])
            elif role=='body':body=child
        keyword=node.fields.get('keyword','def');name='' if keyword in {'index_read','index_write'} else node.fields['name']
        lines=[prefix+f"{keyword} {name}("+', '.join(params)+f") {node.fields['return_type']} {{"]
        lines.extend(_statements(body.children,depth+1));lines.append(prefix+'}')
    elif kind in {'global_var','const_decl','let','var'}:
        keyword={'global_var':'var','const_decl':'const'}.get(kind,kind)
        text=f"{keyword} {node.fields['name']}"
        if node.fields.get('type'):text+=': '+node.fields['type']
        if node.children:text+=' = '+_expression(node.children[0])
        lines=[prefix+text]
    elif kind=='assign':
        lines=[prefix+_expression(node.children[0])+' '+node.fields['op']+' '+_expression(node.children[1])]
    elif kind=='expression_statement':lines=[prefix+_expression(node.children[0])]
    elif kind=='return':lines=[prefix+'return'+((' '+_expression(node.children[0])) if node.children else '')]
    elif kind in {'break','continue'}:lines=[prefix+kind]
    elif kind=='block':lines=_block(node,depth)
    elif kind=='while':
        lines=[prefix+'while '+_expression(node.children[0])+' {']
        lines.extend(_statements(node.children[1].children,depth+1));lines.append(prefix+'}')
    elif kind=='for':
        header=_expression(node.children[0]);lines=[prefix+'for '+header+' {']
        if len(node.children)>1:lines.extend(_statements(node.children[1].children,depth+1))
        lines.append(prefix+'}')
    elif kind in {'if','static_if'}:lines=_print_if(node,depth)
    elif kind=='elif':
        lines=[prefix+'elif '+_expression(node.children[0])+' {']
        lines.extend(_statements(node.children[1].children,depth+1));lines.append(prefix+'}')
        tail=_node(node,'else')
        if tail:
            if tail.kind=='if':
                nested=_print_if(tail,depth)
                nested[0]=prefix+'else '+nested[0].lstrip()
                lines.extend(nested)
            else:
                lines[-1]=lines[-1]+' else {'
                lines.extend(_statements(tail.children,depth+1));lines.append(prefix+'}')
    elif kind=='switch':
        lines=[prefix+'switch '+_expression(node.children[0])]
        for case in node.children[1:]:
            case_prefix='    '*(depth+1)
            if case.fields.get('default'):
                lines.append(case_prefix+'default {')
                body=_node(case,'body')
            else:
                lines.append(case_prefix+'case '+_expression(_node(case,'value'))+' {')
                body=_node(case,'body')
            lines.extend(_statements(body.children,depth+2));lines.append(case_prefix+'}')
    elif kind.endswith('_decl') and kind not in {'global_var','const_decl'}:
        lines=[prefix+kind[:-5]+' '+node.fields.get('text','')]
    else:raise ValueError(f'不能打印语句节点：{kind}')
    return _with_comments(lines,node,depth)


def _print_if(node,depth):
    prefix='    '*depth;lines=[prefix+('#if ' if node.kind=='static_if' else 'if ')+_expression(node.children[0])+' {']
    lines.extend(_statements(node.children[1].children,depth+1));lines.append(prefix+'}')
    tail=_node(node,'else')
    while tail:
        if tail.kind=='elif':
            lines[-1]=lines[-1]+' elif '+_expression(tail.children[0])+' {'
            lines.extend(_statements(tail.children[1].children,depth+1));lines.append(prefix+'}')
            tail=_node(tail,'else');continue
        if tail.kind=='if':
            nested=_print_if(tail,depth);lines[-1]+=' else '+nested[0].lstrip();lines.extend(nested[1:]);break
        lines[-1]=lines[-1]+' else {'
        lines.extend(_statements(tail.children,depth+1));lines.append(prefix+'}');break
    return lines


def print_simplex(program):
    """Render a parsed program in deterministic canonical form."""
    blocks=[]
    for statement in program.statements:
        blocks.append('\n'.join(_statement(statement,0)))
    if program.trailing_comments:blocks.append('\n'.join(program.trailing_comments))
    return '\n\n'.join(blocks)+('\n' if blocks else '')
