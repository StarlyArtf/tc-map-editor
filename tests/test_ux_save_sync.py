"""Save focused metadata inputs and keep hidden blueprint work off the typing path."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from tclevel.codec import CircuitData, encode_circuit
from tclevel.metadata import MetaDocument
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow


SOURCE = 'def example() Int {\n    var value = 1\n    return value\n}\n'


class SaveAndSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for name in ('main', 'a'):
            folder = self.root / 'source' / name
            folder.mkdir(parents=True)
            (folder / 'meta.txt').write_text(f'kind = misc\nsize = 64\ntitle = "{name}"\n', encoding='utf-8')
            (folder / 'test.si').write_text(SOURCE, encoding='utf-8', newline='\n')
            (folder / 'circuit.data').write_bytes(encode_circuit(CircuitData()))
        self.project = Project.create(self.root / 'source', self.root / 'project')
        self.window = MainWindow(settings_path=self.root / 'session.json')
        self.window.load_project(self.project)
        self.window.resize(1200, 850)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.discard_on_close = True
        self.window.close()
        self.tmp.cleanup()

    def type_number(self, text, key='tests'):
        self.window.pages.setCurrentIndex(1)
        field = self.window.properties.numbers[key]
        field.setFocus()
        self.app.processEvents()
        field.selectAll()
        QTest.keyClicks(field, text)
        return field

    def saved_metadata(self, name='main'):
        return MetaDocument.parse(self.project.read_file(name, 'meta.txt').decode('utf-8'))

    def test_ctrl_s_commits_number_without_leaving_input(self):
        field = self.type_number('123')
        QTest.keyClick(field, Qt.Key_S, Qt.ControlModifier)
        self.app.processEvents()
        self.assertEqual(self.saved_metadata().get('tests'), 123)
        self.assertIs(self.app.focusWidget(), field)
        self.assertNotIn('*', self.window.windowTitle())

    def test_pending_number_has_unsaved_window_and_level_markers(self):
        self.type_number('123')
        self.assertIn('*', self.window.windowTitle())
        index = self.window.document_tabs.currentIndex()
        self.assertIn('*', self.window.document_tabs.tabText(index))
        self.assertIn('*', self.window.tree.currentItem().text(0))

    def test_save_all_commits_number_and_blank_removes_override(self):
        field = self.type_number('0xff')
        self.assertTrue(self.window.save_all())
        self.assertEqual(self.saved_metadata().get('tests'), 255)
        field.clear()
        self.assertTrue(self.window.save_all())
        self.assertNotIn('tests', self.saved_metadata().entries)

    def test_invalid_number_blocks_save_and_keeps_input(self):
        before = self.project.read_file('main', 'meta.txt')
        field = self.type_number('12x')
        self.assertFalse(self.window.save_current())
        self.assertFalse(self.window.save_all())
        self.assertEqual(self.project.read_file('main', 'meta.txt'), before)
        self.assertEqual(field.text(), '12x')
        self.assertIn('非负整数', self.window.properties.error_label.text())
        self.assertIs(self.app.focusWidget(), field)

    def test_invalid_number_blocks_level_and_document_close_and_project_switch(self):
        field = self.type_number('-1')
        self.window.open_level('a')
        self.assertEqual(self.window.current_document.id, 'main')
        self.assertFalse(self.window.close_document('main'))
        with patch('tclevel.ui.workbench.QMessageBox.question') as question:
            self.assertFalse(self.window.confirm_project_change())
        question.assert_not_called()
        self.assertEqual(field.text(), '-1')

    def test_level_switch_commits_valid_number_to_original_level(self):
        doc = self.window.current_document
        self.type_number('57')
        self.window.open_level('a')
        self.assertEqual(doc.metadata.get('tests'), 57)
        self.assertEqual(self.window.current_document.id, 'a')
        self.assertNotIn('tests', self.window.current_document.metadata.entries)
        self.assertTrue(self.window.save_all())
        self.assertEqual(self.saved_metadata('main').get('tests'), 57)

    def test_close_project_prompts_for_number_and_save_keeps_it(self):
        self.type_number('57')
        with patch('tclevel.ui.workbench.QMessageBox.question', return_value=QMessageBox.Save) as question:
            self.assertTrue(self.window.confirm_project_change())
        question.assert_called_once()
        self.assertEqual(self.saved_metadata().get('tests'), 57)

    def test_export_saves_focused_number_before_preparing(self):
        self.type_number('31')
        destination = str(self.root / 'export')
        with patch('tclevel.ui.workbench.QFileDialog.getExistingDirectory', return_value=destination), \
             patch.object(self.window, 'start_blueprint_export') as prepare:
            self.window.export()
        prepare.assert_called_once_with(Path(destination)/'campaign')
        self.assertEqual(self.saved_metadata().get('tests'), 31)

    def test_bad_metadata_does_not_reuse_previous_level_number_or_block_escape(self):
        self.type_number('123')
        self.assertTrue(self.window.save_all())
        self.project.write_file('a', 'meta.txt', b'kind = [\n')
        self.window.open_level('a')
        self.assertIsNotNone(self.window.current_document.metadata_error)
        self.assertEqual(self.window.properties.numbers['tests'].text(), '')
        self.assertTrue(self.window.save_all())
        self.window.open_level('main')
        self.assertEqual(self.window.current_document.id, 'main')

    def test_invalid_raw_metadata_can_be_discarded_without_a_numeric_edit(self):
        self.type_number('123')
        self.assertTrue(self.window.save_all())
        self.window.properties.source_editor.setPlainText('kind = [\n')
        with patch('tclevel.ui.workbench.QMessageBox.question', return_value=QMessageBox.Discard) as question:
            self.assertTrue(self.window.confirm_project_change())
        question.assert_called_once()

    def test_blueprint_source_typing_coalesces_and_flushes_on_save(self):
        w = self.window
        w.pages.setCurrentIndex(4)
        w.blueprint.code.moveCursor(QTextCursor.End)
        with patch.object(w.blueprint.canvas, 'rebuild', wraps=w.blueprint.canvas.rebuild) as rebuild:
            QTest.keyClicks(w.blueprint.code, '// typed')
            self.assertEqual(rebuild.call_count, 0)
            self.assertTrue(w.save_current())
            self.assertEqual(rebuild.call_count, 1)
            QTest.qWait(250)
            self.assertEqual(rebuild.call_count, 1)
        self.assertTrue(self.project.read_file('main', 'test.si').decode('utf-8').endswith('// typed'))

    def test_related_file_editor_also_defers_hidden_blueprint(self):
        w = self.window
        w.pages.setCurrentIndex(3)
        w.file_editor.open_file('test.si')
        with patch.object(w.blueprint.canvas, 'rebuild', wraps=w.blueprint.canvas.rebuild) as rebuild:
            w.file_editor.editor.setPlainText(SOURCE.replace('= 1', '= 42'))
            QTest.qWait(250)
        self.assertEqual(rebuild.call_count, 0)
        w.pages.setCurrentIndex(4)
        self.assertIn('= 42', w.blueprint.code.toPlainText())

    def test_switching_levels_does_not_apply_a_delayed_refresh_to_next_level(self):
        w = self.window
        main = w.current_document
        w.pages.setCurrentIndex(4)
        w.blueprint.code.moveCursor(QTextCursor.End)
        QTest.keyClicks(w.blueprint.code, '// main only')
        w.open_level('a')
        QTest.qWait(250)
        self.assertEqual(w.blueprint.code.toPlainText(), SOURCE)
        self.assertTrue(main.text_document('test.si').text.endswith('// main only'))
