"""Native source contracts for convenience workflows; generated code is never run."""
import importlib
import importlib.util
from pathlib import Path
from game_fixture import GAME
import unittest

from tclevel.logic_authoring import add_node, child, connect_data, _body, _sequence
from tclevel.logic_graph import program_to_graph, graph_to_program
from tclevel.project import ProjectError
from tclevel.simplex_printer import print_simplex
from tclevel.simplex_syntax import parse_simplex


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('tclevel.logic_workflows'),
                             'native workflow helpers have not been implemented')
        self.workflow = importlib.import_module('tclevel.logic_workflows')

    def graph(self, source='def run() TestResult { return pass }\n'):
        parsed = parse_simplex(source)
        self.assertEqual([], parsed.diagnostics)
        return program_to_graph(parsed.program)

    def section(self, graph, name='run'):
        return next(s for s in graph.sections if s.function == name)

    def source(self, graph):
        source = print_simplex(graph_to_program(graph))
        parsed = parse_simplex(source)
        self.assertEqual([], parsed.diagnostics)
        self.assertEqual(source, print_simplex(parsed.program))
        return source

    def test_length_is_a_native_dot_call_and_can_feed_an_assignment(self):
        graph = self.graph('def run() None { var values = [0]\nvar n = 0 }\n')
        section = self.section(graph)
        length = self.workflow.create_workflow(graph, section.id, 'array_length')
        target = next(n.id for n in section.nodes.values() if n.kind == 'var' and n.fields['name'] == 'n')
        connect_data(graph, length, target, 'value', 0)
        self.assertIn('var n = values.len()', self.source(graph))
    def test_delete_loop_including_body_that_reads_counter_preserves_shared_input(self):
        from tclevel.logic_authoring import connect_exec,delete_nodes
        from tclevel.logic_validation import validate_semantics
        graph=self.graph();section=self.section(graph)
        loop=self.workflow.create_workflow(graph,section.id,'count_loop',attach=True)
        declaration=add_node(graph,section.id,'var',attach=False)
        counter=section.nodes[loop].fields['count_loop']['initializer_id']
        connect_data(graph,counter,declaration,'value',0);connect_exec(graph,loop,'body',declaration)
        delete_nodes(graph,[loop]);validate_semantics(graph)
        self.assertNotIn(loop,section.nodes);self.assertNotIn(declaration,section.nodes)
        self.assertNotIn('index',self.source(graph))

    def test_writes_and_method_call_lower_to_native_assignments_and_call(self):
        graph = self.graph('def run() None {}\n')
        section = self.section(graph)
        for key in ('array_set', 'field_set', 'method_call'):
            self.workflow.create_workflow(graph, section.id, key, attach=True)
        source = self.source(graph)
        for fragment in ('values[0] = 0', 'value.field = 0', 'value.custom_method()'):
            self.assertIn(fragment, source)

    def test_assert_failure_is_inside_negated_condition_and_before_success_return(self):
        graph = self.graph()
        section = self.section(graph)
        assertion = self.workflow.create_workflow(graph, section.id, 'assert', attach=True)
        condition = child(section, assertion, 'condition')
        self.assertEqual(('unary', '!'), (condition.kind, condition.fields['op']))
        body = child(section, assertion, 'then')
        failure = _sequence(section, body.id)
        self.assertEqual(['expression_statement', 'return'], [section.nodes[n].kind for n in failure])
        source = self.source(graph)
        self.assertIn('if !true {\n        set_error("message")\n        return fail\n    }\n    return pass', source)

    def test_assert_rejects_non_test_result_function_without_creating_nodes(self):
        graph = self.graph('def run() None {}\n')
        before = graph.dump_bytes()
        with self.assertRaises(ProjectError):
            self.workflow.create_workflow(graph, self.section(graph).id, 'assert')
        self.assertEqual(before, graph.dump_bytes())

    def test_count_loop_stays_draft_until_attached_and_increments_before_continue(self):
        graph = self.graph()
        section = self.section(graph)
        before = self.source(graph)
        loop = self.workflow.create_workflow(graph, section.id, 'count_loop')
        self.assertEqual(before, self.source(graph))
        body = _body(section)
        self.assertTrue(self.workflow.attach_counted_loop(graph, loop, body.id, 0))
        loop_body = child(section, loop, 'body')
        continuation = add_node(graph, section.id, 'continue', attach=False)
        # Integration must insert user statements after the protected first increment.
        from tclevel.logic_authoring import _set_sequence
        _set_sequence(section, loop_body.id, _sequence(section, loop_body.id) + [continuation])
        source = self.source(graph)
        self.assertIn('var index = -1\n    while index + 1 < 4 {\n        index = index + 1\n        continue', source)
        self.assertNotIn('for ', source)

    def test_count_loop_move_relocates_initializer_with_it_and_does_not_duplicate(self):
        graph = self.graph('def run() TestResult { if true {}\nreturn pass }\n')
        section = self.section(graph)
        branch = next(n.id for n in section.nodes.values() if n.kind == 'if')
        loop = self.workflow.create_workflow(graph, section.id, 'count_loop', attach=True)
        self.workflow.attach_counted_loop(graph, loop, child(section, branch, 'then').id, 0)
        source = self.source(graph)
        self.assertEqual(1, source.count('var index ='))
        self.assertIn('if true {\n        var index = -1\n        while index + 1 < 4', source)
        self.workflow.attach_counted_loop(graph, loop, _body(section).id, 0)
        self.assertEqual(1, self.source(graph).count('var index ='))

    def test_count_loop_configuration_changes_all_bounds_and_rejects_unsafe_values(self):
        graph = self.graph()
        section = self.section(graph)
        loop = self.workflow.create_workflow(graph, section.id, 'count_loop', attach=True)
        self.workflow.configure_counted_loop(graph, loop, start=2, end=9, step=3)
        source = self.source(graph)
        self.assertIn('var index = -1', source)
        self.assertIn('while index + 3 < 9', source)
        self.assertIn('index = index + 3', source)
        for start, end, step in [(0, 4, 0), (0, 4, -1), (True, 4, 1), (-(1 << 63), 0, 1), (0, (1 << 63) - 1, 3)]:
            before = graph.dump_bytes()
            with self.assertRaises(ProjectError):
                self.workflow.configure_counted_loop(graph, loop, start=start, end=end, step=step)
            self.assertEqual(before, graph.dump_bytes())

    def test_count_loop_drafts_reserve_distinct_counter_names(self):
        graph = self.graph('def run() None { var index = 0 }\n')
        section = self.section(graph)
        first = self.workflow.create_workflow(graph, section.id, 'count_loop', attach=True)
        second = self.workflow.create_workflow(graph, section.id, 'count_loop', attach=True)
        self.assertNotEqual(section.nodes[first].fields['count_loop']['index'], section.nodes[second].fields['count_loop']['index'])
        self.assertIn('var index2 = -1', self.source(graph))
        self.assertIn('var index3 = -1', self.source(graph))

    def test_counter_can_be_read_immediately_through_variable_binding(self):
        from tclevel.logic_authoring import bind_variable_node, _set_sequence
        graph = self.graph('def run() None {}\n')
        section = self.section(graph)
        loop = self.workflow.create_workflow(graph, section.id, 'count_loop', attach=True)
        counters = [symbol for symbol in graph.variables.values() if symbol.name == 'index']
        self.assertEqual(1, len(counters), 'count creation must expose its counter for body reads')
        read = add_node(graph, section.id, 'local_var_read', attach=False)
        bind_variable_node(graph, read, counters[0].id)
        declaration = add_node(graph, section.id, 'var', attach=False)
        connect_data(graph, read, declaration, 'value', 0)
        body = child(section, loop, 'body')
        _set_sequence(section, body.id, _sequence(section, body.id) + [declaration])
        self.assertIn('index = index + 1\n        var value = index', self.source(graph))

    def test_count_loop_disconnect_detaches_initializer_and_reconnect_restores_it(self):
        graph = self.graph()
        section = self.section(graph)
        before = self.source(graph)
        loop = self.workflow.create_workflow(graph, section.id, 'count_loop', attach=True)
        self.assertTrue(self.workflow.detach_counted_loop(graph, loop))
        self.assertEqual(before, self.source(graph))
        self.assertIn(loop, section.nodes)
        self.workflow.attach_counted_loop(graph, loop, _body(section).id, 0)
        self.assertEqual(1, self.source(graph).count('var index ='))

    def test_count_loop_can_move_after_existing_statement_without_position_drift(self):
        graph = self.graph('def run() None { var before = 0\nvar after = 0 }\n')
        section = self.section(graph)
        loop = self.workflow.create_workflow(graph, section.id, 'count_loop', attach=True)
        body = _body(section)
        self.workflow.attach_counted_loop(graph, loop, body.id, 0)
        # [initializer, loop, before, after] -> [before, initializer, loop, after]
        self.workflow.attach_counted_loop(graph, loop, body.id, 3)
        source = self.source(graph)
        self.assertLess(source.index('var before'), source.index('var index'))
        self.assertLess(source.index('while index'), source.index('var after'))

    def test_execution_connection_keeps_increment_before_continue_and_moves_initializer(self):
        from tclevel.logic_authoring import connect_exec, disconnect_connection, ConnectionRef
        graph = self.graph('def run() None { if true {} }\n')
        section = self.section(graph)
        branch = next(n.id for n in section.nodes.values() if n.kind == 'if')
        loop = self.workflow.create_workflow(graph, section.id, 'count_loop')
        connect_exec(graph, branch, 'then', loop)
        continuation = add_node(graph, section.id, 'continue', attach=False)
        connect_exec(graph, loop, 'body', continuation)
        source = self.source(graph)
        self.assertIn('var index = -1\n        while index + 1 < 4 {\n            index = index + 1\n            continue', source)
        block = child(section, branch, 'then')
        disconnect_connection(graph, ConnectionRef('sequence', section.id, target_id=loop, block_id=block.id))
        source = self.source(graph)
        self.assertNotIn('var index', source)
        self.assertNotIn('while', source)

    def test_unified_count_loop_draft_attach_configure_save_and_undo(self):
        import tempfile
        from tclevel.project import Project
        from tclevel.workspace import Workspace
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create_blank(Path(directory) / 'p')
            project.write_file('main', 'test.si', b'def run() None {}\n')
            level = Workspace(project).document('main')
            logic = level.unified_logic
            section = self.section(logic.graph)
            created = []
            logic.apply_graph_edit('draft', lambda g: created.append(self.workflow.create_workflow(g, section.id, 'count_loop')))
            loop = created[0]
            self.assertNotIn('while', logic.source_text)
            logic.apply_graph_edit('attach', lambda g: self.workflow.attach_counted_loop(g, loop, _body(self.section(g)).id, 0))
            logic.apply_graph_edit('configure', lambda g: self.workflow.configure_counted_loop(g, loop, start=2, end=8, step=2))
            self.assertIn('while index + 2 < 8', logic.source_text)
            self.assertTrue(logic.undo())
            self.assertIn('while index + 1 < 4', logic.source_text)
            self.assertTrue(logic.redo())
            level.save()
            reopened = Workspace(project).document('main').unified_logic
            self.assertIn(loop, reopened.graph.all_nodes())
            self.assertEqual(2, reopened.graph.all_nodes()[loop].fields['count_loop']['step'])

    def test_duplicate_count_loop_owns_new_initializer_increment_and_counter(self):
        from tclevel.logic_authoring import duplicate_nodes
        from tclevel.logic_validation import validate_semantics
        graph = self.graph('def run() None {}\nrun()\n')
        section = self.section(graph)
        loop = self.workflow.create_workflow(graph, section.id, 'count_loop', attach=True)
        copied = duplicate_nodes(graph, [loop])[0]
        original = section.nodes[loop].fields['count_loop']
        metadata = section.nodes[copied].fields['count_loop']
        for key in ('initializer_id', 'increment_id', 'counter_symbol_id'):
            self.assertNotEqual(original[key], metadata[key])
        for key in ('initializer_id', 'increment_id'):
            self.assertEqual(copied, section.nodes[metadata[key]].fields['workflow_owner'])
        self.workflow.configure_counted_loop(graph, copied, start=3, end=8, step=2)
        source = self.source(graph)
        self.assertIn('var index_copy = 1', source)
        self.assertIn('while index_copy + 2 < 8', source)
        self.assertIn('while index + 1 < 4', source)
        self.assertEqual(metadata['index'], graph.variables[metadata['counter_symbol_id']].name)
        validate_semantics(graph)

    def test_paste_captured_loop_after_original_deletion_remaps_all_owned_nodes(self):
        import copy
        from tclevel.logic_authoring import paste_nodes, delete_nodes
        from tclevel.logic_validation import validate_semantics
        graph = self.graph('def run() None {}\nrun()\n')
        section = self.section(graph)
        loop = self.workflow.create_workflow(graph, section.id, 'count_loop', attach=True)
        snapshot = copy.deepcopy(graph)
        old_ids = set(graph.node_ids())
        delete_nodes(graph, [loop])
        pasted = paste_nodes(graph, snapshot, [loop])[0]
        metadata = section.nodes[pasted].fields['count_loop']
        for key in ('initializer_id', 'increment_id'):
            self.assertNotIn(metadata[key], old_ids)
            self.assertIn(metadata[key], section.nodes)
            self.assertEqual(pasted, section.nodes[metadata[key]].fields['workflow_owner'])
        self.assertIn('var index_copy = -1', self.source(graph))
        validate_semantics(graph)

    def test_paste_counter_name_collision_updates_loop_metadata_and_bound_reads(self):
        import copy
        from tclevel.logic_authoring import duplicate_nodes, paste_nodes
        from tclevel.logic_validation import validate_semantics
        graph = self.graph('def run() None {}\nrun()\n')
        section = self.section(graph)
        loop = self.workflow.create_workflow(graph, section.id, 'count_loop', attach=True)
        snapshot = copy.deepcopy(graph)
        duplicate_nodes(graph, [loop])
        pasted = paste_nodes(graph, snapshot, [loop])[0]
        metadata = section.nodes[pasted].fields['count_loop']
        self.assertEqual('index_copy2', metadata['index'])
        source = self.source(graph)
        self.assertIn('var index_copy2 = -1', source)
        self.assertIn('while index_copy2 + 1 < 4', source)
        self.assertIn('index_copy2 = index_copy2 + 1', source)
        validate_semantics(graph)
        if (GAME/'compile.dll').is_file():
            from tclevel.simplex import check_source
            result = check_source(source, '', GAME, entry=False)
            self.assertEqual('ok', result.status, result.diagnostics)

    def test_duplicate_and_paste_unattached_loops_remain_drafts(self):
        import copy
        from tclevel.logic_authoring import duplicate_nodes, paste_nodes
        graph = self.graph('def run() None {}\n')
        section = self.section(graph)
        before = self.source(graph)
        loop = self.workflow.create_workflow(graph, section.id, 'count_loop')
        snapshot = copy.deepcopy(graph)
        copied = duplicate_nodes(graph, [loop])[0]
        pasted = paste_nodes(graph, snapshot, [loop])[0]
        self.assertEqual(before, self.source(graph))
        for node_id in (copied, pasted):
            metadata = section.nodes[node_id].fields['count_loop']
            self.assertIn(metadata['initializer_id'], section.nodes)
            self.assertEqual(node_id, section.nodes[metadata['initializer_id']].fields['workflow_owner'])

    def test_duplicate_outer_loop_remaps_nested_loop_ownership(self):
        from tclevel.logic_authoring import duplicate_nodes, connect_exec
        from tclevel.logic_validation import validate_semantics
        graph = self.graph('def run() None {}\n')
        section = self.section(graph)
        outer = self.workflow.create_workflow(graph, section.id, 'count_loop', attach=True)
        inner = self.workflow.create_workflow(graph, section.id, 'count_loop')
        connect_exec(graph, outer, 'body', inner)
        copied = duplicate_nodes(graph, [outer])[0]
        copied_body = child(section, copied, 'body')
        copied_inner = next(nid for nid in _sequence(section, copied_body.id) if section.nodes[nid].fields.get('count_loop'))
        for loop in (copied, copied_inner):
            metadata = section.nodes[loop].fields['count_loop']
            self.assertEqual(loop, section.nodes[metadata['initializer_id']].fields['workflow_owner'])
            self.assertEqual(loop, section.nodes[metadata['increment_id']].fields['workflow_owner'])
            self.assertEqual(metadata['index'], graph.variables[metadata['counter_symbol_id']].name)
        self.assertNotEqual(inner, copied_inner)
        self.assertIn('var index2_copy = -1', self.source(graph))
        validate_semantics(graph)

    @unittest.skipUnless((GAME/'compile.dll').is_file(), 'original compiler unavailable')
    def test_every_workflow_compiles_with_original_compiler(self):
        from tclevel.simplex import check_source
        graph = self.graph('type TestResult Enum[pass, win, fail]\ntype Item Struct {field: Int,}\ndef set_error(message: Str) None {}\ndot custom_method(value: Item) None {}\ndef run() TestResult {\nvar values = [0]\nvar value = Item {}\nvar n = 0\nreturn pass\n}\nrun()\n')
        section = self.section(graph)
        length = self.workflow.create_workflow(graph, section.id, 'array_length')
        target = next(n.id for n in section.nodes.values() if n.kind == 'var' and n.fields['name'] == 'n')
        connect_data(graph, length, target, 'value', 0)
        for key in ('array_set', 'field_set', 'method_call', 'assert', 'count_loop'):
            self.workflow.create_workflow(graph, section.id, key, attach=True)
        result = check_source(self.source(graph), '', GAME, entry=False)
        self.assertEqual('ok', result.status, result.diagnostics)


if __name__ == '__main__':
    unittest.main()
