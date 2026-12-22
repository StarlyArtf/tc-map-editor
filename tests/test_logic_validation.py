"""Semantic guards exercise AST graph edits, including reusable expression DAGs."""
import importlib
import tempfile
import unittest
from pathlib import Path

from tclevel.logic_authoring import add_node, connect_data, connect_exec
from tclevel.logic_graph import program_to_graph
from tclevel.project import Project, ProjectError
from tclevel.simplex_syntax import parse_simplex
from tclevel.workspace import Workspace


def graph(source):
    result = parse_simplex(source)
    assert result.program is not None and not result.diagnostics, result.diagnostics
    return program_to_graph(result.program)


def validate(document):
    return importlib.import_module('tclevel.logic_validation').validate_semantics(document)


def available(document, section_id, node_id=None):
    return importlib.import_module('tclevel.logic_validation').available_variable_ids(document, section_id, node_id)


class SemanticWorkflowTests(unittest.TestCase):
    def test_connecting_break_outside_loop_rolls_back_graph_and_text(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create_blank(Path(directory) / 'project')
            project.write_file('main', 'test.si', b'def f() None {}\n')
            logic = Workspace(project).document('main').unified_logic
            section_id = logic.graph.sections[0].id
            draft = []
            logic.apply_graph_edit('草稿', lambda g: draft.append(add_node(g, section_id, 'break', attach=False)))
            before_graph, before_text = logic.graph.dump_bytes(), logic.source_text
            with self.assertRaisesRegex(ProjectError, 'break.*循环'):
                logic.apply_graph_edit('连接', lambda g: connect_exec(g, section_id, 'body', draft[0]))
            self.assertEqual(logic.graph.dump_bytes(), before_graph)
            self.assertEqual(logic.source_text, before_text)


class SemanticValidationTests(unittest.TestCase):
    def test_disconnected_control_and_parameter_reads_remain_editable_drafts(self):
        document = graph('def f() None {}')
        section = document.sections[0]
        for kind in ('break', 'continue', 'input', 'output', 'output_is_z', 'cycle'):
            add_node(document, section.id, kind, attach=False)
        validate(document)

    def test_disconnected_declaration_does_not_capture_unknown_host_identifier(self):
        document = graph('def f() Int { return value }')
        section = document.sections[0]
        add_node(document, section.id, 'var', attach=False)
        validate(document)

    def test_break_and_continue_require_a_loop_even_inside_switch(self):
        for control in ('break', 'continue'):
            for body in (control, 'switch 0\n    case 0 { ' + control + ' }'):
                with self.subTest(control=control, body=body):
                    with self.assertRaisesRegex(ProjectError, control + '.*循环'):
                        validate(graph('def f() None {\n' + body + '\n}'))

    def test_active_switch_rejects_duplicate_literal_and_expression_cases(self):
        for first, second in (('0', '0'), ('0', '0x0'), ('n + 1', 'n + 1'), ('1 + 1', '2'), ('"same"', "'same'")):
            with self.subTest(first=first, second=second):
                with self.assertRaisesRegex(ProjectError, 'f.*switch.*重复'):
                    validate(graph('def f(n: Int) None {\nswitch n\n    case ' + first + ' {}\n    case ' + second + ' {}\n}'))

    def test_switch_expression_keys_preserve_operators_fields_and_bindings(self):
        for first, second in (('n + 1', 'n - 1'), ('n + 1', 'n + 2'), ('left.a', 'right.a'), ('left.a', 'left.b')):
            with self.subTest(first=first, second=second):
                validate(graph('def f(n: Int, left: Packet, right: Packet) None {\nswitch n\n    case ' + first + ' {}\n    case ' + second + ' {}\n}'))

    def test_duplicate_switch_in_disconnected_draft_is_allowed(self):
        document = graph('def f(n: Int) None {\nswitch n\n    case 0 {}\n    case 0 {}\n}')
        section = document.sections[0]
        section.root_links = [link for link in section.root_links if link.role == 'param']
        validate(document)

    def test_active_switch_rejects_multiple_default_branches(self):
        with self.assertRaisesRegex(ProjectError, 'switch.*default.*重复'):
            validate(graph('def f(n: Int) None {\nswitch n\n    default {}\n    default {}\n}'))

    def test_repeated_call_cases_keep_native_runtime_evaluation(self):
        validate(graph('def f(n: Int) None {\nswitch n\n    case next() {}\n    case next() {}\n}'))

    def test_nested_loop_branches_accept_control_statements(self):
        validate(graph('def f() None {\nwhile true {\nif true { break } else { continue }\n}\n}'))

    def test_nested_function_cannot_break_or_continue_its_enclosing_loop(self):
        for control in ('break', 'continue'):
            with self.subTest(control=control):
                with self.assertRaisesRegex(ProjectError, 'inner.*' + control + '.*循环'):
                    validate(graph('def outer() None {\nwhile true {\ndef inner() None { ' + control + ' }\nbreak\n}\n}'))

    def test_nested_function_own_loop_accepts_control_statements(self):
        validate(graph('def outer() None {\ndef inner() None {\nwhile true {\nif true { break } else { continue }\n}\n}\n}'))

    def test_nested_function_uses_own_parameter_types_for_dedicated_reads(self):
        document = graph('def outer(input: Int, output: Int, cycle: Bool) None {\ndef inner(input: Input, output: Output, cycle: Int) Int {\nreturn input.a + output.b + cycle\n}\n}')
        section = document.sections[0]
        for node in section.nodes.values():
            if node.kind == 'member':
                base = next(section.nodes[e.target] for e in section.edges if e.source == node.id and e.role == 'target')
                node.kind = 'input_read' if base.fields.get('name') == 'input' else 'output_read'
            elif node.kind == 'identifier' and node.fields.get('name') == 'cycle':
                node.kind = 'cycle'
        validate(document)

    def test_nested_function_parameter_does_not_use_outer_local_binding(self):
        validate(graph('def outer() None {\nif true { var value = 1 }\ndef inner(value: Int) Int { return value }\n}'))

    def test_nested_function_parameter_shadows_visible_outer_local(self):
        validate(graph('def outer() None {\nvar value = 1\ndef inner(value: Int) Int { return value }\n}'))

    def test_nested_function_custom_parameter_types_preserve_ordinary_reads(self):
        validate(graph('def outer(cycle: Int) None {\ndef inner(cycle: Bool) Bool { return cycle }\n}'))
        validate(graph('type Packet Struct { a: Int }\ndef outer(input: Input) None {\ndef inner(input: Packet) Int { return input.a }\n}'))

    def test_nested_function_can_capture_visible_outer_locals(self):
        validate(graph('def outer() Int {\nvar value = 1\ndef inner() Int { return value }\nreturn inner()\n}'))

    def test_nested_function_can_capture_later_declarations_in_enclosing_block(self):
        validate(graph('def outer() Int {\ndef inner() Int { return value }\nvar value = 1\nreturn inner()\n}'))

    def test_nested_function_own_locals_still_require_declaration_before_use(self):
        with self.assertRaisesRegex(ProjectError, 'inner.*value.*声明'):
            validate(graph('def outer() None {\ndef inner() Int {\nvar first = value\nvar value = 1\nreturn first\n}\n}'))

    def test_nested_function_locals_do_not_escape_into_outer_body(self):
        document = graph('def outer() Int {\ndef inner() Int {\nvar secret = 1\nreturn secret\n}\nreturn 0\n}')
        section = document.sections[0]
        read = next(n for n in section.nodes.values() if n.kind == 'local_var_read')
        returns = [n for n in section.nodes.values() if n.kind == 'return']
        connect_data(document, read.id, returns[-1].id, 'value', 0)
        with self.assertRaisesRegex(ProjectError, 'secret.*作用域'):
            validate(document)

    def test_local_read_cannot_escape_branch_through_expression_connection(self):
        document = graph('def f() Int {\nif true {\nvar secret = 1\nvar used = secret\n}\nreturn 0\n}')
        section = document.sections[0]
        read = next(n for n in section.nodes.values() if n.kind == 'local_var_read')
        ret = next(n for n in section.nodes.values() if n.kind == 'return')
        connect_data(document, read.id, ret.id, 'value', 0)
        with self.assertRaisesRegex(ProjectError, 'secret.*作用域'):
            validate(document)

    def test_local_write_cannot_escape_branch(self):
        document = graph('def f() None {\nif true {\nvar secret = 1\nsecret = 2\n}\n}')
        section = document.sections[0]
        setter = next(n for n in section.nodes.values() if n.kind == 'local_var_set')
        branch = next(n for n in section.nodes.values() if n.kind == 'if')
        connect_exec(document, branch.id, 'next', setter.id)
        with self.assertRaisesRegex(ProjectError, 'secret.*作用域'):
            validate(document)

    def test_bound_read_cannot_move_before_declaration(self):
        document = graph('def f() Int {\nvar value = 1\nreturn value\n}')
        section = document.sections[0]
        ret = next(n for n in section.nodes.values() if n.kind == 'return')
        connect_exec(document, section.id, 'body', ret.id)
        with self.assertRaisesRegex(ProjectError, 'value.*声明'):
            validate(document)

    def test_one_shared_read_is_checked_in_every_consumer_scope(self):
        document = graph('def f() Int {\nif true {\nvar secret = 1\nvar used = secret\n}\nreturn 0\n}')
        section = document.sections[0]
        read = next(n for n in section.nodes.values() if n.kind == 'local_var_read')
        ret = next(n for n in section.nodes.values() if n.kind == 'return')
        connect_data(document, read.id, ret.id, 'value', 0)
        with self.assertRaises(ProjectError):
            validate(document)

    def test_outer_variables_are_available_in_inner_blocks(self):
        validate(graph('var global_value = 0\ndef f() Int {\nvar value = 1\nwhile true {\nif true { value += global_value }\nbreak\n}\nreturn value\n}'))

    def test_parameter_reads_require_matching_function_parameter(self):
        for kind, expected in (('input', 'Input'), ('output', 'Output'), ('output_is_z', 'Output'), ('cycle', 'cycle')):
            with self.subTest(kind=kind):
                document = graph('def f() Int { return 0 }')
                section = document.sections[0]
                identity = add_node(document, section.id, kind, attach=False)
                ret = next(n for n in section.nodes.values() if n.kind == 'return')
                connect_data(document, identity, ret.id, 'value', 0)
                with self.assertRaisesRegex(ProjectError, expected):
                    validate(document)

    def test_typed_input_and_output_custom_parameter_names_are_supported(self):
        document = graph('def f(incoming: Input, outgoing: Output, cycle: Int) Int { return incoming.a + outgoing.b + cycle }')
        section = document.sections[0]
        for node in section.nodes.values():
            if node.kind == 'member':
                base = next(section.nodes[e.target] for e in section.edges if e.source == node.id and e.role == 'target')
                node.kind = 'input_read' if base.fields['name'] == 'incoming' else 'output_read'
        validate(document)

    def test_matching_type_does_not_authorize_a_different_parameter_name(self):
        document = graph('def f(incoming: Input) Int { return 0 }')
        section = document.sections[0]
        identity = add_node(document, section.id, 'input', attach=False)
        ret = next(n for n in section.nodes.values() if n.kind == 'return')
        connect_data(document, identity, ret.id, 'value', 0)
        with self.assertRaisesRegex(ProjectError, 'Input'):
            validate(document)

    def test_readonly_binding_cannot_be_assigned(self):
        for storage in ('let', 'const'):
            name = '#VALUE' if storage == 'const' else 'value'
            with self.subTest(storage=storage):
                with self.assertRaisesRegex(ProjectError, '不可变|只读'):
                    validate(graph(f'{storage} {name} = 1\ndef f() None {{ {name} = 2 }}'))

    def test_native_readonly_array_and_struct_contents_cannot_be_changed(self):
        for declaration, target in (('let values = [1, 2]', 'values[0]'), ('let packet = Packet {value: 1}', 'packet.value')):
            with self.subTest(target=target):
                with self.assertRaisesRegex(ProjectError, '不可变|只读'):
                    validate(graph(f'def f() None {{\n{declaration}\n{target} = 3\n}}'))

    def test_mutable_array_and_struct_contents_remain_writable(self):
        validate(graph('def f() None {\nvar values = [1, 2]\nvalues[0] = 3\nvar packet = Packet {value: 1}\npacket.value = 2\n}'))

    def test_assignment_rejects_literal_and_call_targets(self):
        for target in ('1', 'helper()'):
            with self.subTest(target=target):
                with self.assertRaisesRegex(ProjectError, '赋值目标.*可写'):
                    validate(graph(f'def f() None {{ {target} = 2 }}'))

    def test_identifier_member_and_index_assignment_targets_are_supported(self):
        validate(graph('def f($object: Packet, $items: Arr[Int]) None {\nunknown_host = 2\nobject.value = 2\nitems[0] = 2\n}'))

    def test_unknown_host_names_are_not_rejected(self):
        validate(graph('def f() Int { return unknown_host(another_host) + host_value }'))

    def test_compact_array_items_obey_local_lexical_scope(self):
        document = graph('def f() Arr[Int] {\nif true { var secret = 1 }\nreturn [secret]\n}')
        with self.assertRaisesRegex(ProjectError, 'secret.*作用域'):
            validate(document)

    def test_variable_choices_use_statement_position_and_block_scope(self):
        document = graph('var shared = 0\ndef f() Int {\nvar outer = 1\nif true {\nvar secret = 2\nvar used = secret\n}\nreturn outer\n}')
        section = next(s for s in document.sections if s.function)
        ids = {symbol.name: symbol.id for symbol in document.variables.values()}
        declaration = next(n for n in section.nodes.values() if n.fields.get('variable_id') == ids['outer'] and n.kind == 'var')
        ret = next(n for n in section.nodes.values() if n.kind == 'return')
        read = next(n for n in section.nodes.values() if n.kind == 'local_var_read' and n.fields.get('variable_id') == ids['secret'])
        self.assertEqual(available(document, section.id, declaration.id), {ids['shared']})
        self.assertEqual(available(document, section.id, ret.id), {ids['shared'], ids['outer']})
        self.assertEqual(available(document, section.id, read.id), {ids['shared'], ids['outer'], ids['secret']})

    def test_variable_choices_for_drafts_keep_function_candidates(self):
        document = graph('def f() None {\nif true { var secret = 1 }\n}')
        section = document.sections[0]
        draft = add_node(document, section.id, 'local_var_read', attach=False)
        ids = set(document.variables)
        self.assertEqual(available(document, section.id, draft), ids)
        self.assertEqual(available(document, section.id), ids)

    def test_variable_choices_hide_bindings_shadowed_in_inner_block(self):
        document = graph('def f() None {\nvar value = 1\nif true {\nvar value = 2\nvar used = 0\n}\n}')
        section = document.sections[0]
        declarations = [n for n in section.nodes.values() if n.kind == 'var' and n.fields.get('name') == 'value']
        used = next(n for n in section.nodes.values() if n.kind == 'var' and n.fields.get('name') == 'used')
        self.assertEqual(available(document, section.id, used.id), {declarations[1].fields['variable_id']})

    def test_variable_choices_hide_global_names_shadowed_by_parameters(self):
        document = graph('var value = 0\ndef f(value: Int) Int { return value }')
        section = next(s for s in document.sections if s.function)
        ret = next(n for n in section.nodes.values() if n.kind == 'return')
        self.assertEqual(available(document, section.id, ret.id), set())

    def test_interpolation_cannot_read_a_local_from_a_sibling_block(self):
        with self.assertRaisesRegex(ProjectError, 'secret.*作用域'):
            validate(graph('def f() Str {\nif true { var secret = 1 }\nreturn `value {secret + 1}`\n}'))


if __name__ == '__main__':
    unittest.main()
