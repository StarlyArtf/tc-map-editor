"""Known native loader failures must not pass the compile-only checker."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tclevel.codec import CircuitData
from tclevel.simplex import build_context, check_source
from tclevel.simplex_syntax import parse_simplex


class RuntimeScriptCheckTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.game = Path(self.temporary.name);(self.game/'compile.dll').touch()
        self.context = build_context(CircuitData())

    def check(self, source, **kwargs):
        with patch('tclevel.simplex.run_worker', return_value={'status':'ok','bytes':10}) as worker:
            result = check_source(source, self.context, self.game, **kwargs)
        return result, worker

    def test_string_array_is_rejected_at_its_element_line_before_native_compile(self):
        source = '// heading\nconst #TEXT = [\n"00", "01"\n]\n'
        result, worker = self.check(source)
        self.assertEqual(result.status, 'runtime_incompatible')
        self.assertEqual(result.diagnostics[0].line, 3)
        self.assertIn('数组', result.diagnostics[0].message)
        self.assertIn('原版', result.diagnostics[0].message)
        worker.assert_not_called()

    def test_aliases_parameters_and_function_results_cannot_hide_string_elements(self):
        cases = [
            'const #NAME="a"\nconst #NAMES=[#NAME]\n',
            'def f(value: Str) None { var a=[value] }\n',
            'def text() Str { return "a" }\nvar a=[text()]\n',
            'var message="a"\nvar a=[message]\n',
            'var a=[Str "a", "b"]\n',
        ]
        for source in cases:
            with self.subTest(source=source):
                result, _ = self.check(source)
                self.assertEqual(result.status, 'runtime_incompatible')

    def test_nested_arrays_structs_and_mixed_elements_are_rejected(self):
        for source in ('var a=[[1,2],[3,4]]\n',
                       'type P Struct {x: Int}\nvar a=[P {x:1}]\n',
                       'var a=[1,"two"]\n'):
            with self.subTest(source=source):
                self.assertEqual(self.check(source)[0].status, 'runtime_incompatible')

    def test_integer_arrays_and_scalar_strings_remain_supported(self):
        cases = ['const #A=[U8 0,1,255]\n',
                 'const #N=3\nvar a=[#N, 2 + 1, -1]\n',
                 'var text="hello"\nset_error(text)\n',
                 'var a=[true,false]\n',
                 'var a=[]\n']
        for source in cases:
            with self.subTest(source=source):
                result, worker = self.check(source)
                self.assertEqual(result.status, 'ok', result)
                worker.assert_called_once()

    def test_comments_and_string_contents_are_not_scanned_as_code(self):
        source = '// ["not an array"]\nvar text="[\\"also text\\"]"\n'
        self.assertEqual(self.check(source)[0].status, 'ok')

    def test_local_integer_binding_shadows_global_string(self):
        source = 'var value="text"\ndef f() None { let value=1\nvar a=[value] }\n'
        self.assertEqual(self.check(source)[0].status, 'ok')

    def test_statically_disabled_branches_do_not_report_runtime_array_errors(self):
        source = '#if false {var bad=["unused"]} elif true {var good=[1]} else {var bad=["unused"]}\n'
        self.assertEqual(self.check(source)[0].status, 'ok')

    def test_active_static_else_branch_is_checked(self):
        self.assertEqual(self.check('#if false {var a=[1]} else {var b=["bad"]}\n')[0].status,
                         'runtime_incompatible')

    def test_constant_conditions_and_else_if_skip_disabled_branches(self):
        for source in ('const #ENABLED=false\n#if #ENABLED {var unused=["bad"]}\n',
                       '#if 1 == 0 {var unused=["bad"]}\n',
                       '#if false {var a=["x"]} else if false {var b=["y"]}\n'):
            with self.subTest(source=source):
                result,worker=self.check(source)
                self.assertEqual(result.status,'ok');self.assertFalse(result.diagnostics)
                worker.assert_called_once()

    def test_string_ternary_elements_cannot_bypass_runtime_check(self):
        for source in ('var a=[true ? "a" : "b"]\n',
                       'def f(value: Bool) None {var a=[value ? "a" : "b"]}\n'):
            with self.subTest(source=source):
                self.assertEqual(self.check(source)[0].status,'runtime_incompatible')

    def test_uncertain_static_branch_warns_without_skipping_native_compile(self):
        result,worker=self.check('#if feature_flag() {var a=["bad"]}\n')
        self.assertEqual(result.status,'ok');worker.assert_called_once()
        self.assertTrue(result.diagnostics)
        self.assertEqual(result.diagnostics[0].severity,'warning')

    def test_known_runtime_error_is_reported_even_without_compile_dll(self):
        (self.game/'compile.dll').unlink()
        result, worker = self.check('var a=["bad"]\n')
        self.assertEqual(result.status, 'runtime_incompatible');worker.assert_not_called()

    def test_diagnostic_preserves_requested_filename(self):
        result, _ = self.check('var a=["bad"]\n', file='extra.si', entry=False)
        self.assertTrue(result.diagnostics)
        self.assertEqual(result.diagnostics[0].file, 'extra.si')

    def test_typed_multiline_arrays_parse_and_are_checked(self):
        source='const #A=[U1\n  1,0,1\n]\n'
        self.assertEqual(parse_simplex(source).diagnostics, [])
        self.assertEqual(self.check(source)[0].status, 'ok')
        self.assertEqual(self.check('var a=[Str\n "bad"]\n')[0].status, 'runtime_incompatible')

    def test_editor_syntax_failures_are_not_reported_as_compile_success(self):
        result, worker = self.check('var a = [1,\n')
        self.assertEqual(result.status, 'compile_error');worker.assert_not_called()


class RuntimeExportCheckTests(unittest.TestCase):
    def test_unopened_script_cannot_bypass_runtime_checks_with_unchecked_export(self):
        from tclevel.project import Project
        from tclevel.workspace import Workspace
        from tclevel.blueprint.export import capture_export_snapshot, prepare_export_snapshot, BlueprintExportError
        with tempfile.TemporaryDirectory() as folder:
            project=Project.create_blank(Path(folder)/'project')
            project.write_file('nand_gate','test.si',b'const #BAD=["00","01"]\n')
            snapshot=capture_export_snapshot(Workspace(project))
            with self.assertRaisesRegex(BlueprintExportError, '数组'):
                prepare_export_snapshot(snapshot, None, allow_unchecked=True)

    def test_unopened_valid_script_is_preserved_byte_for_byte(self):
        from tclevel.project import Project
        from tclevel.workspace import Workspace
        from tclevel.blueprint.export import capture_export_snapshot, prepare_export_snapshot
        with tempfile.TemporaryDirectory() as folder:
            project=Project.create_blank(Path(folder)/'project')
            source=b'const #A=[U1 0,1]\n'
            project.write_file('nand_gate','test.si',source)
            plan=prepare_export_snapshot(capture_export_snapshot(Workspace(project)), None, allow_unchecked=True)
            self.assertEqual(plan.overrides['nand_gate','test.si'],source)

    def test_shared_script_cannot_bypass_runtime_checks(self):
        from tclevel.project import Project
        from tclevel.workspace import Workspace
        from tclevel.metadata import MetaDocument
        from tclevel.blueprint.export import capture_export_snapshot, prepare_export_snapshot, BlueprintExportError
        with tempfile.TemporaryDirectory() as folder:
            project=Project.create_blank(Path(folder)/'project')
            meta=MetaDocument.parse(project.read_file('nand_gate','meta.txt').decode())
            meta.set('shared_data_folder','shared')
            project.write_file('nand_gate','meta.txt',meta.render().encode())
            project.file_path('nand_gate','test.si').unlink()
            shared=project.campaign/'shared';shared.mkdir()
            (shared/'test.si').write_text('const #BAD=["00","01"]\n',encoding='utf-8')
            with self.assertRaisesRegex(BlueprintExportError, 'shared/test.si:1'):
                prepare_export_snapshot(capture_export_snapshot(Workspace(project)), None, allow_unchecked=True)


class RuntimeCheckFeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        from PySide6.QtWidgets import QApplication
        cls.app=QApplication.instance() or QApplication([])

    def test_source_editor_labels_runtime_error_and_keeps_line_location(self):
        from tclevel.ui.script_editor import ScriptEditor
        editor=ScriptEditor()
        try:
            result=check_source('// heading\nvar a=["bad"]\n',build_context(CircuitData()),Path('missing'))
            editor.show_result(result)
            self.assertIn('原版加载不兼容',editor.check_status.text())
            self.assertEqual(editor.diagnostics.topLevelItem(0).text(0),'test.si:2')
        finally:editor.close();editor.deleteLater();self.app.processEvents()

    def test_unified_editor_labels_runtime_error_and_keeps_line_location(self):
        from tclevel.project import Project
        from tclevel.workspace import Workspace
        from tclevel.ui.logic_page import LogicPage
        with tempfile.TemporaryDirectory() as folder:
            project=Project.create_blank(Path(folder)/'project');workspace=Workspace(project)
            level=workspace.document('nand_gate');level.text_document('test.si').set_text('var a=["bad"]\n')
            page=LogicPage()
            try:
                page.load_document(level,workspace)
                result=check_source(page.logic.source_text,build_context(CircuitData()),Path('missing'))
                page.check_records[page.check_identity()]=(page.current_check_fingerprint(),result)
                page.refresh_compile_feedback()
                self.assertEqual(page.logic.compile_status,'runtime_incompatible')
                self.assertIn('原版加载不兼容',page.status.text())
                self.assertEqual(page.diagnostics.topLevelItem(0).text(0),'test.si:1')
            finally:page.close();page.deleteLater();self.app.processEvents()


if __name__ == '__main__':unittest.main()
