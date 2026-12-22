import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
from game_fixture import GAME
import unittest

from PySide6.QtWidgets import QApplication
from tclevel.project import Project, ProjectError
from tclevel.workspace import Workspace
from tclevel.metadata import MetaDocument


class SharedResourcesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = Project.create_blank(self.root / 'project')
        self.project.create_level('lesson', 'Lesson')
        self.project.file_path('lesson', 'test.si').unlink()
        meta = MetaDocument.parse(self.project.read_file('lesson', 'meta.txt').decode())
        meta.set('shared_data_folder', 'symphony')
        meta.set('no_controls',True)
        self.project.write_file('lesson', 'meta.txt', meta.render().encode())
        self.shared = self.project.campaign / 'symphony'
        self.shared.mkdir()
        (self.shared / 'test.si').write_text('// shared\n', encoding='utf-8', newline='\n')
        self.workspace = Workspace(self.project)

    def resource(self):
        self.assertTrue(hasattr(self.workspace, 'shared_document'), 'Shared resources need a workspace document.')
        return self.workspace.shared_document('symphony')

    def test_non_level_shared_script_edits_save_and_undo(self):
        document = self.resource()
        text = document.text_document('test.si')
        text.set_text('// changed\n')
        self.assertTrue(self.workspace.dirty)
        text.undo()
        self.assertFalse(self.workspace.dirty)
        text.redo()
        self.workspace.save_all()
        self.assertEqual((self.shared / 'test.si').read_text(), '// changed\n')
        self.assertFalse(self.workspace.dirty)
        self.assertFalse(self.project.file_path('lesson', 'test.si').exists())

    def test_export_and_script_resolution_use_unsaved_shared_buffer(self):
        from tclevel.script_source import resolve_script
        from tclevel.blueprint.export import capture_export_snapshot
        self.resource().text_document('test.si').set_text('// unsaved shared\n')
        result = resolve_script(self.project, 'lesson', '', workspace=self.workspace)
        self.assertEqual(result.source, '// unsaved shared\n')
        snapshot = capture_export_snapshot(self.workspace)
        self.assertEqual(snapshot.files['symphony', 'test.si'], b'// unsaved shared\n')
        self.assertNotEqual((self.shared / 'test.si').read_text(), '// unsaved shared\n')

    def test_external_shared_file_conflict_preserves_disk_and_buffer(self):
        text = self.resource().text_document('test.si')
        text.set_text('// local\n')
        (self.shared / 'test.si').write_text('// external\n')
        with self.assertRaises(ProjectError):
            self.workspace.save_all()
        self.assertEqual((self.shared / 'test.si').read_text(), '// external\n')
        self.assertIn('// local', text.text)

    def test_shared_paths_cannot_escape_campaign(self):
        self.resource()
        with self.assertRaises(ProjectError):
            self.workspace.shared_document('../../outside')
        with self.assertRaises(ProjectError):
            self.resource().text_document('../outside.si')

    def test_shared_folder_that_is_a_level_reuses_existing_buffer(self):
        self.resource()
        self.assertIs(self.workspace.shared_document('lesson'), self.workspace.document('lesson'))

    def test_dialog_displays_real_shared_source_and_edits_it(self):
        self.resource()
        from tclevel.ui.shared_resources import SharedResourcesDialog
        dialog = SharedResourcesDialog(self.workspace)
        self.addCleanup(dialog.close)
        dialog.open_folder('symphony')
        dialog.files.select_file('test.si')
        self.assertIn('// shared', dialog.files.editor.toPlainText())
        dialog.files.editor.setPlainText('// editor change\n')
        dialog.save_current()
        self.assertEqual((self.shared / 'test.si').read_text(), '// editor change\n')

    def test_properties_provide_shared_folder_control(self):
        from tclevel.ui.properties import LevelProperties
        panel = LevelProperties()
        self.addCleanup(panel.close)
        document = self.workspace.document('lesson')
        panel.load_document(document, self.workspace)
        self.assertTrue(hasattr(panel, 'shared_folder_field'))
        self.assertEqual(panel.shared_folder_field.value(), 'symphony')

    def test_nested_shared_script_uses_same_snapshot_key_before_and_after_save(self):
        from tclevel.blueprint.export import capture_export_snapshot,prepare_export_snapshot
        from tclevel.script_source import resolve_script
        level=self.workspace.document('lesson')
        level.set_metadata('shared_data_folder','assets/scripts')
        level.unified_logic
        shared=self.workspace.shared_document('assets/scripts')
        source='def get_input(cycle: Int) Input { return Input {} }\n'
        shared.text_document('test.si').set_text(source)
        for saved in (False,True):
            with self.subTest(saved=saved):
                if saved:self.workspace.save_all()
                snapshot=capture_export_snapshot(self.workspace)
                result=resolve_script(self.project,'lesson',files=snapshot.files)
                self.assertEqual(result.source,source)
                self.assertIn(('assets','scripts/test.si'),snapshot.files)
                prepare_export_snapshot(snapshot,GAME)

    def test_real_export_keeps_shared_folder_without_requiring_meta(self):
        from tclevel.blueprint.export import capture_export_snapshot,prepare_export_snapshot
        from tclevel.exporting import export_campaign
        plan=prepare_export_snapshot(capture_export_snapshot(self.workspace),None,True)
        destination=export_campaign(self.project,self.root/'out',overrides=plan.overrides)
        self.assertEqual((destination/'symphony/test.si').read_bytes(),(self.shared/'test.si').read_bytes())

    def test_editing_shared_source_validates_unopened_dependants(self):
        from tclevel.blueprint.export import capture_export_snapshot,prepare_export_snapshot,BlueprintExportError
        self.resource().text_document('test.si').set_text('invalid_shared_call()\n')
        self.assertNotIn('lesson',self.workspace.documents)
        snapshot=capture_export_snapshot(self.workspace)
        with self.assertRaisesRegex(BlueprintExportError,'invalid_shared_call'):
            prepare_export_snapshot(snapshot,GAME)

    def test_shared_edit_invalidates_current_compile_feedback(self):
        from tclevel.ui.workbench import MainWindow
        from tclevel.simplex import CheckResult
        window=MainWindow(settings_path=self.root/'session.json')
        window.load_project(self.project,active_level='lesson')
        self.addCleanup(lambda:(setattr(window,'discard_on_close',True),window.close()))
        page=window.blueprint
        page.check_records[page.check_identity()]=(page.current_check_fingerprint(),CheckResult('ok'))
        page.refresh_compile_feedback()
        self.assertEqual(page.logic.compile_status,'ok')
        window.open_shared_resources('symphony')
        window.shared_resources_dialog.files.editor.setPlainText('// new shared version\n')
        self.assertEqual(page.logic.compile_status,'unchecked')
        window.shared_resources_dialog.close()

    def test_windows_shared_folder_spelling_reads_unsaved_buffer(self):
        from tclevel.script_source import resolve_script
        level=self.workspace.document('lesson')
        level.set_metadata('shared_data_folder','assets\\scripts')
        self.workspace.shared_document('assets/scripts').text_document('test.si').set_text('// unsaved\n')
        self.assertEqual(resolve_script(self.project,'lesson','',workspace=self.workspace).source,'// unsaved\n')

    @unittest.skipUnless(__import__('os').name=='nt','Windows paths ignore case')
    def test_windows_shared_folder_case_matches_export_snapshot(self):
        from tclevel.script_source import resolve_script
        from tclevel.blueprint.export import capture_export_snapshot
        self.workspace.document('lesson').set_metadata('shared_data_folder','SYMPHONY')
        snapshot=capture_export_snapshot(self.workspace)
        self.assertEqual(resolve_script(self.project,'lesson',files=snapshot.files).source,'// shared\n')

    def test_saved_shared_source_still_validates_unopened_dependants(self):
        from tclevel.blueprint.export import capture_export_snapshot,prepare_export_snapshot,BlueprintExportError
        shared=self.resource()
        shared.text_document('test.si').set_text('invalid_shared_call()\n')
        shared.save()
        self.assertNotIn('lesson',self.workspace.documents)
        with self.assertRaisesRegex(BlueprintExportError,'invalid_shared_call'):
            prepare_export_snapshot(capture_export_snapshot(self.workspace),GAME)


if __name__ == '__main__':
    unittest.main()
