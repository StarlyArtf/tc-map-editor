import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import copy
import tempfile
import unittest
from pathlib import Path
from PySide6.QtWidgets import QApplication,QDialog
from PySide6.QtCore import QTimer
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow


class CircuitTransferUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name);self.project=Project.create_blank(root/'project')
        self.project.create_level('source','Source');self.project.create_level('target','Target')
        self.window=MainWindow(settings_path=root/'session.json');self.window.load_project(self.project,active_level='target')
        self.addCleanup(self.close_window)
        self.source=self.window.model.document('source');self.target=self.window.current_document
        self.source.circuit.add(2,10,10);self.target.circuit.add(2,40,40)
    def close_window(self):
        self.window.discard_on_close=True;self.window.close();self.app.processEvents()
    def dialog(self,mode):
        self.assertTrue(hasattr(self.window,'create_circuit_transfer_dialog'),'电路页需要导入和导出入口')
        dialog=self.window.create_circuit_transfer_dialog(mode);self.addCleanup(dialog.close)
        return dialog
    def test_import_entry_uses_unsaved_source_and_current_target_and_undo(self):
        dialog=self.dialog('import')
        self.assertEqual(dialog.target.currentData(),'target');self.assertFalse(dialog.target.isEnabled())
        dialog.source.setCurrentIndex(dialog.source.findData('source'))
        self.assertTrue(dialog.apply_button.isEnabled());self.assertIn('1',dialog.preview.text())
        dialog.apply_button.click();self.assertEqual(dialog.result(),QDialog.Accepted)
        self.assertEqual(self.target.circuit.data.components,self.source.circuit.data.components)
        self.assertEqual(set(self.window.circuit_view.nodes),{self.source.circuit.data.components[0].permanent_id})
        self.window.undo();self.assertEqual(self.target.circuit.data.components[0].x,40)
    def test_export_entry_marks_other_target_dirty_without_switching_levels(self):
        dialog=self.dialog('export');self.assertEqual(dialog.source.currentData(),'target')
        self.assertFalse(dialog.source.isEnabled())
        dialog.target.setCurrentIndex(dialog.target.findData('source'));dialog.apply_button.click()
        self.assertIs(self.window.current_document,self.target)
        self.assertEqual(self.source.circuit.data.components,self.target.circuit.data.components)
        self.source.circuit.undo();self.assertEqual(self.source.circuit.data.components[0].x,10)
    def test_toolbar_buttons_open_modal_picker_and_apply_in_both_directions(self):
        from tclevel.ui.circuit_transfer import CircuitTransferDialog
        for mode in ('import','export'):
            with self.subTest(mode=mode):
                seen=[]
                def choose():
                    dialog=self.window.findChildren(CircuitTransferDialog)[-1];seen.append(dialog)
                    picker=dialog.source if mode=='import' else dialog.target
                    picker.setCurrentIndex(picker.findData('source'));dialog.apply_button.click()
                QTimer.singleShot(0,choose)
                getattr(self.window,f'{mode}_circuit_button').click()
                self.assertEqual(len(seen),1);self.assertEqual(seen[0].result(),QDialog.Accepted)
    def test_export_to_unopened_level_is_saved_by_workspace_save_all(self):
        self.source.save();self.target.save()
        self.target.circuit.add(2,90,90)
        dialog=self.dialog('export');dialog.target.setCurrentIndex(dialog.target.findData('source'));dialog.apply_button.click()
        self.assertNotIn('source',self.window.open_documents)
        self.assertTrue(self.source.dirty)
        self.window.model.save_all()
        from tclevel.workspace import Workspace
        restored=Workspace(self.project).document('source')
        self.assertEqual(restored.circuit.data.components,self.target.circuit.data.components)
        self.assertFalse(self.source.dirty)
    def test_invalid_source_disables_apply_and_cancel_keeps_target(self):
        self.source.circuit=None;self.source.circuit_error='unreadable board'
        before=copy.deepcopy(self.target.circuit.data.signature())
        dialog=self.dialog('import');dialog.source.setCurrentIndex(dialog.source.findData('source'))
        self.assertFalse(dialog.apply_button.isEnabled());self.assertIn('unreadable board',dialog.error.text())
        dialog.reject();self.assertEqual(self.target.circuit.data.signature(),before)
    def test_cancel_does_not_change_board(self):
        before=copy.deepcopy(self.target.circuit.data.signature())
        dialog=self.dialog('import');dialog.reject()
        self.assertEqual(self.target.circuit.data.signature(),before)
    def test_pending_component_properties_are_flushed_and_selection_cleared(self):
        component=self.target.circuit.data.components[0]
        self.window.circuit_view.rebuild();self.window.circuit_view.select_ids([component.permanent_id])
        self.window.component_fields['custom_string'].setText('pending')
        dialog=self.dialog('import');self.assertEqual(component.custom_string,'pending')
        dialog.source.setCurrentIndex(dialog.source.findData('source'));dialog.apply_button.click()
        self.assertIsNone(self.window.inspected_component_id)
        self.assertTrue(self.window.flush_component_properties())
        self.window.undo();self.assertEqual(self.target.circuit.data.components[0].custom_string,'pending')
    def test_invalid_pending_component_properties_block_dialog(self):
        self.window.circuit_view.rebuild();self.window.circuit_view.select_ids([self.target.circuit.data.components[0].permanent_id])
        self.window.component_fields['word_size'].setText('invalid')
        self.assertTrue(hasattr(self.window,'create_circuit_transfer_dialog'))
        self.assertIsNone(self.window.create_circuit_transfer_dialog('import'))
    def test_changed_preview_requires_refresh_and_leaves_newer_target_intact(self):
        dialog=self.dialog('import');dialog.source.setCurrentIndex(dialog.source.findData('source'))
        self.target.circuit.add(2,70,70);dialog.apply_button.click()
        self.assertNotEqual(dialog.result(),QDialog.Accepted);self.assertIn('变化',dialog.error.text())
        self.assertEqual(len(self.target.circuit.data.components),2)
        dialog.refresh_button.click();dialog.apply_button.click()
        self.assertEqual(dialog.result(),QDialog.Accepted)


if __name__=='__main__':unittest.main()
