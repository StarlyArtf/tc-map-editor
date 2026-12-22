"""Known 2.1.334 simulation-loader limits, independent of compile.dll.

The game's dependency-DAG scan accepts static arrays of integers only.
compile.dll accepts more types, so its success cannot establish this contract.
Unknown element types are left to the native compiler; this is not an interpreter.
"""
import json
from .simplex_syntax import SyntaxDiagnostic


_DECLARATIONS = {'const_decl', 'global_var', 'var', 'let'}
_NON_INTEGER = {'string': '字符串', 'array': '嵌套数组', 'struct': '结构体', 'tuple': '元组'}
_UNKNOWN = object()


def _type_kind(name):
    if name == 'Str':return 'string'
    if name.startswith(('Arr[', '[')):return 'array'
    if name in {'Int', 'Bool', 'Char'} or (name[:1] in {'U', 'S'} and name[1:].isdigit()):return 'integer'
    return 'unknown'


def _value_kind(node, bindings, functions):
    if node.kind in {'string', 'template'}:return 'string'
    if node.kind in {'number', 'bool'}:return 'integer'
    if node.kind in {'array', 'tuple'}:return node.kind
    if node.kind == 'struct_literal':return 'struct'
    if node.kind in {'identifier', 'enum_value'}:
        return bindings.get(node.fields.get('name', node.fields.get('text')), 'unknown')
    if node.kind in {'cast', 'type_construct'}:return _type_kind(node.fields.get('type', ''))
    if node.kind == 'group' and node.children:return _value_kind(node.children[0], bindings, functions)
    if node.kind == 'call' and node.children:
        callee = node.children[0]
        if callee.kind == 'identifier':return functions.get(callee.fields['name'], 'unknown')
    if node.kind == 'binary' and node.fields.get('op') == '+':
        if any(_value_kind(child, bindings, functions) == 'string' for child in node.children):return 'string'
    if node.kind == 'ternary':
        kinds=[_value_kind(child,bindings,functions) for child in node.children[1:]]
        if len(kinds)==2 and kinds[0]==kinds[1]:return kinds[0]
        condition=_constant_value(node.children[0],{})
        if condition is not _UNKNOWN:
            return _value_kind(node.children[1 if condition else 2],bindings,functions)
    return 'unknown'


def _constant_value(node,values):
    """Fold small literal/constant conditions; uncertain or overflowing values stay unknown."""
    if node.kind == 'bool':return node.fields['value'] == 'true'
    if node.kind == 'number':
        text=node.fields['text'].replace('_','')
        try:return int(text,0 if text.lower().startswith(('0x','0b','0o')) else 10)
        except ValueError:return _UNKNOWN
    if node.kind == 'string':
        try:return json.loads(node.fields['text'])
        except ValueError:return _UNKNOWN
    if node.kind in {'identifier','enum_value'}:
        return values.get(node.fields.get('name',node.fields.get('text')),_UNKNOWN)
    if node.kind == 'group' and node.children:return _constant_value(node.children[0],values)
    if node.kind == 'unary':
        value=_constant_value(node.children[0],values)
        if value is _UNKNOWN:return _UNKNOWN
        op=node.fields.get('op')
        if op=='!':return not value
        if isinstance(value,int):
            if op=='-':return -value
            if op=='+':return value
            if op=='~':return ~value
    if node.kind == 'ternary':
        condition=_constant_value(node.children[0],values)
        if condition is not _UNKNOWN:return _constant_value(node.children[1 if condition else 2],values)
    if node.kind == 'binary':
        a,b=(_constant_value(child,values) for child in node.children)
        op=node.fields['op']
        if op=='&&' and ((a is not _UNKNOWN and not a) or (b is not _UNKNOWN and not b)):return False
        if op=='||' and ((a is not _UNKNOWN and a) or (b is not _UNKNOWN and b)):return True
        if a is _UNKNOWN or b is _UNKNOWN:return _UNKNOWN
        try:
            if op=='&&':return bool(a and b)
            if op=='||':return bool(a or b)
            if op=='==':return a==b
            if op=='!=':return a!=b
            if type(a) is type(b) or (isinstance(a,int) and isinstance(b,int)):
                if op=='<':return a<b
                if op=='>':return a>b
                if op=='<=':return a<=b
                if op=='>=':return a>=b
            if not isinstance(a,int) or not isinstance(b,int):return _UNKNOWN
            if op=='+':result=a+b
            elif op=='-':result=a-b
            elif op=='*':result=a*b
            elif op=='&':result=a&b
            elif op=='|':result=a|b
            elif op=='^':result=a^b
            elif op in {'<<','>>'} and 0<=b<64:result=a<<b if op=='<<' else a>>b
            else:return _UNKNOWN
            return result if -(1<<63)<=result<(1<<63) else _UNKNOWN
        except (TypeError,ValueError):return _UNKNOWN
    return _UNKNOWN


def runtime_diagnostics(program):
    """Return source-located loader incompatibilities from a parsed program."""
    diagnostics = []
    functions = {'str': 'string', 'get_screen_connection': 'string'}
    functions.update({n.fields['name']: _type_kind(n.fields.get('return_type', ''))
                      for n in program.statements if n.kind == 'function'})
    bindings = {};values = {}
    # Resolve global aliases, including declarations below a function body.
    declarations = [n for n in program.statements if n.kind in _DECLARATIONS and n.children]
    for _ in range(len(declarations) + 1):
        changed = False
        for node in declarations:
            kind = _value_kind(node.children[0], bindings, functions)
            if kind != 'unknown' and bindings.get(node.fields['name']) != kind:
                bindings[node.fields['name']] = kind;changed = True
            if node.kind=='const_decl':
                value=_constant_value(node.children[0],values)
                if value is not _UNKNOWN and values.get(node.fields['name'],_UNKNOWN)!=value:
                    values[node.fields['name']]=value;changed=True
        if not changed:break

    def visit(node, scope, calls, constants, static_branch=False, certain=True):
        if node.kind == 'function':
            local = dict(scope);local_constants=dict(constants)
            for child, role in zip(node.children, node.roles):
                if role == 'param':
                    local[child.fields['name']] = _type_kind(child.fields['type'])
                    local_constants[child.fields['name']]=_UNKNOWN
            for child, role in zip(node.children, node.roles):
                if role == 'body':visit(child, local, calls,local_constants,certain=certain)
            return
        if node.kind == 'block':
            local = dict(scope);local_calls = dict(calls)
            local_calls.update({n.fields['name']: _type_kind(n.fields.get('return_type', ''))
                                for n in node.children if n.kind == 'function'})
            local_constants=dict(constants)
            for child in node.children:visit(child, local, local_calls,local_constants,certain=certain)
            return
        if node.kind == 'static_if' or (node.kind in {'elif','if'} and static_branch):
            children = dict(zip(node.roles, node.children))
            value=_constant_value(children['condition'],constants)
            truth=None if value is _UNKNOWN else bool(value)
            if truth is not False:
                body = children.get('then', children.get('body'))
                if body:visit(body, dict(scope), calls,dict(constants),certain=certain and truth is not None)
            if truth is not True and 'else' in children:
                visit(children['else'], dict(scope), calls,dict(constants),static_branch=True,
                      certain=certain and truth is not None)
            return
        if node.kind == 'array':
            for element in node.children:
                kind = _value_kind(element, scope, calls)
                if kind in _NON_INTEGER:
                    message = ('原版仿真加载器仅支持整数元素的静态数组；这里包含' + _NON_INTEGER[kind] +
                               '，游戏加载时可能触发内部断言（SIGABRT）。请改用整数编码、分支函数或独立变量。')
                    if not certain:message='无法静态确定此编译期分支是否启用；'+message
                    diagnostics.append(SyntaxDiagnostic('RUNTIME_ARRAY_ELEMENT', message, element.span or node.span,
                                                        'error' if certain else 'warning'))
                    return
        if node.kind in _DECLARATIONS and node.children:
            visit(node.children[0], scope, calls,constants,certain=certain)
            scope[node.fields['name']] = _value_kind(node.children[0], scope, calls)
            constants[node.fields['name']]=(_constant_value(node.children[0],constants)
                                          if node.kind in {'const_decl','let'} else _UNKNOWN)
            return
        for child in node.children:visit(child, scope, calls,constants,certain=certain)

    for statement in program.statements:visit(statement, bindings, functions,values)
    return diagnostics
