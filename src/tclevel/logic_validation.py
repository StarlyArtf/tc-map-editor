"""Targeted semantic guards for active Simplex AST graphs.

The graph may share expressions and retain disconnected drafts. Validation follows
each active use with its lexical environment; a node-wide visited set would miss
an expression reused outside the block where its variable was declared. This is
deliberately not a replacement for the native compiler's type/host validation.
"""
from .project import ProjectError
from .simplex_syntax import parse_simplex


_DECLARATIONS = {'global_var', 'var', 'let', 'const_decl'}
_READS = {'identifier', 'local_var_read', 'global_var_read', 'enum_value'}
_SETS = {'assign', 'local_var_set', 'global_var_set'}
_CASE_FIELDS_IGNORED = {
    'span', 'leading_comments', 'trailing_comments', 'implicit_default',
    'ui_binding_unresolved', 'variable_scope', 'declared_type',
}
_CASE_EXPRESSIONS = _READS | {
    'number', 'string', 'bool', 'cycle', 'test_result', 'binary', 'concat',
    'unary', 'ternary', 'group', 'reroute', 'member', 'input_read',
    'output_read', 'output_is_z', 'index', 'cast', 'type_construct',
    'generic', 'type_argument',
}


def _case_fields(value):
    if isinstance(value, dict):
        return tuple(sorted((key, _case_fields(item)) for key, item in value.items() if key not in _CASE_FIELDS_IGNORED))
    if isinstance(value, list):
        return tuple(_case_fields(item) for item in value)
    return value


def _reachable(section):
    edges = {}
    for edge in section.edges:
        edges.setdefault(edge.source, []).append(edge.target)
    pending = [link.target for link in section.root_links]
    result = set()
    while pending:
        identity = pending.pop()
        if identity in result:
            continue
        result.add(identity)
        pending.extend(edges.get(identity, ()))
    return result


class _SectionContext:
    def __init__(self, document, section, check=True):
        self.document = document
        self.section = section
        self.function_name = section.function
        self.function_id = section.id
        self.check = check
        self.edges = {}
        for edge in section.edges:
            self.edges.setdefault(edge.source, []).append(edge)
        for edges in self.edges.values():
            edges.sort(key=lambda edge: edge.ordinal)
        self.symbols = document.variables
        active = set().union(*(_reachable(s) for s in document.sections))
        self.global_candidates = {s.id for s in self.symbols.values() if s.scope == 'global'}
        self.global_ids = {i for i in self.global_candidates if self.symbols[i].declaration_node_id in active}
        self.local_ids = {s.id for s in self.symbols.values() if s.scope == 'local' and s.owner_function_id == section.id}
        self.active_local_ids = {i for i in self.local_ids if self.symbols[i].declaration_node_id in active}
        self.by_declaration = {s.declaration_node_id: s.id for s in self.symbols.values()}
        self.parameters = {
            section.nodes[link.target].fields.get('name'): section.nodes[link.target].fields.get('type')
            for link in section.root_links if link.role == 'param' and link.target in section.nodes
        }
        self.global_ids = {i for i in self.global_ids if self.symbols[i].name not in self.parameters}
        self.environments = {}
        self.visited = set()
        self.capture_scopes = []

    def fail(self, node, message):
        if self.check:
            context = '函数 ' + self.function_name if self.function_name else '全局逻辑'
            raise ProjectError(f'{context} · 节点 {node.id[:8]}：{message}')

    def symbol(self, node, visible):
        identity = node.fields.get('variable_id')
        if identity:
            return self.symbols.get(identity)
        name = node.fields.get('name') or (node.fields.get('text') if node.kind == 'enum_value' else None)
        candidates = [self.symbols[i] for i in visible if i in self.symbols and self.symbols[i].name == name]
        local = next((s for s in candidates if s.scope == 'local'), None)
        if local:
            return local
        if name in self.parameters:
            return None
        if candidates:
            return candidates[0]
        # Compact array/template expressions contain syntax, rather than bound
        # graph nodes. A known local name is still subject to lexical scope.
        return next((self.symbols[i] for i in self.active_local_ids if self.symbols[i].name == name), None)

    def read(self, node, visible):
        symbol = self.symbol(node, visible)
        if symbol and symbol.scope == 'local' and symbol.id not in visible:
            self.fail(node, f'局部变量 {symbol.name} 不在当前块作用域内，或在声明前使用。')
        identity = node.fields.get('variable_id')
        if identity and symbol is None and node.kind == 'local_var_read':
            self.fail(node, '绑定的局部变量不存在，请重新选择变量。')
        return symbol

    def writable(self, node, visible):
        if node.kind in {'group', 'reroute'}:
            edges = self.edges.get(node.id, ())
            if edges:
                return self.writable(self.section.nodes[edges[0].target], visible)
        if node.kind in _READS:
            symbol = self.read(node, visible)
            if symbol and symbol.storage in {'let', 'const'}:
                self.fail(node, f'变量 {symbol.name} 是不可变（只读）绑定，不能重新赋值。')
            if node.kind != 'enum_value':
                return
        if node.kind in {'member', 'input_read', 'output_read', 'output_is_z', 'index'}:
            # The native compiler reports "Variable not mutable" for both
            # let-array indexing and let-struct member writes. Follow only the
            # target/base; an immutable index expression is perfectly legal.
            base = next((e for e in self.edges.get(node.id, ()) if e.role in {'target', 'object', 'base'}), None)
            if base:
                value = self.section.nodes[base.target]
                if value.kind in _READS | {'group', 'reroute', 'member', 'index'}:
                    self.writable(value, visible)
            return
        self.fail(node, '赋值目标必须是可写的变量、成员或下标，不能是字面量或函数调用。')

    def case_key(self, identity):
        """Conservatively identify equal deterministic case expressions.

        Native Simplex accepts repeated calls as separate runtime evaluations;
        opaque expressions and any tree containing a call are left to it.
        """
        node = self.section.nodes[identity]
        if node.kind not in _CASE_EXPRESSIONS:
            return None
        edges = self.edges.get(identity, ())
        if node.kind in {'group', 'reroute'}:
            return self.case_key(edges[0].target) if len(edges) == 1 else None
        if node.kind == 'number':
            text = str(node.fields.get('value', '0')).replace('_', '')
            try:
                value = int(text, 0) if text.lower().startswith(('0x', '0b')) else int(text, 10)
            except ValueError:
                return 'number', text
            return 'integer', value
        if node.kind in _READS | {'cycle'}:
            if node.fields.get('variable_id'):
                return 'variable', node.fields['variable_id']
            if node.fields.get('parameter_id'):
                return 'parameter', node.fields['parameter_id']
            return node.kind, _case_fields(node.fields)
        children = []
        for edge in edges:
            key = self.case_key(edge.target)
            if key is None:
                return None
            children.append((edge.role, key))
        kind = {'concat': 'binary', 'input_read': 'member', 'output_read': 'member', 'output_is_z': 'member'}.get(node.kind, node.kind)
        fields = {key: value for key, value in node.fields.items() if key not in _CASE_FIELDS_IGNORED}
        if node.kind == 'concat':
            fields = {'op': '+'}
        # Fold only operations with unambiguous, bounded integer semantics.
        # Cast widths, division, overflow and arbitrary host values stay opaque.
        if kind in {'binary', 'unary'} and not fields.get('type'):
            values = [key[1] for _, key in children if key[0] == 'integer']
            result = None
            operator = fields.get('op')
            if kind == 'unary' and len(values) == len(children) == 1:
                if operator == '-':
                    result = -values[0]
                elif operator == '+':
                    result = values[0]
            if kind == 'binary' and len(values) == len(children) == 2:
                left, right = values
                if operator == '+':
                    result = left + right
                elif operator == '-':
                    result = left - right
                elif operator == '*':
                    result = left * right
            if result is not None and all(-(1 << 63) <= value < (1 << 63) for value in values + [result]):
                return 'integer', result
        return kind, _case_fields(fields), tuple(children)

    def switch_cases(self, node):
        seen = {}
        default = None
        for edge in self.edges.get(node.id, ()):
            if edge.role != 'case':
                continue
            case = self.section.nodes[edge.target]
            if case.fields.get('default'):
                if default is not None:
                    self.fail(case, 'switch 的 default 分支重复；每个 switch 只能有一个默认分支。')
                default = case.id
                continue
            value = next((e.target for e in self.edges.get(case.id, ()) if e.role == 'value'), None)
            key = self.case_key(value) if value is not None else None
            if key is None:
                continue
            if key in seen:
                self.fail(case, f'switch 分支值重复，与节点 {seen[key][:8]} 的 case 表达式相同。')
            seen[key] = case.id

    def parameter_read(self, node):
        if node.kind == 'cycle':
            if not self.function_name or self.parameters.get('cycle') != 'Int':
                self.fail(node, '读取 cycle 需要当前函数声明 cycle: Int 参数。')
            return
        required = 'Input' if node.kind == 'input_read' else 'Output'
        edges = self.edges.get(node.id, ())
        base = next((self.section.nodes[e.target] for e in edges if e.role in {'target', 'object', 'base'}), None)
        while base and base.kind in {'group', 'reroute'}:
            nested = self.edges.get(base.id, ())
            base = self.section.nodes[nested[0].target] if nested else None
        name = base.fields.get('name') if base and base.kind == 'identifier' else None
        if not self.function_name or self.parameters.get(name) != required:
            self.fail(node, f'读取 {required} 需要当前函数中匹配名称和类型的 {required} 参数。')

    def inline(self, value, visible, owner, role=None):
        """Inspect compact syntax without inserting nodes or changing stable IDs."""
        kind, fields = value.get('kind'), value.get('fields', {})
        if kind in _READS and role != 'callee':
            # Syntax nodes have no graph identity; diagnostics point at the array.
            from .logic_graph import GraphNode
            self.read(GraphNode(owner.id, kind, fields), visible)
        if kind == 'template':
            self.template(fields.get('text', ''), visible, owner)
        for child, child_role in zip(value.get('children', ()), value.get('roles', ())):
            self.inline(child, visible, owner, child_role)

    def template(self, text, visible, owner):
        # Interpolations are opaque tokens in the editor parser. Parse balanced
        # brace contents independently; unknown host expressions stay compiler-owned.
        start = None
        depth = 0
        quote = None
        escaped = False
        for index, character in enumerate(text[1:-1], 1):
            if escaped:
                escaped = False
                continue
            if character == '\\':
                escaped = True
                continue
            if quote:
                if character == quote:
                    quote = None
                continue
            if depth and character in {'"', "'"}:
                quote = character
            elif character == '{':
                if depth == 0:
                    start = index + 1
                depth += 1
            elif character == '}' and depth:
                depth -= 1
                if depth == 0:
                    result = parse_simplex('var __interpolation = ' + text[start:index])
                    if result.program and not result.diagnostics:
                        from .logic_graph import _syntax_data
                        self.inline(_syntax_data(result.program.statements[0].children[0]), visible, owner)

    def visit(self, identity, visible, loops=0, role=None):
        node = self.section.nodes[identity]
        environment = frozenset(visible)
        self.environments.setdefault(identity, []).append(environment)
        captures = frozenset().union(*self.capture_scopes)
        key = (identity, environment, loops, role == 'callee', self.function_id, tuple(sorted(self.parameters.items())), captures)
        if key in self.visited:
            return
        self.visited.add(key)
        edges = self.edges.get(identity, ())
        if node.kind == 'function':
            previous = self.function_name, self.function_id, self.parameters
            own_parameters = {
                self.section.nodes[e.target].fields.get('name'): self.section.nodes[e.target].fields.get('type')
                for e in edges if e.role == 'param'
            }
            # Native nested functions capture lexical variables and parameters.
            # Their own parameters shadow those captures; their loop context
            # always starts fresh, so an outer loop cannot authorize break.
            # Function bodies are resolved when called by the native compiler;
            # captures may therefore name later declarations in an enclosing
            # block. This permission never applies to the function's own locals.
            captured = set(visible) | captures
            names = {self.symbols[i].name for i in captured}
            self.parameters = {name: typ for name, typ in self.parameters.items() if name not in names}
            self.parameters.update(own_parameters)
            self.function_name, self.function_id = node.fields.get('name', ''), node.id
            scope = {i for i in captured if self.symbols[i].name not in own_parameters}
            try:
                for edge in edges:
                    if edge.role != 'param':
                        self.visit(edge.target, scope, 0, edge.role)
            finally:
                self.function_name, self.function_id, self.parameters = previous
            return
        if node.kind == 'block':
            scope = set(visible)
            declarations = {
                self.by_declaration[e.target] for e in edges
                if e.role == 'statement' and self.section.nodes[e.target].kind in _DECLARATIONS and e.target in self.by_declaration
            }
            self.capture_scopes.append(declarations)
            try:
                for edge in edges:
                    self.visit(edge.target, scope, loops, edge.role)
                    statement = self.section.nodes[edge.target]
                    if edge.role == 'statement' and statement.kind in _DECLARATIONS:
                        declaration_id = self.by_declaration.get(statement.id)
                        if declaration_id:
                            name = self.symbols[declaration_id].name
                            scope = {i for i in scope if self.symbols[i].name != name}
                            scope.add(declaration_id)
            finally:
                self.capture_scopes.pop()
            return
        if node.kind in {'break', 'continue'} and not loops:
            self.fail(node, f'{node.kind} 必须位于循环体内。')
        if node.kind == 'switch':
            self.switch_cases(node)
        if node.kind in _READS and role != 'callee':
            self.read(node, visible)
        if node.kind in {'input_read', 'output_read', 'output_is_z', 'cycle'}:
            self.parameter_read(node)
        if node.kind in _SETS:
            if node.kind != 'assign' and node.fields.get('variable_id'):
                self.read(node, visible)
            target = next((e for e in edges if e.role == 'target'), None)
            if target:
                self.writable(self.section.nodes[target.target], visible)
        if node.kind == 'array':
            for item in node.fields.get('items', ()):
                self.inline(item, visible, node)
        if node.kind == 'template':
            self.template(node.fields.get('text', ''), visible, node)
        for edge in edges:
            nested_loops = loops + 1 if node.kind in {'while', 'for'} and edge.role == 'body' else loops
            self.visit(edge.target, visible, nested_loops, edge.role)

    def run(self):
        for link in sorted(self.section.root_links, key=lambda item: (item.top_index, item.ordinal)):
            if link.role != 'param':
                self.visit(link.target, self.global_ids)


def validate_semantics(document):
    """Raise ProjectError for invalid active code; ignore disconnected drafts.

    Run structural validation first. No graph fields or source text are mutated.
    """
    for section in document.sections:
        _SectionContext(document, section).run()


def available_variable_ids(document, section_id, node_id=None):
    """Return variables visible at every active use of a selected node.

    A draft has no execution position yet, so keep all candidates from its
    function. Its scope is checked when it is connected into active code.
    """
    section = next((s for s in document.sections if s.id == section_id), None)
    if section is None:
        return set()
    context = _SectionContext(document, section, check=False)
    if node_id is not None:
        context.run()
        environments = context.environments.get(node_id)
        if environments:
            return set.intersection(*(set(environment) for environment in environments))
    return context.global_candidates | context.local_ids
