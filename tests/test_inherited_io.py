"""Inherited ports must agree in authoring, compiler checks and exports."""
import copy
import importlib.util
from pathlib import Path
import tempfile
from game_fixture import GAME
import unittest

from tclevel.codec import CircuitData, Component, decode_circuit, encode_circuit
from tclevel.host_context import describe_io
from tclevel.metadata import MetaDocument
from tclevel.project import Project
from tclevel.workspace import Workspace


class InheritedIOTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Project.create_blank(Path(self.tmp.name) / 'project')
        for name in ('source', 'middle', 'lesson', 'other'):
            self.project.create_level(name, name)
        self.ports = CircuitData(components=[
            Component(62, permanent_id=101, word_size=32, is_immutable=True),
            Component(70, permanent_id=102, word_size=32, is_immutable=True),
        ])
        self.write_circuit('source', self.ports)
        self.link('source', 'lesson')

    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('tclevel.inherited_io'),
                             'The shared inherited I/O resolver is missing.')
        from tclevel import inherited_io
        return inherited_io

    def write_circuit(self, name, circuit):
        self.project.write_file(name, 'circuit.data', encode_circuit(circuit))

    def link(self, source, *targets):
        meta = MetaDocument.parse(self.project.read_file(source, 'meta.txt').decode())
        meta.set('copy_solution_to_level', list(targets))
        self.project.write_file(source, 'meta.txt', meta.render().encode())

    def resolve(self, name='lesson', **kwargs):
        return self.module().resolve_io(self.project, name, **kwargs)

    def test_empty_child_inherits_default_blank_label_ports(self):
        result = self.resolve()
        io = describe_io(result.circuit)
        self.assertEqual([(p.name, p.width) for p in io.inputs], [('input', 32)])
        self.assertEqual([(p.name, p.width, p.extras) for p in io.outputs],
                         [('output', 32, ('is_z', 'enabled'))])
        self.assertEqual(result.inherited_ids, (101, 102))
        self.assertIn('source', result.sources)

    def test_multilevel_inheritance(self):
        self.link('source', 'middle')
        self.link('middle', 'lesson')
        self.assertEqual(self.resolve().inherited_ids, (101, 102))

    def test_current_component_id_overrides_parent(self):
        local = CircuitData(components=[Component(62, permanent_id=101,
                                                  word_size=16, user_label='local')])
        self.write_circuit('lesson', local)
        result = self.resolve()
        self.assertEqual([(p.name, p.width) for p in describe_io(result.circuit).inputs],
                         [('local', 16)])
        self.assertEqual(result.inherited_ids, (102,))

    def test_non_port_with_same_id_can_remove_inherited_port(self):
        self.write_circuit('lesson', CircuitData(components=[Component(1, permanent_id=101)]))
        io = describe_io(self.resolve().circuit)
        self.assertEqual(io.inputs, [])
        self.assertEqual(len(io.outputs), 1)

    def test_only_ports_are_inferred_and_no_original_is_mutated(self):
        parent = copy.deepcopy(self.ports)
        parent.components.append(Component(118, permanent_id=103, user_label='RAM'))
        self.write_circuit('source', parent)
        local = CircuitData(components=[Component(1, permanent_id=300)])
        self.write_circuit('lesson', local)
        before = self.project.read_file('lesson', 'circuit.data')
        result = self.resolve(circuit=local)
        self.assertEqual({c.permanent_id for c in result.circuit.components}, {101, 102, 300})
        self.assertEqual(self.project.read_file('lesson', 'circuit.data'), before)
        self.assertEqual(len(local.components), 1)

    def test_consistent_multiple_sources_are_allowed(self):
        self.write_circuit('other', self.ports)
        self.link('other', 'lesson')
        self.assertEqual(self.resolve().inherited_ids, (101, 102))

    def test_multiple_sources_with_incompatible_widths_are_rejected(self):
        other = copy.deepcopy(self.ports)
        other.components[0].word_size = 8
        self.write_circuit('other', other)
        self.link('other', 'lesson')
        with self.assertRaisesRegex(ValueError, 'source.*other|other.*source'):
            self.resolve()

    def test_current_override_can_make_multiple_sources_compatible(self):
        other = copy.deepcopy(self.ports)
        other.components[0].word_size = 8
        self.write_circuit('other', other)
        self.link('other', 'lesson')
        self.write_circuit('lesson', CircuitData(components=[
            Component(62, permanent_id=101, word_size=16)]))
        self.assertEqual(describe_io(self.resolve().circuit).inputs[0].width, 16)

    def test_explicit_input_interface_replaces_parent_even_with_new_ids(self):
        self.write_circuit('lesson', CircuitData(components=[
            Component(62, permanent_id=999, word_size=32)]))
        io = describe_io(self.resolve().circuit)
        self.assertEqual([p.component_id for p in io.inputs], [999])
        self.assertEqual([p.component_id for p in io.outputs], [102])

    def test_duplicates_within_current_interface_are_still_errors(self):
        self.write_circuit('lesson', CircuitData(components=[
            Component(62, permanent_id=999, word_size=32),
            Component(62, permanent_id=998, word_size=32)]))
        with self.assertRaisesRegex(ValueError, '重复|冲突'):
            self.resolve()

    def test_cycle_is_a_clear_diagnostic(self):
        self.link('lesson', 'source')
        with self.assertRaisesRegex(ValueError, '循环|成环'):
            self.resolve()

    def test_broken_source_circuit_is_not_treated_as_an_empty_interface(self):
        self.project.write_file('source', 'circuit.data', b'broken')
        with self.assertRaisesRegex(ValueError, 'source'):
            self.resolve()

    def test_unsaved_parent_circuit_and_metadata_are_used(self):
        workspace = Workspace(self.project)
        parent = workspace.document('source')
        parent.circuit.update(101, word_size=16)
        self.assertEqual(describe_io(self.resolve(workspace=workspace).circuit).inputs[0].width, 16)
        parent.set_metadata('copy_solution_to_level', ['middle'])
        self.assertEqual(describe_io(self.resolve(workspace=workspace).circuit).inputs, [])

    def test_snapshot_resolution_uses_snapshot_instead_of_disk(self):
        files = {(p.id, 'meta.txt'): self.project.read_file(p.id, 'meta.txt')
                 for p in self.project.levels()}
        for p in self.project.levels():
            path = self.project.file_path(p.id, 'circuit.data')
            if path.is_file():
                files[p.id, 'circuit.data'] = path.read_bytes()
        self.write_circuit('source', CircuitData())
        self.assertEqual(self.resolve(files=files).inherited_ids, (101, 102))

    def test_unrelated_empty_level_remains_valid(self):
        self.assertEqual(describe_io(self.resolve('other').circuit).inputs, [])

    def test_real_script_compiles_via_public_project_entry(self):
        self.module()
        from tclevel.simplex import check_script
        script = Path(__import__('os').environ.get('TC_TEST_CHAPTER_SCRIPT','missing-chapter.si'))
        game = GAME
        if not script.is_file() or not (game / 'compile.dll').is_file():
            self.skipTest('Local stock compiler and chapter script unavailable')
        result = check_script(self.project, 'lesson', script.read_text(encoding='utf-8'), game)
        self.assertEqual(result.status, 'ok', result)

    def test_export_materializes_inferred_ports_without_mutating_project(self):
        self.module()
        from tclevel.blueprint.export import capture_export_snapshot, prepare_export_snapshot
        workspace = Workspace(self.project)
        before = self.project.read_file('lesson', 'circuit.data')
        plan = prepare_export_snapshot(capture_export_snapshot(workspace), None, allow_unchecked=True)
        io = describe_io(decode_circuit(plan.overrides['lesson', 'circuit.data']))
        self.assertEqual(io.inputs[0].name, 'input')
        self.assertEqual(io.outputs[0].extras, ('is_z', 'enabled'))
        self.assertEqual(self.project.read_file('lesson', 'circuit.data'), before)

    def test_export_rejects_conflicting_inheritance(self):
        self.module()
        from tclevel.blueprint.export import capture_export_snapshot, prepare_export_snapshot
        other = copy.deepcopy(self.ports)
        other.components[0].word_size = 8
        self.write_circuit('other', other)
        self.link('other', 'lesson')
        with self.assertRaisesRegex(ValueError, 'source.*other|other.*source'):
            prepare_export_snapshot(capture_export_snapshot(Workspace(self.project)), None, True)

    def test_unified_blueprint_lists_inherited_fields_and_invalidates_checks(self):
        from PySide6.QtWidgets import QApplication
        from tclevel.ui.logic_page import LogicPage
        self.app = QApplication.instance() or QApplication([])
        workspace = Workspace(self.project)
        level = workspace.document('lesson')
        level.text_document('test.si').set_text(
            'def get_input(cycle: Int) Input { return Input {input: U32 0} }\n'
            'def check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n')
        page = LogicPage()
        self.addCleanup(page.close)
        page.load_document(level, workspace)
        self.assertIn('input', page.canvas.host_field_names('input_read'))
        self.assertIn('output_enabled', page.canvas.host_field_names('output_read'))
        before = page.current_check_fingerprint()
        workspace.document('source').circuit.update(101, word_size=16)
        self.assertNotEqual(before, page.current_check_fingerprint())

    def test_legacy_blueprint_context_uses_unsaved_inherited_ports(self):
        workspace = Workspace(self.project)
        workspace.document('source').circuit.update(101, word_size=16)
        context = workspace.document('lesson').logic.context()
        self.assertEqual(context.field(101, 'in').width, 16)

    def test_export_wraps_bad_inheritance_metadata_as_a_project_error(self):
        self.module()
        from tclevel.blueprint.export import capture_export_snapshot, prepare_export_snapshot, BlueprintExportError
        self.project.write_file('source', 'meta.txt', b'copy_solution_to_level = "lesson"\n')
        with self.assertRaises(BlueprintExportError):
            prepare_export_snapshot(capture_export_snapshot(Workspace(self.project)), None, True)

    def test_additional_script_check_rejects_result_after_parent_port_change(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from tclevel.ui.script_editor import ScriptEditor
        from tclevel.simplex import CheckResult
        self.app = QApplication.instance() or QApplication([])
        workspace = Workspace(self.project)
        editor = ScriptEditor()
        self.addCleanup(editor.close)
        editor.load_document(workspace.document('lesson'))
        editor.create_script('extra.si')
        with patch('tclevel.ui.script_editor.QThreadPool'):
            editor.check()
        job = next(iter(editor.jobs.values()))
        workspace.document('source').circuit.update(101, word_size=16)
        editor.check_finished(job.token, CheckResult('ok'))
        self.assertIn('重新检查', editor.check_status.text())

    def test_unrelated_opaque_circuit_is_preserved_by_export(self):
        from tclevel.blueprint.export import capture_export_snapshot, prepare_export_snapshot
        self.project.write_file('other', 'circuit.data', b'opaque-future-format')
        plan = prepare_export_snapshot(capture_export_snapshot(Workspace(self.project)), None, True)
        self.assertEqual(plan.overrides['other', 'circuit.data'], b'opaque-future-format')

    def test_stock_campaign_symphony_alu_transition_resolves_and_exports(self):
        from tclevel.blueprint.export import BlueprintExportSnapshot, prepare_export_snapshot
        source = (GAME/'campaign')
        if not (source / 'symphony_alu' / 'circuit.data').is_file():
            self.skipTest('Local stock campaign unavailable')
        project = Project.create(source, Path(self.tmp.name) / 'stock')
        expected = describe_io(decode_circuit(project.read_file('symphony_alu', 'circuit.data')))
        actual = describe_io(self.module().resolve_io(project, 'symphony_alu').circuit)
        self.assertEqual(actual, expected)
        files = {(p.id, f.relative_to(p.path).as_posix()): f.read_bytes()
                 for p in project.levels() for f in p.path.rglob('*') if f.is_file()}
        prepare_export_snapshot(BlueprintExportSnapshot(project, files, {}, 'stock'), None, True)

    def test_unchanged_metadata_is_cached_but_disk_changes_invalidate_it(self):
        from unittest.mock import patch
        module = self.module()
        self.resolve()
        with patch.object(module.MetaDocument, 'parse', wraps=module.MetaDocument.parse) as parse:
            self.resolve()
            self.resolve()
            self.assertEqual(parse.call_count, 0)
        self.link('source', 'middle')
        self.assertEqual(describe_io(self.resolve().circuit).inputs, [])


if __name__ == '__main__':
    unittest.main()
