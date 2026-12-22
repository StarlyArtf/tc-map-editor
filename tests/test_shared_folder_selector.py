import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QComboBox
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.properties import LevelProperties


class SharedFolderSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.project=Project.create_blank(self.root/'project');self.project.create_level('lesson','Lesson')
        for folder in ('symphony','assets/scripts','unused'):
            (self.project.campaign/folder).mkdir(parents=True,exist_ok=True)
        (self.project.campaign/'symphony/test.si').write_text('// shared\n')
        self.workspace=Workspace(self.project);self.doc=self.workspace.document('lesson')
        self.panel=LevelProperties();self.panel.load_document(self.doc,self.workspace)

    def tearDown(self):self.panel.close();self.panel.deleteLater();self.app.processEvents();self.tmp.cleanup()

    def selector(self):
        field=self.panel.shared_folder_field
        self.assertIsInstance(field,QComboBox,'共享数据目录应提供可选择的下拉框')
        return field

    def values(self,field):return [field.itemData(i) for i in range(field.count())]

    def test_offers_local_existing_nested_and_other_level_directories(self):
        field=self.selector();values=self.values(field)
        self.assertEqual(values[0],'');self.assertIn('symphony',values);self.assertIn('assets/scripts',values)
        self.assertIn('unused',values);self.assertIn('introduction',values);self.assertNotIn('lesson',values)
        self.assertTrue(field.isEditable());self.assertFalse(self.doc.dirty)

    def test_selecting_directory_writes_raw_path_and_undo_redo_restore_choice(self):
        field=self.selector();field.setCurrentIndex(field.findData('symphony'))
        self.assertEqual(self.doc.metadata.get('shared_data_folder'),'symphony')
        self.panel.undo();self.assertIsNone(self.doc.metadata.get('shared_data_folder'))
        self.assertEqual(field.value(),'')
        self.panel.redo();self.assertEqual(field.value(),'symphony')

    def test_use_local_clears_setting_without_creating_test_script(self):
        self.doc.project.file_path('lesson','test.si').unlink()
        self.doc.set_metadata('shared_data_folder','symphony');self.panel.refresh_form()
        field=self.selector();field.setCurrentIndex(field.findData(''))
        self.assertIsNone(self.doc.metadata.get('shared_data_folder'))
        self.assertFalse(self.doc.project.file_path('lesson','test.si').exists())
        self.assertEqual(field.value(),'')

    def test_missing_configured_directory_is_preserved_without_dirtying_project(self):
        self.doc.set_metadata('shared_data_folder','old/missing');self.doc.save();self.panel.load_document(self.doc,self.workspace)
        field=self.selector();self.assertEqual(field.value(),'old/missing')
        self.assertIn('old/missing',self.values(field));self.assertFalse(self.doc.dirty)

    def test_custom_input_is_supported_and_search_matches_substrings(self):
        field=self.selector();field.lineEdit().setFocus();field.lineEdit().selectAll()
        QTest.keyClicks(field.lineEdit(),'new/shared');field.lineEdit().editingFinished.emit()
        self.assertEqual(self.doc.metadata.get('shared_data_folder'),'new/shared')
        self.assertEqual(field.completer().filterMode(),Qt.MatchContains)
        self.assertEqual(field.completer().caseSensitivity(),Qt.CaseInsensitive)

    def test_selecting_completion_commits_directory_not_display_text(self):
        field=self.selector();field.completer().activated[str].emit('symphony')
        self.assertEqual(self.doc.metadata.get('shared_data_folder'),'symphony')

    def test_pending_new_shared_folder_and_other_levels_pending_references_are_offered(self):
        self.workspace.shared_document('pending/scripts').text_document('test.si').set_text('// pending')
        self.workspace.document('introduction').set_metadata('shared_data_folder','planned/resources')
        self.panel.refresh_form();field=self.selector()
        self.assertIn('pending/scripts',self.values(field));self.assertIn('planned/resources',self.values(field))

    def test_refresh_picks_up_new_directories_without_changing_current_value(self):
        self.doc.set_metadata('shared_data_folder','symphony');self.panel.refresh_form();field=self.selector()
        (self.project.campaign/'fresh').mkdir()
        field.refresh_choices()
        self.assertIn('fresh',self.values(field));self.assertEqual(field.value(),'symphony')

    def test_edit_button_opens_chosen_folder_and_is_disabled_for_local(self):
        field=self.selector();button=self.panel.open_shared_button
        self.assertFalse(button.isEnabled());seen=[];self.panel.shared_resources_requested.connect(seen.append)
        field.setCurrentIndex(field.findData('symphony'));self.assertTrue(button.isEnabled());button.click()
        self.assertEqual(seen,['symphony'])

    def test_switching_document_does_not_copy_previous_choice(self):
        field=self.selector();field.setCurrentIndex(field.findData('symphony'))
        other=self.workspace.document('introduction');self.panel.load_document(other,self.workspace)
        self.assertEqual(field.value(),'');self.assertFalse(other.dirty)

    def test_shared_resource_dialog_uses_same_directory_choices(self):
        from tclevel.ui.shared_resources import SharedResourcesDialog
        dialog=SharedResourcesDialog(self.workspace);self.addCleanup(dialog.close)
        self.assertIn('assets/scripts',[dialog.folders.itemData(i) for i in range(dialog.folders.count())])
        self.assertEqual(dialog.folders.completer().filterMode(),Qt.MatchContains)

    def test_existing_windows_spelling_is_preserved_on_focus_out(self):
        self.doc.set_metadata('shared_data_folder','SYMPHONY');self.doc.save();self.panel.refresh_form()
        field=self.selector();self.panel.show();self.app.processEvents()
        field.lineEdit().setFocus();self.app.processEvents();self.panel.title_field.setFocus();self.app.processEvents()
        field.lineEdit().editingFinished.emit()
        self.assertEqual(field.value(),'SYMPHONY');self.assertEqual(self.doc.metadata.get('shared_data_folder'),'SYMPHONY')
        self.assertFalse(self.doc.dirty)

    def test_search_completion_finds_directory_from_middle_of_name(self):
        field=self.selector();field.completer().setCompletionPrefix('phony')
        self.assertEqual(field.completer().completionCount(),1)
        self.assertEqual(field.completer().currentCompletion(),'symphony')

    def test_external_and_hidden_folders_are_not_offered(self):
        (self.project.campaign/'.private').mkdir();outside=self.root/'outside';outside.mkdir()
        doc=self.workspace.document('introduction');doc.set_metadata('shared_data_folder','../../outside')
        self.panel.refresh_form();field=self.selector()
        self.assertNotIn('.private',self.values(field));self.assertNotIn('../../outside',self.values(field))


if __name__=='__main__':unittest.main()
