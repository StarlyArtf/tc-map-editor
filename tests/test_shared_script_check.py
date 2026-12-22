"""Stock lessons can use a shared test.si and optional simulation callbacks."""
from pathlib import Path
import tempfile
from game_fixture import GAME
import unittest
from unittest.mock import patch

from tclevel.codec import CircuitData, Component, encode_circuit
from tclevel.metadata import MetaDocument
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.simplex import build_context, check_source, check_script

SOURCE = ('def get_input(cycle: Int) Input { return Input {input: U32 0} }\n'
          'def check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n')


@unittest.skipUnless((GAME / 'compile.dll').is_file(), 'Stock compiler unavailable')
class SharedScriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Project.create_blank(Path(self.tmp.name) / 'project')
        self.project.create_level('lesson', 'Lesson')
        self.board = CircuitData(components=[Component(62, permanent_id=1, word_size=32),
                                              Component(70, permanent_id=2, word_size=32)])
        self.project.write_file('lesson', 'circuit.data', encode_circuit(self.board))
        meta = MetaDocument.parse(self.project.read_file('lesson', 'meta.txt').decode())
        meta.set('shared_data_folder', 'shared')
        self.project.write_file('lesson', 'meta.txt', meta.render().encode())
        # Shared folders in the stock campaign need not be levels with meta.txt.
        self.shared = self.project.campaign / 'shared'
        self.shared.mkdir()
        (self.shared / 'test.si').write_text(SOURCE, encoding='utf-8')
        local = self.project.file_path('lesson', 'test.si')
        if local.exists():
            local.unlink()

    def test_empty_local_script_does_not_invent_get_input(self):
        result = check_source('', build_context(self.board), GAME)
        self.assertEqual(result.status, 'ok', result)

    def test_only_check_output_is_a_valid_native_entry(self):
        source = 'def check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n'
        self.assertEqual(check_source(source, build_context(self.board), GAME).status, 'ok')

    def test_callback_names_in_comments_do_not_create_entry_calls(self):
        source = '// def get_input(cycle: Int) Input\n// def get_input_switched() Int\n'
        self.assertEqual(check_source(source, build_context(self.board), GAME).status, 'ok')

    def test_public_check_uses_shared_script_and_detects_its_errors(self):
        (self.shared / 'test.si').write_text(SOURCE.replace('U32 0', 'missing_shared_value'), encoding='utf-8')
        result = check_script(self.project, 'lesson', '', GAME)
        self.assertEqual(result.status, 'compile_error', result)
        self.assertTrue(any('missing_shared_value' in d.message for d in result.diagnostics), result)

    def test_existing_empty_local_file_overrides_shared_script(self):
        self.project.write_file('lesson', 'test.si', b'')
        (self.shared / 'test.si').write_text('not valid simplex', encoding='utf-8')
        self.assertEqual(check_script(self.project, 'lesson', '', GAME).status, 'ok')

    def test_shared_script_is_part_of_export_snapshot_without_local_materialization(self):
        from tclevel.blueprint.export import capture_export_snapshot, prepare_export_snapshot
        workspace = Workspace(self.project)
        workspace.document('lesson').unified_logic
        snapshot = capture_export_snapshot(workspace)
        self.assertEqual(snapshot.files.get(('shared', 'test.si')), (self.shared / 'test.si').read_bytes())
        (self.shared / 'test.si').write_text('not valid simplex', encoding='utf-8')
        plan = prepare_export_snapshot(snapshot, GAME)
        self.assertNotIn(('lesson', 'test.si'), plan.overrides)

    def test_export_validates_shared_source_instead_of_accepting_empty_placeholder(self):
        from tclevel.blueprint.export import capture_export_snapshot, prepare_export_snapshot, BlueprintExportError
        (self.shared / 'test.si').write_text(SOURCE.replace('U32 0', 'missing_shared_value'), encoding='utf-8')
        workspace = Workspace(self.project)
        workspace.document('lesson').unified_logic
        with self.assertRaisesRegex(BlueprintExportError, 'missing_shared_value'):
            prepare_export_snapshot(capture_export_snapshot(workspace), GAME)

    def test_unified_page_checks_effective_shared_source(self):
        from PySide6.QtWidgets import QApplication
        from tclevel.ui.logic_page import LogicPage
        self.app = QApplication.instance() or QApplication([])
        workspace = Workspace(self.project)
        page = LogicPage()
        self.addCleanup(page.close)
        page.load_document(workspace.document('lesson'), workspace)
        with patch('tclevel.ui.logic_page.QThreadPool'):
            page.check()
        job = next(iter(page.jobs.values()))
        self.assertIn('def get_input', job.source)
        self.assertEqual(page.code.toPlainText(), '')

    def test_optional_callback_signatures_and_results_are_checked(self):
        sources = [
            'def on_ui_update() None {}\n',
            'def on_manual_input(action: Str) None {}\n',
            'def get_input_switched() Str { return "" }\n',
            'def check_output(cycle: Int, input: Input, output: Output) Int { return 0 }\n',
            'def check_output_switched(output: Int) Int { return 0 }\n',
        ]
        for source in sources:
            with self.subTest(source=source):
                self.assertEqual(check_source(source, build_context(self.board), GAME).status, 'compile_error')

    def test_stock_stack_script_has_switched_input_enable_field(self):
        source = (GAME/'campaign/symphony_10_stack/test.si').read_text(encoding='utf-8')
        self.assertIn('input_enabled', build_context(self.board))
        self.assertEqual(check_source(source, build_context(self.board), GAME).status, 'ok')


if __name__ == '__main__':
    unittest.main()
