import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QLineEdit
from tclevel.codec import decode_circuit
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow


class RAMPropertiesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.root = Path(self.tmp.name)
        self.project = Project.create_blank(self.root / 'project')
        self.project.create_level('lesson', 'Lesson')
        self.window = MainWindow(settings_path=self.root / 'session.json')
        self.window.load_project(self.project, active_level='lesson')
        self.window.resize(1250, 850);self.window.show();self.app.processEvents()
        self.circuit = self.window.current_document.circuit
        self.ram = self.circuit.add(118, 10, 10)
        self.circuit.update(self.ram.permanent_id, settings=[0, 0, 0], is_immutable=True)

    def tearDown(self):
        self.window.discard_on_close = True;self.window.close();self.window.deleteLater()
        self.app.processEvents();self.tmp.cleanup()

    def editor(self, settings=None):
        if settings is not None:self.circuit.update(self.ram.permanent_id, settings=settings)
        self.window.circuit_view.rebuild()
        self.window.circuit_view.select_ids([self.ram.permanent_id])
        self.window.inspect_component([self.ram.permanent_id]);self.app.processEvents()
        self.assertTrue(hasattr(self.window, 'ram_settings'), 'RAM 应提供有名称的参数控件')
        return self.window.ram_settings

    def click(self, checkbox):
        QTest.mouseClick(checkbox, Qt.LeftButton, pos=QPoint(8, checkbox.height() // 2))
        self.app.processEvents()

    def test_selecting_ram_shows_named_parameters_without_changing_the_circuit(self):
        self.circuit.mark_saved();editor = self.editor([1, 3, 1]);self.circuit.mark_saved()
        self.assertIsInstance(editor.memory_type, QComboBox)
        self.assertIsInstance(editor.pipeline_depth, QLineEdit)
        self.assertIsInstance(editor.data_editable, QCheckBox)
        self.assertEqual(editor.memory_type.currentData(), 1)
        self.assertEqual(editor.pipeline_depth.text(), '3');self.assertTrue(editor.data_editable.isChecked())
        self.assertNotIn('settings', self.window.component_fields)
        self.assertFalse(self.circuit.dirty)

    def test_named_edits_save_native_settings_and_keep_the_ram_fixed(self):
        editor = self.editor()
        editor.memory_type.setCurrentIndex(editor.memory_type.findData(1))
        editor.pipeline_depth.setFocus();editor.pipeline_depth.selectAll();QTest.keyClicks(editor.pipeline_depth, '4')
        self.click(editor.data_editable)
        self.assertTrue(self.window.save_all())
        saved = decode_circuit(self.project.read_file('lesson', 'circuit.data'))
        ram = next(c for c in saved.components if c.permanent_id == self.ram.permanent_id)
        self.assertEqual(ram.settings, [1, 4, 1]);self.assertTrue(ram.is_immutable)

    def test_unknown_values_and_additional_parameters_survive_an_unrelated_edit(self):
        editor = self.editor([7, 99, 2, 18446744073709551615])
        self.window.component_fields['user_label'].setText('Main Memory')
        self.assertTrue(self.window.apply_component_properties())
        self.assertEqual(self.ram.settings, [7, 99, 2, 18446744073709551615])
        self.click(editor.data_editable)
        self.assertTrue(self.window.flush_component_properties())
        self.assertEqual(self.ram.settings, [7, 99, 0, 18446744073709551615])

    def test_uint64_unknown_memory_types_survive_selection_and_advanced_apply(self):
        for mode in (9223372036854775808, 18446744073709551615):
            with self.subTest(mode=mode):
                editor = self.editor([mode, 99, 2])
                self.assertEqual(editor.value(), [mode, 99, 2])
                self.click(editor.advanced)
                editor.raw.setFocus();editor.raw.selectAll();QTest.keyClicks(editor.raw, f'[{mode}, 99, 2, 42]')
                self.assertTrue(self.window.save_all())
                self.assertEqual(self.ram.settings, [mode, 99, 2, 42])
                self.assertEqual(editor.value(), [mode, 99, 2, 42])

    def test_editing_legacy_short_settings_only_adds_the_missing_parameters(self):
        editor = self.editor([0])
        self.assertEqual(editor.value(), [0])
        self.click(editor.data_editable)
        self.assertTrue(self.window.flush_component_properties())
        self.assertEqual(self.ram.settings, [0, 0, 1])

    def test_invalid_pipeline_depth_blocks_save_and_keeps_the_draft(self):
        editor = self.editor();editor.pipeline_depth.setFocus();editor.pipeline_depth.selectAll()
        QTest.keyClicks(editor.pipeline_depth, '33')
        with patch.object(self.window, 'show_error'):
            self.assertFalse(self.window.save_all())
        self.assertEqual(editor.pipeline_depth.text(), '33')
        self.assertEqual(self.ram.settings, [0, 0, 0])
        editor.pipeline_depth.selectAll();QTest.keyClicks(editor.pipeline_depth, '32')
        self.assertTrue(self.window.save_all());self.assertEqual(self.ram.settings, [0, 32, 0])

    def test_advanced_array_updates_named_fields_without_creating_an_edit(self):
        editor = self.editor([1, 5, 1, 42]);self.circuit.mark_saved()
        self.click(editor.advanced)
        self.assertFalse(self.circuit.dirty)
        editor.raw.setFocus();editor.raw.selectAll();QTest.keyClicks(editor.raw, '[0, 2, 0, 42]')
        self.click(editor.advanced)
        self.assertEqual(editor.memory_type.currentData(), 0)
        self.assertEqual(editor.pipeline_depth.text(), '2');self.assertFalse(editor.data_editable.isChecked())
        self.assertTrue(self.window.save_all());self.assertEqual(self.ram.settings, [0, 2, 0, 42])

    def test_invalid_advanced_array_cannot_be_hidden_or_saved(self):
        editor = self.editor();self.click(editor.advanced)
        editor.raw.setFocus();editor.raw.selectAll();QTest.keyClicks(editor.raw, '[true, 0, 0]')
        self.click(editor.advanced)
        self.assertTrue(editor.advanced.isChecked());self.assertEqual(editor.raw.text(), '[true, 0, 0]')
        with patch.object(self.window, 'show_error'):
            self.assertFalse(self.window.save_all())
        self.assertEqual(self.ram.settings, [0, 0, 0])

    def test_switching_to_another_component_commits_ram_and_preserves_its_settings(self):
        editor = self.editor();self.click(editor.data_editable)
        gate = self.circuit.add(4, 20, 10, settings=[9])
        self.window.inspect_component([gate.permanent_id])
        self.assertEqual(self.ram.settings, [0, 0, 1])
        self.assertTrue(editor.isHidden());self.assertNotIn('settings', self.window.component_fields)
        self.window.component_fields['user_label'].setText('keep settings')
        self.assertTrue(self.window.apply_component_properties())
        self.assertEqual(gate.settings, [9])

    def test_undo_and_redo_restore_ram_settings_and_named_controls(self):
        editor = self.editor();self.click(editor.data_editable)
        self.assertTrue(self.window.flush_component_properties())
        self.window.undo();self.app.processEvents()
        self.assertEqual(self.circuit.component(self.ram.permanent_id).settings, [0, 0, 0])
        self.assertFalse(editor.data_editable.isChecked())
        self.window.redo();self.app.processEvents()
        self.assertEqual(self.circuit.component(self.ram.permanent_id).settings, [0, 0, 1])
        self.assertTrue(editor.data_editable.isChecked())


if __name__ == '__main__':unittest.main()
