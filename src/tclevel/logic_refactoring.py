"""Reference-aware edits of the graph, without rebuilding its stable node identities.

Named def calls and parameter reads are resolved in lexical block order. Ambiguous
overloads, opaque source references and edits requiring invented writable values
are rejected before any mutation. Detached expression nodes remain graph drafts.
"""
from dataclasses import dataclass
import re

from .logic_graph import GraphEdge, RootLink, _syntax_data
from .project import ProjectError
from .simplex_syntax import SyntaxNode, _Lexer, parse_simplex


_IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_]*\Z')
_READS = {'identifier', 'cycle', 'global_var_read', 'local_var_read'}
_DECLARATIONS = {'var', 'let', 'global_var', 'const_decl'}
_TYPE_FIELDS = {'type', 'return_type', 'declared_type'}


def _identifier(name):
    from .logic_authoring import SIMPLEX_KEYWORDS
    name = str(name).strip()
    if not _IDENTIFIER.fullmatch(name) or name in SIMPLEX_KEYWORDS:
        raise ProjectError('名称必须是有效标识符，且不能使用关键字。')
    return name


def _type(type_name):
    type_name = str(type_name).strip()
    parsed = parse_simplex(f'def __check(value: {type_name}) None {{}}')
    if (not parsed.program or parsed.diagnostics or len(parsed.program.statements) != 1
            or parsed.program.statements[0].children[0].fields.get('type') != type_name):
        raise ProjectError('类型名称或类型表达式无效。')
    return type_name


def _section(document, section_id):
    section = next((item for item in document.sections if item.id == section_id and item.function), None)
    if section is None:
        raise ProjectError('请选择有效的函数分区。')
    return section


def _parameters(section):
    return [section.nodes[link.target] for link in sorted(section.root_links, key=lambda link: link.ordinal)
            if link.role == 'param' and link.target in section.nodes]


def _parameter(section, param_id):
    parameter = next((node for node in _parameters(section) if node.id == param_id), None)
    if parameter is None:
        raise ProjectError('参数不属于当前函数。')
    return parameter


def _named_function(document, section):
    if section.fields.get('keyword', 'def') not in {None, 'def'}:
        raise ProjectError('方法或运算符重载的签名不能自动重构，请在源码中同步修改。')
    if sum(item.function == section.function for item in document.sections) != 1:
        raise ProjectError('函数存在同名重载，无法安全确定调用目标。')


@dataclass
class _Node:
    section: object
    value: object
    embedded: bool = False

    @property
    def kind(self):
        return self.value['kind'] if self.embedded else self.value.kind

    @property
    def fields(self):
        return self.value.setdefault('fields', {}) if self.embedded else self.value.fields

    @property
    def key(self):
        return ('syntax', id(self.value)) if self.embedded else ('graph', self.value.id)

    def children(self):
        if self.embedded:
            return [(role, _Node(self.section, child, True)) for child, role
                    in zip(self.value.get('children', []), self.value.get('roles', []))]
        if self.kind == 'array':
            return [('item', _Node(self.section, item, True)) for item in self.fields.get('items', [])]
        edges = sorted((edge for edge in self.section.edges if edge.source == self.value.id), key=lambda edge: edge.ordinal)
        if any(edge.target not in self.section.nodes for edge in edges):
            raise ProjectError('图中存在失效连接，请先修复后再重构。')
        return [(edge.role, _Node(self.section, self.section.nodes[edge.target])) for edge in edges]


@dataclass
class _Occurrence:
    node: _Node
    environment: dict
    role: str
    binding: tuple | None


def _occurrences(document):
    """Resolve references independently of cached variable metadata and node sharing."""
    functions = {section.function for section in document.sections if section.function}
    global_names = {node.fields.get('name'): ('variable', node.id)
                    for section in document.sections if not section.function
                    for node in section.nodes.values() if node.kind in _DECLARATIONS}
    occurrences = []
    for section in document.sections:
        base = dict(global_names)
        for parameter in _parameters(section):
            base[parameter.fields.get('name')] = ('param', parameter.id)
        visited = set()
        active = set()

        def visit(node, environment, role=''):
            if node.key in active:
                raise ProjectError('图中存在循环，无法安全重构引用。')
            active.add(node.key); visited.add(node.key)
            if node.kind in _READS or (node.kind == 'param' and role != 'param'):
                name = 'cycle' if node.kind == 'cycle' else node.fields.get('name')
                binding = (('param', id(node.value) if node.embedded else node.value.id)
                           if node.kind == 'param' else environment.get(name))
                if binding is None and name in functions:
                    binding = ('function', name)
                occurrences.append(_Occurrence(node, dict(environment), role, binding))
            nested = dict(environment) if node.kind in {'block', 'function'} else environment
            child_nodes = node.children()
            if node.kind == 'block':
                # Native function declarations are visible before their textual
                # position. Multiple local overloads require semantic resolution.
                function_names = set()
                for child_role, child in child_nodes:
                    if child_role == 'statement' and child.kind == 'function':
                        name = child.fields.get('name')
                        binding_kind = 'ambiguous' if name in function_names else 'nested_function'
                        nested[name] = (binding_kind, child.key)
                        function_names.add(name)
            if node.kind == 'function':
                # Nested functions are stored inside the enclosing section rather
                # than as GraphSections. Their names and parameters form a new
                # scope, while unshadowed outer parameters remain captures.
                nested[node.fields.get('name')] = ('nested_function', node.key)
                for child_role, child in child_nodes:
                    if child_role == 'param':
                        identity = id(child.value) if child.embedded else child.value.id
                        nested[child.fields.get('name')] = ('param', identity)
            for child_role, child in child_nodes:
                effective_role = role if node.kind == 'group' and role == 'callee' else child_role
                visit(child, nested, effective_role)
                if node.kind == 'block' and child_role == 'statement' and child.kind in _DECLARATIONS:
                    nested[child.fields.get('name')] = ('variable', child.value['kind'] if child.embedded else child.value.id)
            active.remove(node.key)

        for link in sorted(section.root_links, key=lambda link: link.ordinal):
            if link.target in section.nodes:
                visit(_Node(section, section.nodes[link.target]), dict(base), link.role)
        # Drafts have no lexical statement position. Refuse their ambiguous names.
        draft_environment = dict(base)
        for node in section.nodes.values():
            if section.function and node.kind in _DECLARATIONS:
                draft_environment[node.fields.get('name')] = ('ambiguous', node.id)
        # Visit draft roots first, so argument identifiers inherit their call context.
        targets = {edge.target for edge in section.edges}
        draft_nodes = sorted(section.nodes.values(), key=lambda node: node.id in targets)
        for node in draft_nodes:
            if ('graph', node.id) not in visited:
                visit(_Node(section, node), dict(draft_environment))
    return occurrences


def _unique_nodes(document):
    seen = set()
    def visit(node):
        if node.key in seen:
            return
        seen.add(node.key)
        yield node
        for _, child in node.children():
            yield from visit(child)
    for section in document.sections:
        for node in section.nodes.values():
            yield from visit(_Node(section, node))


def _tokens(text):
    tokens, diagnostics = _Lexer(str(text)).tokenize()
    if diagnostics:
        raise ProjectError('原始声明无法安全解析，请先修复源码。')
    return tokens


def _opaque_references(document, names, section=None):
    for node in _unique_nodes(document):
        if section is not None and node.section.id != section.id:
            continue
        if node.kind not in {'raw_expression', 'template'}:
            continue
        text = str(node.fields.get('text', ''))
        if node.kind == 'template':
            text = text.strip('`')
        if any(token.kind == 'IDENT' and token.text in names for token in _tokens(text)):
            raise ProjectError('原始表达式或模板可能引用此名称，无法自动安全重构，请在源码中修改。')


def _calls(document, section, occurrences):
    _named_function(document, section)
    nodes = list(_unique_nodes(document))
    nested_functions = {node.key: node for node in nodes if node.kind == 'function'}
    signature = tuple((parameter.fields.get('type'), bool(parameter.fields.get('reference')))
                      for parameter in _parameters(section))
    by_node = {}
    for occurrence in occurrences:
        by_node.setdefault(occurrence.node.key, []).append(occurrence)
    matches = []
    for node in nodes:
        if node.kind not in {'call', 'to_text'}:
            continue
        callee = next((child for role, child in node.children() if role == 'callee'), None)
        while callee is not None and callee.kind == 'group':
            callee = next((child for _, child in callee.children()), None)
        if callee is None or callee.kind != 'identifier' or callee.fields.get('name') != section.function:
            continue
        references = by_node.get(callee.key, [])
        resolved = {reference.binding for reference in references}
        for binding in resolved:
            if not binding or binding[0] != 'nested_function':continue
            nested_function = nested_functions.get(binding[1])
            nested_signature = tuple((child.fields.get('type'), bool(child.fields.get('reference')))
                                     for role, child in nested_function.children() if role == 'param') if nested_function else None
            # Native overload lookup may fall back to the global function when
            # a same-name nested signature differs. Never guess its target.
            if (nested_signature != signature
                    or (nested_function.fields.get('keyword') or 'def') != 'def'):
                raise ProjectError('同名嵌套函数的重载可能调用全局函数，无法安全确定引用目标。')
        target = ('function', section.function)
        if target in resolved and resolved != {target}:
            raise ProjectError('共享调用节点具有不同作用域，无法确定引用目标。')
        if any(binding and binding[0] == 'ambiguous' for binding in resolved):
            raise ProjectError('草稿调用被局部同名变量遮蔽，无法安全重构。')
        if target in resolved:
            matches.append((node, callee, references))
    return matches


def _arguments(call):
    return [child for role, child in call.children() if role in {'argument', 'arg'}]


def _check_calls(calls, parameter_count):
    if any(len(_arguments(call)) != parameter_count for call, _, _ in calls):
        raise ProjectError('已有调用的参数数量与函数签名不一致，请先修复调用。')


def _parameter_reads(document, section, parameter, name, occurrences):
    target = ('param', parameter.id)
    reads = [item for item in occurrences if item.node.section.id == section.id and item.binding == target]
    chosen = {item.node.key for item in reads}
    for occurrence in occurrences:
        if occurrence.node.key in chosen and occurrence.binding != target:
            raise ProjectError('共享参数读取位于不同作用域，无法安全重构。')
        if occurrence.node.section.id == section.id and occurrence.binding and occurrence.binding[0] == 'ambiguous':
            if occurrence.node.fields.get('name') in {parameter.fields['name'], name}:
                raise ProjectError('参数与草稿局部变量同名，无法确定读取归属。')
    if name != parameter.fields['name']:
        # Avoid capturing any existing local/global read or declaration.
        if any(node.fields.get('name') == name and node.id != parameter.id
               and node.kind in _DECLARATIONS | {'param'} for node in section.nodes.values()):
            raise ProjectError('参数名称与现有参数或局部变量冲突。')
        for occurrence in occurrences:
            if occurrence.node.section.id != section.id:
                continue
            if occurrence.node.fields.get('name') == name and occurrence.binding != target:
                raise ProjectError('新参数名会遮蔽已有引用。')
            if occurrence.binding == target and name in occurrence.environment:
                raise ProjectError('新参数名会被当前作用域中的变量遮蔽。')
    return {item.node.key: item.node for item in reads}.values()


def rename_function(document, section_id, new_name, return_type=None):
    section = _section(document, section_id)
    keyword = section.fields.get('keyword') or 'def'
    if new_name != section.function or keyword in {'def', 'dot'}:
        new_name = _identifier(new_name)
    type_name = _type(return_type) if return_type is not None else None
    if new_name == section.function:
        if type_name is not None:
            section.fields['return_type'] = type_name
        return
    _named_function(document, section)
    probe = parse_simplex('var __callee = ' + new_name + '()')
    if (not probe.program or probe.diagnostics
            or probe.program.statements[0].children[0].kind != 'call'):
        raise ProjectError('函数名不能与类型构造语法混淆，请使用小写字母或下划线开头。')
    if any(item.id != section.id and item.function == new_name for item in document.sections):
        raise ProjectError('函数名称已存在。')
    occurrences = _occurrences(document)
    _opaque_references(document, {section.function, new_name})
    calls = _calls(document, section, occurrences)
    for _, callee, references in calls:
        if any(new_name in item.environment for item in references):
            raise ProjectError('新函数名会被调用位置的变量或参数遮蔽。')
        if any(item.node.key == callee.key and item.role != 'callee' for item in occurrences):
            raise ProjectError('调用名称节点也被用作其他表达式，不能安全重命名。')
    for _, callee, _ in calls:
        callee.fields['name'] = new_name
    section.function = new_name; section.title = new_name
    if type_name is not None:
        section.fields['return_type'] = type_name


def _bound_declarations(node, document, occurrences):
    nodes = document.all_nodes()
    return [nodes.get(item.binding[1]) for item in occurrences if item.node.key == node.key
            and item.binding and item.binding[0] in {'variable', 'param'}]


def _writable(node, document, occurrences):
    if node.kind == 'group':
        return bool(node.children()) and _writable(node.children()[0][1], document, occurrences)
    if node.kind in {'identifier', 'cycle', 'global_var_read', 'local_var_read', 'param'}:
        declarations = _bound_declarations(node, document, occurrences)
        if any(declaration is None or declaration.kind in {'let', 'const_decl'} for declaration in declarations):
            return False
        symbol = document.variables.get(node.fields.get('variable_id'))
        return symbol is None or symbol.storage == 'var'
    if node.kind in {'member', 'input_read', 'output_read', 'output_is_z', 'index'}:
        return bool(node.children()) and _writable(node.children()[0][1], document, occurrences)
    return False


def _resolved_type(document, type_name, active=None):
    from .logic_authoring import declared_types
    active = set() if active is None else set(active)
    if type_name in active:
        raise ProjectError('类型别名存在循环，无法安全重构。')
    active.add(type_name)
    if type_name.startswith('Arr[') and type_name.endswith(']'):
        return 'Arr[' + _resolved_type(document, type_name[4:-1], active) + ']'
    if declared_types(document).get(type_name) != 'alias':
        return type_name
    for node in _unique_nodes(document):
        if node.kind not in {'type_decl', 'struct_decl', 'enum_decl'}:continue
        text = str(node.fields.get('text', ''))
        tokens = [token for token in _tokens(text) if token.kind not in {'COMMENT', 'NEWLINE', 'EOF'}]
        if tokens and tokens[0].text == type_name and len(tokens) > 1:
            expression = ''.join(token.text for token in tokens[1:])
            return _resolved_type(document, expression, active)
    return type_name


def _argument_type(node, document, occurrences, changed_parameter, type_name, active=None):
    active = set() if active is None else set(active)
    if node.key in active:return None
    active.add(node.key)
    children = node.children()
    infer = lambda child: _argument_type(child, document, occurrences, changed_parameter, type_name, active)
    if node.kind in {'cast', 'type_construct', 'struct_literal', 'type_argument'}:return node.fields.get('type')
    if node.kind == 'param':
        identity = id(node.value) if node.embedded else node.value.id
        return type_name if identity == changed_parameter else node.fields.get('type')
    if node.kind in {'group', 'unary'} and children:
        return 'Bool' if node.fields.get('op') == '!' else infer(children[0][1])
    if node.kind in {'string', 'template', 'concat', 'to_text'}:return 'Str'
    if node.kind == 'number':return 'Int'
    if node.kind in {'bool', 'output_is_z'}:return 'Bool'
    if node.kind in _READS:
        declarations = _bound_declarations(node, document, occurrences)
        types = set()
        for declaration in declarations:
            if declaration is None:return None
            if declaration.id == changed_parameter:types.add(type_name)
            elif declaration.kind == 'param':types.add(declaration.fields.get('type'))
            else:
                symbol = document.variables.get(declaration.fields.get('variable_id'))
                if symbol:types.add(symbol.type)
        return next(iter(types)) if len(types) == 1 else None
    if node.kind == 'array':
        types = {infer(child) for _, child in children}
        return 'Arr[' + next(iter(types)) + ']' if len(types) == 1 and None not in types else None
    if node.kind == 'index' and children:
        base = infer(children[0][1])
        return base[4:-1] if base and base.startswith('Arr[') else None
    if node.kind in {'member', 'input_read', 'output_read'} and children:
        from .logic_graph import _struct_field_type
        return _struct_field_type(document, infer(children[0][1]), node.fields.get('name'))
    if node.kind in {'call'}:
        callee = next((child for role, child in children if role == 'callee'), None)
        name = callee.fields.get('name') if callee and callee.kind == 'identifier' else None
        matches = [section.fields.get('return_type') for section in document.sections if section.function == name]
        return matches[0] if len(matches) == 1 else None
    if node.kind in {'binary', 'ternary'}:
        if node.kind == 'binary' and node.fields.get('op') in {'==', '!=', '<', '>', '<=', '>=', '&&', '||'}:return 'Bool'
        types = {infer(child) for role, child in children if role != 'condition'}
        return next(iter(types)) if len(types) == 1 else None
    return None


def _set_argument(call, index, value):
    """Retarget an existing input edge; retain its old expression as a draft."""
    if call.embedded:
        indices = [i for i, role in enumerate(call.value['roles']) if role in {'argument', 'arg'}]
        call.value['children'][indices[index]] = value.value
    else:
        edges = sorted((edge for edge in call.section.edges if edge.source == call.value.id
                        and edge.role in {'argument', 'arg'}), key=lambda edge: edge.ordinal)
        edges[index].target = value.value.id


def _reference_argument(call, index, argument, enabled):
    from .logic_authoring import fresh
    is_reference = argument.kind == 'unary' and argument.fields.get('op') == '$'
    if enabled == is_reference:
        return
    if enabled:
        if call.embedded:
            value = _Node(call.section, {'kind': 'unary', 'fields': {'op': '$'},
                                        'children': [argument.value], 'roles': ['value']}, True)
        else:
            from .logic_graph import GraphNode
            value_node = GraphNode(fresh(), 'unary', {'op': '$'}, argument.value.x, argument.value.y)
            call.section.nodes[value_node.id] = value_node
            call.section.edges.append(GraphEdge(fresh(), value_node.id, argument.value.id, 'value', 0))
            value = _Node(call.section, value_node)
    else:
        value = next(child for _, child in argument.children())
    _set_argument(call, index, value)


def update_parameter(document, section_id, param_id, name, type_name, reference=False):
    section = _section(document, section_id); parameter = _parameter(section, param_id)
    name = _identifier(name); type_name = _type(type_name)
    _named_function(document, section)
    if any(item.id != param_id and item.fields.get('name') == name for item in _parameters(section)):
        raise ProjectError('参数名称已存在。')
    occurrences = _occurrences(document)
    _opaque_references(document, {parameter.fields['name'], name}, section)
    reads = list(_parameter_reads(document, section, parameter, name, occurrences))
    if name != parameter.fields['name'] and name[:1].isupper() and reads:
        raise ProjectError('参数名不能与类型转换语法混淆，请使用小写字母或下划线开头。')
    calls = _calls(document, section, occurrences)
    _check_calls(calls, len(_parameters(section)))
    index = _parameters(section).index(parameter)
    if type_name != parameter.fields.get('type'):
        for call, _, _ in calls:
            argument_type = _argument_type(_arguments(call)[index], document, occurrences, parameter.id, type_name)
            if argument_type is None or _resolved_type(document, argument_type) != _resolved_type(document, type_name):
                raise ProjectError('已有调用的实参类型与新参数类型不一致，请先同步调用或在源码中重构。')
    if bool(reference) != bool(parameter.fields.get('reference')):
        for call, _, _ in calls:
            argument = _arguments(call)[index]
            if reference and not (argument.kind == 'unary' and argument.fields.get('op') == '$') and not _writable(argument, document, occurrences):
                raise ProjectError('引用参数需要可写变量；已有调用包含不可写表达式，请先修改调用。')
            if argument.kind == 'unary' and argument.fields.get('op') == '$' and len(argument.children()) != 1:
                raise ProjectError('引用实参缺少有效表达式。')
    for node in reads:
        node.fields['name'] = name
        if node.kind == 'cycle' and name != 'cycle':
            if node.embedded:node.value['kind'] = 'identifier'
            else:node.value.kind = 'identifier'
    if bool(reference) != bool(parameter.fields.get('reference')):
        for call, _, _ in calls:
            _reference_argument(call, index, _arguments(call)[index], bool(reference))
    parameter.fields.update(name=name, type=type_name)
    if reference:parameter.fields['reference'] = True
    else:parameter.fields.pop('reference', None)


def _default(document, type_name):
    from .logic_authoring import BUILTIN_TYPES, declared_types
    effective_type = _resolved_type(document, type_name)
    kind = declared_types(document).get(effective_type)
    if effective_type.startswith('Arr['):
        # Validate the element type without constructing an element value.
        inner = effective_type[4:-1]
        while inner.startswith('Arr[') and inner.endswith(']'):inner = inner[4:-1]
        if inner not in set(BUILTIN_TYPES) | set(declared_types(document)) | {'Input', 'Output'}:
            raise ProjectError('数组元素类型未知，无法生成安全默认值。')
    elif effective_type not in set(BUILTIN_TYPES) | set(declared_types(document)) | {'Input', 'Output'}:
        raise ProjectError('类型未知，无法生成安全默认值。')
    if effective_type == 'Bool':text = 'false'
    elif effective_type == 'Str':text = '""'
    elif effective_type.startswith('Arr['):text = f'array(<{effective_type[4:-1]}>, 0)'
    elif effective_type in {'Input', 'Output'} or kind == 'struct':text = f'{type_name} {{}}'
    elif kind == 'enum':
        raise ProjectError('枚举参数需要显式默认值，请先在源码中同步所有调用。')
    else:text = type_name + ' 0'
    result = parse_simplex('var __default = ' + text)
    if not result.program or result.diagnostics:
        raise ProjectError('无法为该类型生成安全默认值。')
    return result.program.statements[0].children[0]


def add_function_parameter(document, section_id, name, type_name, reference=False):
    from .logic_authoring import _insert, fresh
    section = _section(document, section_id); name = _identifier(name); type_name = _type(type_name)
    _named_function(document, section)
    if any(node.fields.get('name') == name and node.kind in _DECLARATIONS | {'param'} for node in section.nodes.values()):
        raise ProjectError('参数名称与现有参数或局部变量冲突。')
    occurrences = _occurrences(document)
    if any(item.node.section.id == section.id and item.node.fields.get('name') == name for item in occurrences):
        raise ProjectError('新参数名会遮蔽已有引用。')
    _opaque_references(document, {name}, section)
    calls = _calls(document, section, occurrences)
    _check_calls(calls, len(_parameters(section)))
    if reference and calls:
        raise ProjectError('引用参数没有可写的默认实参，请先在源码中同步已有调用。')
    default = _default(document, type_name) if calls else None
    fields = {'name': name, 'type': type_name}
    if reference:fields['reference'] = True
    parameter_id = _insert(section, SyntaxNode('param', fields), 0, 0)
    ordinal = next((link.ordinal for link in section.root_links if link.role == 'body'),
                   max((link.ordinal for link in section.root_links), default=-1) + 1)
    for link in section.root_links:
        if link.ordinal >= ordinal:link.ordinal += 1
    section.root_links.append(RootLink(parameter_id, 'param', ordinal, section.top_index))
    for call, _, _ in calls:
        if call.embedded:
            call.value.setdefault('children', []).append(_syntax_data(default))
            call.value.setdefault('roles', []).append('argument')
        else:
            argument_id = _insert(call.section, default, call.value.x, call.value.y, True)
            at = max((edge.ordinal for edge in call.section.edges if edge.source == call.value.id), default=-1) + 1
            call.section.edges.append(GraphEdge(fresh(), call.value.id, argument_id, 'argument', at))
    return parameter_id


def remove_function_parameter(document, section_id, param_id):
    section = _section(document, section_id); parameter = _parameter(section, param_id)
    _named_function(document, section)
    occurrences = _occurrences(document)
    _opaque_references(document, {parameter.fields['name']}, section)
    if list(_parameter_reads(document, section, parameter, parameter.fields['name'], occurrences)):
        raise ProjectError('参数仍被读取，请先移除或替换引用。')
    calls = _calls(document, section, occurrences)
    _check_calls(calls, len(_parameters(section)))
    index = _parameters(section).index(parameter)
    for call, _, _ in calls:
        if call.embedded:
            positions = [i for i, role in enumerate(call.value['roles']) if role in {'argument', 'arg'}]
            at = positions[index]
            call.value['children'].pop(at); call.value['roles'].pop(at)
        else:
            edges = sorted((edge for edge in call.section.edges if edge.source == call.value.id
                            and edge.role in {'argument', 'arg'}), key=lambda edge: edge.ordinal)
            edge = edges[index]; call.section.edges.remove(edge)
            for other in call.section.edges:
                if other.source == call.value.id and other.ordinal > edge.ordinal:other.ordinal -= 1
    removed = next(link for link in section.root_links if link.role == 'param' and link.target == param_id)
    section.root_links.remove(removed)
    for link in section.root_links:
        if link.ordinal > removed.ordinal:link.ordinal -= 1
    # A removed parameter has no meaningful standalone expression draft.
    if not any(edge.target == param_id or edge.source == param_id for edge in section.edges):
        section.nodes.pop(param_id, None)


def _replace_tokens(text, replacements):
    for token, replacement in sorted(replacements, key=lambda item: item[0].span.start, reverse=True):
        text = text[:token.span.start] + replacement + text[token.span.end:]
    return text


def _rename_type_expression(text, old_name, new_name):
    if not isinstance(text, str):return text
    tokens = _tokens(text)
    return _replace_tokens(text, [(token, new_name) for index, token in enumerate(tokens)
                                 if token.kind == 'IDENT' and token.text == old_name
                                 and (index == 0 or tokens[index - 1].text != '@')])


def _rename_type_declaration(text, old_name, new_name):
    tokens = [token for token in _tokens(text) if token.kind not in {'COMMENT', 'NEWLINE', 'EOF'}]
    if len(tokens) < 2:
        raise ProjectError('类型声明无效，无法安全重命名。')
    replacements = []
    if tokens[0].text == old_name:replacements.append((tokens[0], new_name))
    if tokens[1].text == 'Struct':
        type_slot = False
        for index, token in enumerate(tokens[2:], 2):
            if token.text == ':':type_slot = True
            elif token.text in {',', '}'}:type_slot = False
            elif type_slot and token.kind == 'IDENT' and token.text == old_name and tokens[index - 1].text != '@':
                replacements.append((token, new_name))
    elif tokens[1].text != 'Enum':
        replacements.extend((token, new_name) for index, token in enumerate(tokens[1:], 1)
                            if token.kind == 'IDENT' and token.text == old_name and tokens[index - 1].text != '@')
    return _replace_tokens(text, replacements)


def rename_type(document, old_name, new_name):
    from .logic_authoring import BUILTIN_TYPES, declared_types
    old_name = _identifier(old_name); new_name = _identifier(new_name)
    declarations = declared_types(document)
    if old_name not in declarations:
        raise ProjectError('找不到待重命名的类型声明。')
    if sum(node.kind in {'type_decl', 'struct_decl', 'enum_decl'}
           and str(node.fields.get('text', '')).strip().split(None, 1)[0].lstrip('@') == old_name
           for section in document.sections for node in section.nodes.values()
           if str(node.fields.get('text', '')).strip()) != 1:
        raise ProjectError('类型存在重复声明，无法安全确定引用目标。')
    if new_name != old_name and new_name in set(declarations) | set(BUILTIN_TYPES) | {'Input', 'Output', 'None', 'Char', 'TestResult', 'Arr', 'Struct', 'Enum'}:
        raise ProjectError('类型名称已存在或属于内置类型。')
    if old_name == new_name:return
    _opaque_references(document, {old_name, new_name})
    nodes = list(_unique_nodes(document)); changes = []
    for node in nodes:
        for key in _TYPE_FIELDS & node.fields.keys():
            value = _rename_type_expression(node.fields[key], old_name, new_name)
            if (key == 'type' and node.kind in {'cast', 'struct_literal', 'type_construct'}
                    and node.fields[key] == old_name and value != old_name and new_name[:1].islower()):
                raise ProjectError('该类型用于构造表达式，名称必须以大写字母开头，以保持源码语义。')
            if value != node.fields[key]:changes.append((node.fields, key, value))
        if node.kind in {'type_decl', 'struct_decl', 'enum_decl'}:
            value = _rename_type_declaration(node.fields.get('text', ''), old_name, new_name)
            changes.append((node.fields, 'text', value))
    for section in document.sections:
        for key in _TYPE_FIELDS & section.fields.keys():
            changes.append((section.fields, key, _rename_type_expression(section.fields[key], old_name, new_name)))
    symbols = [(symbol, _rename_type_expression(symbol.type, old_name, new_name)) for symbol in document.variables.values()]
    for fields, key, value in changes:fields[key] = value
    for symbol, value in symbols:symbol.type = value
