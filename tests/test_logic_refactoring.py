import copy
from pathlib import Path
from game_fixture import GAME
import unittest

from tclevel.logic_graph import GraphNode, graph_to_program, program_to_graph
from tclevel.simplex_syntax import parse_simplex
from tclevel.simplex_printer import print_simplex
from tclevel.project import ProjectError
from tclevel import logic_refactoring as refactor


class LogicRefactoringTests(unittest.TestCase):
    def graph(self, source):
        result = parse_simplex(source)
        self.assertFalse(result.diagnostics)
        return program_to_graph(result.program)

    def source(self, graph):
        source = print_simplex(graph_to_program(graph))
        self.assertFalse(parse_simplex(source).diagnostics, source)
        return source

    def function(self, graph, name):
        return next(section for section in graph.sections if section.function == name)

    def param(self, section, name):
        return next(node for node in section.nodes.values() if node.kind == 'param' and node.fields['name'] == name)

    def assert_rejected_without_mutation(self, graph, operation):
        before = graph.dump_bytes()
        with self.assertRaises(ProjectError):
            operation()
        self.assertEqual(before, graph.dump_bytes())

    def test_function_rename_updates_recursion_calls_and_embedded_arrays(self):
        graph = self.graph('def foo(value: Int) Int {\nreturn foo(value)\n}\ndef run() None {\nvar a = foo(1)\nvar b = [foo(2)]\nvar text = "foo"\n}\n')
        section = self.function(graph, 'foo')
        ids = set(graph.node_ids())
        refactor.rename_function(graph, section.id, 'bar', 'U8')
        source = self.source(graph)
        self.assertIn('def bar(value: Int) U8', source)
        self.assertEqual(3, source.count('bar(') - 1)
        self.assertIn('"foo"', source)
        self.assertEqual(ids, set(graph.node_ids()))

    def test_function_rename_does_not_change_shadowed_call(self):
        graph = self.graph('def foo() Int { return 1 }\ndef run() None {\nvar foo = 0\nfoo()\n}\n')
        refactor.rename_function(graph, self.function(graph, 'foo').id, 'bar')
        self.assertIn('foo()', self.source(graph))

    def test_function_rename_rejects_capture_and_overload_atomically(self):
        graph = self.graph('def foo() Int { return 1 }\ndef run() None {\nvar bar = 0\nfoo()\n}\n')
        self.assert_rejected_without_mutation(graph, lambda: refactor.rename_function(graph, self.function(graph, 'foo').id, 'bar'))
        overloaded = self.graph('def foo(a: Int) Int { return a }\ndef foo(a: U8) U8 { return a }\n')
        self.assert_rejected_without_mutation(overloaded, lambda: refactor.rename_function(overloaded, self.function(overloaded, 'foo').id, 'bar'))

    def test_parameter_rename_respects_nested_shadowing_and_strings(self):
        graph = self.graph('def foo(value: Int) Int {\nvar before = value\nif true {\nvar value = 2\nvar inner = value\n}\nvar text = "value"\nreturn value\n}\n')
        section = self.function(graph, 'foo')
        refactor.update_parameter(graph, section.id, self.param(section, 'value').id, 'item', 'Int')
        source = self.source(graph)
        self.assertIn('var before = item', source)
        self.assertIn('var inner = value', source)
        self.assertIn('return item', source)
        self.assertIn('"value"', source)

    def test_parameter_rename_rejects_capture(self):
        graph = self.graph('def foo(value: Int) Int {\nvar item = 0\nreturn value\n}\n')
        section = self.function(graph, 'foo')
        self.assert_rejected_without_mutation(graph, lambda: refactor.update_parameter(graph, section.id, self.param(section, 'value').id, 'item', 'Int'))

    def test_reference_toggle_wraps_and_unwraps_call_argument(self):
        graph = self.graph('def foo(value: Int) None {}\ndef run() None {\nvar item = 0\nfoo(item)\n}\n')
        section = self.function(graph, 'foo'); parameter = self.param(section, 'value')
        refactor.update_parameter(graph, section.id, parameter.id, 'item', 'Int', reference=True)
        self.assertIn('foo($item)', self.source(graph))
        refactor.update_parameter(graph, section.id, parameter.id, 'item', 'Int', reference=False)
        self.assertFalse(parameter.fields.get('reference'))
        self.assertIn('foo(item)', self.source(graph))
        self.assertNotIn('foo($item)', self.source(graph))

    def test_reference_toggle_rejects_unwritable_argument(self):
        graph = self.graph('def foo(value: Int) None {}\ndef run() None { foo(1) }\n')
        section = self.function(graph, 'foo')
        self.assert_rejected_without_mutation(graph, lambda: refactor.update_parameter(graph, section.id, self.param(section, 'value').id, 'value', 'Int', reference=True))

    def test_add_and_remove_parameter_sync_calls_with_typed_defaults(self):
        graph = self.graph('def foo(value: Int) None {}\ndef run() None {\nfoo(1)\nvar a = [foo(2)]\n}\n')
        section = self.function(graph, 'foo')
        param_id = refactor.add_function_parameter(graph, section.id, 'flag', 'Bool')
        self.assertIn('foo(1, false)', self.source(graph))
        self.assertIn('[foo(2, false),]', self.source(graph))
        refactor.remove_function_parameter(graph, section.id, param_id)
        self.assertIn('foo(1)', self.source(graph))
        self.assertIn('[foo(2),]', self.source(graph))

    def test_parameter_removal_rejects_live_reads(self):
        graph = self.graph('def foo(value: Int) Int { return value }\n')
        section = self.function(graph, 'foo')
        self.assert_rejected_without_mutation(graph, lambda: refactor.remove_function_parameter(graph, section.id, self.param(section, 'value').id))

    def test_add_reference_parameter_to_existing_call_rejects_safely(self):
        graph = self.graph('def foo() None {}\ndef run() None { foo() }\n')
        section = self.function(graph, 'foo')
        self.assert_rejected_without_mutation(graph, lambda: refactor.add_function_parameter(graph, section.id, 'value', 'Int', reference=True))

    def test_type_rename_updates_declarations_constructors_annotations_and_symbols(self):
        graph = self.graph('type Packet Struct {\nPacket: Int,\nnext: Arr[Packet], // Packet must stay in comment\n}\ntype Alias Arr[Packet]\ndef foo(value: Packet) Packet {\nvar p = Packet {Packet: 0}\nvar a = [Packet {Packet: 1}]\nvar text = "Packet"\nreturn value\n}\n')
        ids = set(graph.node_ids())
        refactor.rename_type(graph, 'Packet', 'Message')
        source = self.source(graph)
        self.assertIn('type Message Struct', source)
        self.assertIn('next: Arr[Message]', source)
        self.assertIn('type Alias Arr[Message]', source)
        self.assertIn('value: Message) Message', source)
        self.assertIn('Message {Packet: 0}', source)
        self.assertIn('[Message {Packet: 1},]', source)
        self.assertIn('"Packet"', source)
        self.assertIn('// Packet must stay in comment', source)
        self.assertIn('Message', [symbol.type for symbol in graph.variables.values()])
        self.assertEqual(ids, set(graph.node_ids()))

    def test_type_rename_rejects_collisions(self):
        graph = self.graph('type Packet Int\ntype Other Int\n')
        for name in ['Other', 'Int', 'if', 'bad name']:
            self.assert_rejected_without_mutation(graph, lambda name=name: refactor.rename_type(graph, 'Packet', name))

    def test_draft_nodes_survive_refactoring(self):
        graph = self.graph('def foo() None {}\n')
        section = self.function(graph, 'foo')
        section.nodes['draft'] = GraphNode('draft', 'string', {'value': 'foo', 'custom': [1]}, 17, 18)
        before = copy.deepcopy(section.nodes['draft'])
        refactor.rename_function(graph, section.id, 'bar')
        self.assertEqual(before, section.nodes['draft'])

    def test_invalid_identifiers_and_parameter_collision_reject_atomically(self):
        graph = self.graph('def foo(a: Int, b: Int) None {}\n'); section = self.function(graph, 'foo')
        for name in ['b', 'if', 'bad name']:
            self.assert_rejected_without_mutation(graph, lambda name=name: refactor.update_parameter(graph, section.id, self.param(section, 'a').id, name, 'Int'))
        self.assert_rejected_without_mutation(graph, lambda: refactor.rename_function(graph, section.id, 'if'))

    def test_dot_return_type_can_change_without_rename(self):
        graph = self.graph('dot foo(value: Int) Int { return value }\n'); section = self.function(graph, 'foo')
        refactor.rename_function(graph, section.id, 'foo', 'U8')
        self.assertIn('dot foo(value: Int) U8', self.source(graph))

    def test_parenthesized_callee_is_renamed(self):
        graph = self.graph('def foo() None {}\ndef run() None { (foo)() }\n')
        refactor.rename_function(graph, self.function(graph, 'foo').id, 'bar')
        self.assertIn('(bar)()', self.source(graph))

    def test_shared_callee_and_noncall_read_rejects(self):
        graph = self.graph('def foo() Int { return 0 }\ndef run() None {\nvar p = foo\nfoo()\n}\n')
        section = self.function(graph, 'run')
        callee = next(edge for edge in section.edges if edge.role == 'callee')
        declaration = next(node for node in section.nodes.values() if node.kind == 'var')
        next(edge for edge in section.edges if edge.source == declaration.id).target = callee.target
        self.assert_rejected_without_mutation(graph, lambda: refactor.rename_function(graph, self.function(graph, 'foo').id, 'bar'))

    def test_opaque_parameter_references_reject_without_changing_source(self):
        graph = self.graph('def foo(value: Int) Str { return `value: {value}` }\n')
        section = self.function(graph, 'foo')
        self.assert_rejected_without_mutation(graph, lambda: refactor.update_parameter(graph, section.id, self.param(section, 'value').id, 'item', 'Int'))

    def test_add_parameter_rejects_unknown_default_type(self):
        graph = self.graph('def foo() None {}\ndef run() None { foo() }\n')
        self.assert_rejected_without_mutation(graph, lambda: refactor.add_function_parameter(graph, self.function(graph, 'foo').id, 'value', 'MissingType'))

    def test_type_rename_preserves_generic_parameter_namespace(self):
        graph = self.graph('type Packet Int\ndef identity(value: @Packet) @Packet { return value }\n')
        refactor.rename_type(graph, 'Packet', 'Message')
        self.assertIn('value: @Packet) @Packet', self.source(graph))

    def test_type_rename_rejects_duplicate_declarations(self):
        graph = self.graph('type Packet Int\ntype Packet U8\n')
        self.assert_rejected_without_mutation(graph, lambda: refactor.rename_type(graph, 'Packet', 'Message'))

    def test_parameter_type_change_rejects_incompatible_calls(self):
        graph = self.graph('def foo(value: Int) None {}\ndef run() None { foo(0) }\n')
        section = self.function(graph, 'foo')
        self.assert_rejected_without_mutation(graph, lambda: refactor.update_parameter(graph, section.id, self.param(section, 'value').id, 'value', 'Bool'))

    def test_reference_parameter_rejects_immutable_array_argument(self):
        graph = self.graph('def foo(value: Int) Int { return value }\ndef run() None {\nlet item = 0\nvar a = [foo(item)]\n}\n')
        section = self.function(graph, 'foo')
        self.assert_rejected_without_mutation(graph, lambda: refactor.update_parameter(graph, section.id, self.param(section, 'value').id, 'value', 'Int', reference=True))

    def test_renames_reject_names_that_reparse_as_different_expression_kinds(self):
        graph = self.graph('type Packet Struct {value: Int,}\ndef foo(value: Int) Int { return value + 1 }\nvar p = Packet {}\nfoo(0)\n')
        section = self.function(graph, 'foo')
        self.assert_rejected_without_mutation(graph, lambda: refactor.rename_function(graph, section.id, 'Foo'))
        self.assert_rejected_without_mutation(graph, lambda: refactor.update_parameter(graph, section.id, self.param(section, 'value').id, 'Value', 'Int'))
        self.assert_rejected_without_mutation(graph, lambda: refactor.rename_type(graph, 'Packet', 'packet'))

    def test_outer_parameter_rename_preserves_shadowing_nested_parameters(self):
        graph = self.graph('def outer(value: Int) Int {\ndef inner(value: Int) Int { return value }\nreturn inner(value)\n}\n')
        section = self.function(graph, 'outer')
        outer_parameter = section.nodes[next(link.target for link in section.root_links if link.role == 'param')]
        refactor.update_parameter(graph, section.id, outer_parameter.id, 'renamed', 'Int')
        source = self.source(graph)
        self.assertIn('def inner(value: Int) Int {\n        return value', source)
        self.assertIn('return inner(renamed)', source)

    def test_global_function_rename_preserves_shadowing_nested_functions(self):
        graph = self.graph('def foo(value: Int) Int { return value }\ndef outer(value: Int) Int {\ndef foo(value: Int) Int { return foo(value) }\nreturn foo(value)\n}\nvar result = foo(1)\n')
        refactor.rename_function(graph, self.function(graph, 'foo').id, 'bar')
        source = self.source(graph)
        self.assertIn('def foo(value: Int) Int {\n        return foo(value)', source)
        self.assertIn('return foo(value)', source)
        self.assertIn('var result = bar(1)', source)

    def test_outer_parameter_rename_updates_unshadowed_nested_capture(self):
        graph = self.graph('def outer(value: Int) Int {\ndef inner(item: Int) Int { return value + item }\nreturn inner(value)\n}\n')
        section = self.function(graph, 'outer')
        parameter = section.nodes[next(link.target for link in section.root_links if link.role == 'param')]
        refactor.update_parameter(graph, section.id, parameter.id, 'renamed', 'Int')
        self.assertIn('return renamed + item', self.source(graph))

    def test_parameter_removal_rejects_direct_entry_output_reference(self):
        from tclevel.logic_authoring import connect_data
        graph = self.graph('def foo(value: Int) Int { return 0 }\nvar result = foo(1)\n')
        section = self.function(graph, 'foo')
        parameter = self.param(section, 'value')
        return_node = next(node for node in section.nodes.values() if node.kind == 'return')
        connect_data(graph, parameter.id, return_node.id, 'value', 0)
        self.assert_rejected_without_mutation(graph, lambda: refactor.remove_function_parameter(graph, section.id, parameter.id))

    def test_nested_overload_fallback_rejects_ambiguous_global_rename(self):
        graph = self.graph('def foo(value: Int) Int { return value }\ndef outer(value: Int) Int {\ndef foo(value: Bool) Bool { return value }\nreturn foo(value)\n}\nvar result = outer(1)\n')
        self.assert_rejected_without_mutation(graph, lambda: refactor.rename_function(graph, self.function(graph, 'foo').id, 'bar'))

    def test_global_rename_preserves_hoisted_nested_function_reference(self):
        graph = self.graph('def foo(value: Int) Int { return value }\ndef outer(value: Int) Int {\nvar result = foo(value)\ndef foo(value: Int) Int { return value + 1 }\nreturn result\n}\nvar result = foo(1)\n')
        refactor.rename_function(graph, self.function(graph, 'foo').id, 'bar')
        source = self.source(graph)
        self.assertIn('var result = foo(value)', source)
        self.assertIn('var result = bar(1)', source)

    @unittest.skipUnless((GAME/'compile.dll').is_file(), 'original compiler unavailable')
    def test_nested_scope_refactors_compile_before_and_after(self):
        from tclevel.simplex import check_source
        sources = [
            'def outer(value: Int) Int {\ndef inner(value: Int) Int { return value + 1 }\nreturn inner(value)\n}\nvar result = outer(1)\n',
            'def foo(value: Int) Int { return value }\ndef outer(value: Int) Int {\nvar result = foo(value)\ndef foo(value: Int) Int { return value + 1 }\nreturn result\n}\nvar result = outer(1) + foo(2)\n',
        ]
        for index, source in enumerate(sources):
            graph = self.graph(source)
            before = check_source(self.source(graph), '', GAME, entry=False)
            self.assertEqual('ok', before.status, before.diagnostics)
            if index == 0:
                section = self.function(graph, 'outer')
                parameter = section.nodes[next(link.target for link in section.root_links if link.role == 'param')]
                refactor.update_parameter(graph, section.id, parameter.id, 'renamed', 'Int')
            else:
                refactor.rename_function(graph, self.function(graph, 'foo').id, 'bar')
            after = check_source(self.source(graph), '', GAME, entry=False)
            self.assertEqual('ok', after.status, after.diagnostics)

    @unittest.skipUnless((GAME/'compile.dll').is_file(), 'original compiler unavailable')
    def test_reference_signature_and_typed_defaults_compile_natively(self):
        from tclevel.simplex import check_source
        graph = self.graph('type Packet Struct {value: Int,}\ntype Alias Packet\ndef foo(value: Int) None {}\nvar item = 0\nfoo(item)\n')
        section = self.function(graph, 'foo')
        refactor.update_parameter(graph, section.id, self.param(section, 'value').id, 'data', 'Int', reference=True)
        refactor.rename_function(graph, section.id, 'bar')
        added = refactor.add_function_parameter(graph, section.id, 'flag', 'Bool')
        for name, type_name in [('packet', 'Alias'), ('values', 'Arr[U8]'), ('text', 'Str')]:
            refactor.add_function_parameter(graph, section.id, name, type_name)
        refactor.rename_type(graph, 'Packet', 'Message')
        result = check_source(self.source(graph), '', GAME, entry=False)
        self.assertEqual('ok', result.status, result.diagnostics)
        refactor.remove_function_parameter(graph, section.id, added)
        refactor.update_parameter(graph, section.id, self.param(section, 'data').id, 'data', 'Int', reference=False)
        result = check_source(self.source(graph), '', GAME, entry=False)
        self.assertEqual('ok', result.status, result.diagnostics)


if __name__ == '__main__':
    unittest.main()
