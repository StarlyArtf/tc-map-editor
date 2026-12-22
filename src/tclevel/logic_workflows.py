"""Convenience workflows lowered entirely to ordinary native Simplex AST nodes.

Graph-only fields (exclude from syntax and the generic inspector): workflow_key,
count_loop, workflow_owner, workflow_role. A counted while owns a hidden sibling
initializer and a protected first body increment. Its ``count_loop`` dictionary
records initializer_id, increment_id, counter_symbol_id, index, start, end and
step. The initializer
and increment carry workflow_owner=<while id>, workflow_role=initializer/increment.

Execution insertion must call attach_counted_loop *before* its usual detach and
insert; True means this helper already inserted both siblings. User statements
in a counted body must be inserted after its first increment. The UI must protect
both generated statements and their expression descendants against independent
editing/deletion. Disconnecting a counted while must call detach_counted_loop;
deleting it must also delete both generated statements. Source editing remains
ordinary source editing and can dissolve the convenience workflow.
"""

from .project import ProjectError


_SOURCES = {
    'array_length': ('values.len()', 'expression'),
    'array_set': ('values[0] = 0', 'statement'),
    'field_set': ('value.field = 0', 'statement'),
    'method_call': ('value.custom_method()', 'statement'),
    'assert': ('if !true {\nset_error("message")\nreturn fail\n}', 'statement'),
}


def _syntax(source, form='statement'):
    from .logic_authoring import NodeTemplate, _parse_template
    return _parse_template(NodeTemplate('workflow', '', '', source, form))


def _attach_statement(section, node_id):
    from .logic_authoring import _body, _sequence, _set_sequence
    from .logic_graph import RootLink
    block = _body(section)
    if block:
        sequence = _sequence(section, block.id)
        position = len(sequence) - 1 if sequence and section.nodes[sequence[-1]].kind == 'return' else len(sequence)
        sequence.insert(position, node_id)
        _set_sequence(section, block.id, sequence)
    else:
        position = max([r.top_index for r in section.root_links] + [section.top_index]) + 1
        section.root_links.append(RootLink(node_id, 'statement', len(section.root_links), position))


def create_workflow(document, section_id, key, x=0, y=0, attach=False):
    """Create a native node (or counted-loop group), leaving it a draft by default."""
    from .logic_authoring import _insert, _body, _sequence
    section = next((s for s in document.sections if s.id == section_id), None)
    if not section:
        raise ProjectError('请选择函数或全局分区。')
    if key == 'assert' and (not section.function or section.fields.get('return_type') != 'TestResult'):
        raise ProjectError('测试断言只能用于返回 TestResult 的函数。')
    if key == 'count_loop':
        if not section.function or not _body(section):
            raise ProjectError('计数循环只能用于函数体。')
        names = {n.fields.get('name') for n in section.nodes.values() if n.kind in {'var', 'let', 'global_var', 'const_decl', 'param'}}
        names.update(symbol.name for symbol in document.variables.values())
        index = 'index'
        suffix = 1
        while index in names:
            suffix += 1
            index = 'index' + str(suffix)
        initializer = _insert(section, _syntax(f'var {index} = -1'), x, y - 90)
        loop = _insert(section, _syntax(f'while {index} + 1 < 4 {{\n{index} = {index} + 1\n}}'), x, y)
        from .logic_authoring import child, children, fresh
        from .logic_graph import VariableSymbol
        increment = _sequence(section, child(section, loop, 'body').id)[0]
        variable_id = fresh()
        section.nodes[initializer].fields.update(variable_id=variable_id, variable_scope='local', declared_type='Int')
        document.variables[variable_id] = VariableSymbol(variable_id, index, 'Int', 'var', 'local', section.id, initializer)
        pending = [loop]
        while pending:
            node_id = pending.pop()
            node = section.nodes[node_id]
            if node.kind == 'identifier' and node.fields.get('name') == index:
                node.kind = 'local_var_read'
                node.fields.update(variable_id=variable_id, variable_scope='local')
            pending.extend(edge.target for edge in children(section, node_id))
        section.nodes[increment].kind = 'local_var_set'
        section.nodes[increment].fields.update(variable_id=variable_id, variable_scope='local')
        section.nodes[loop].fields.update(workflow_key=key, count_loop={
            'initializer_id': initializer, 'increment_id': increment,
            'counter_symbol_id': variable_id, 'index': index, 'start': 0, 'end': 4, 'step': 1,
        })
        for node_id, role in [(initializer, 'initializer'), (increment, 'increment')]:
            section.nodes[node_id].fields.update(workflow_owner=loop, workflow_role=role)
        if attach:
            body = _body(section)
            sequence = _sequence(section, body.id)
            position = len(sequence) - 1 if sequence and section.nodes[sequence[-1]].kind == 'return' else len(sequence)
            attach_counted_loop(document, loop, body.id, position)
        return loop
    if key not in _SOURCES:
        raise ProjectError('未知工作流节点。')
    source, form = _SOURCES[key]
    node_id = _insert(section, _syntax(source, form), x, y)
    section.nodes[node_id].fields['workflow_key'] = key
    if attach and form == 'statement':
        _attach_statement(section, node_id)
    return node_id


def attach_counted_loop(document, loop_id, block_id, position):
    """Move initializer and while together; return False for ordinary statements.

    ``position`` addresses the destination sequence before detaching either node.
    The function handles the entire insertion when it returns True.
    """
    from .logic_authoring import section_for, _sequence, _set_sequence, _detach_statement, validate_graph
    section = section_for(document, loop_id)
    metadata = section.nodes[loop_id].fields.get('count_loop')
    if not metadata:
        return False
    block = section.nodes.get(block_id)
    if not block or block.kind != 'block':
        raise ProjectError('计数循环必须连接到当前函数的执行分支。')
    initializer = metadata['initializer_id']
    if initializer not in section.nodes:
        raise ProjectError('计数循环缺少初始化节点。')
    old = _sequence(section, block_id)
    position = max(0, min(position, len(old)))
    position -= sum(n in {initializer, loop_id} for n in old[:position])
    _detach_statement(section, initializer)
    _detach_statement(section, loop_id)
    sequence = _sequence(section, block_id)
    sequence[position:position] = [initializer, loop_id]
    _set_sequence(section, block_id, sequence)
    validate_graph(document)
    return True


def detach_counted_loop(document, loop_id):
    """Detach both generated siblings, preserving all nodes as an editable draft."""
    from .logic_authoring import section_for, _detach_statement
    section = section_for(document, loop_id)
    metadata = section.nodes[loop_id].fields.get('count_loop')
    if not metadata:
        return False
    _detach_statement(section, metadata['initializer_id'])
    _detach_statement(section, loop_id)
    return True


def configure_counted_loop(document, loop_id, start=0, end=4, step=1):
    """Set an increasing end-exclusive range with integer constants.

    Bounds are restricted so ``start-step`` and the final ``index+step`` fit a
    signed 64-bit native Int. ``start >= end`` deliberately produces zero trips.
    """
    from .logic_authoring import section_for, child, _replace_expression
    if any(type(value) is not int for value in (start, end, step)):
        raise ProjectError('计数循环起点、终点和步长必须是整数。')
    minimum, maximum = -(1 << 63), (1 << 63) - 1
    if not (0 < step <= maximum and minimum <= start <= maximum and minimum <= end <= maximum
            and start - step >= minimum and end - 1 + step <= maximum):
        raise ProjectError('计数循环需要正步长，且所有计算必须在 Int 范围内。')
    section = section_for(document, loop_id)
    metadata = section.nodes[loop_id].fields.get('count_loop')
    if not metadata:
        raise ProjectError('请选择计数循环。')
    initializer = metadata['initializer_id']
    increment = metadata['increment_id']
    if initializer not in section.nodes or increment not in section.nodes:
        raise ProjectError('计数循环生成节点不完整。')
    condition = child(section, loop_id, 'condition')
    candidate = child(section, condition.id, 'left')
    value = child(section, increment, 'value')
    for owner, role, ordinal, number in [
        (initializer, 'value', 0, start - step),
        (candidate.id, 'right', 1, step),
        (condition.id, 'right', 1, end),
        (value.id, 'right', 1, step),
    ]:
        _replace_expression(section, owner, role, ordinal, _syntax(str(number), 'expression'))
    metadata.update(start=start, end=end, step=step)
