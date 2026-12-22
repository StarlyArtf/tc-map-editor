"""Ordinary property edits apply without a second confirmation click."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import tempfile
import unittest
from pathlib import Path

import shiboken6
from PySide6.QtCore import Qt, QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QPlainTextEdit, QLineEdit

from tclevel.codec import CircuitData, encode_circuit
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow


SOURCE = 'var data = [1, 2]\nvar point = Point { x: 1 }\ntype Point Struct { x: Int }\ndef get_input(cycle: Int) Input { return Input {} }\ndef check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n'


class AutoApplyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.root = Path(self.tmp.name)
        for name in ('main', 'a'):
            folder = self.root / 'source' / name;folder.mkdir(parents=True)
            (folder / 'meta.txt').write_text(f'kind = misc\nsize = 64\ntitle = "{name}"\n', encoding='utf-8')
            (folder / 'test.si').write_text(SOURCE, encoding='utf-8', newline='\n')
            (folder / 'circuit.data').write_bytes(encode_circuit(CircuitData()))
        self.project = Project.create(self.root / 'source', self.root / 'project')
        self.window = MainWindow(settings_path=self.root / 'session.json');self.window.load_project(self.project)
        self.window.resize(1280, 900);self.window.show();self.window.pages.setCurrentIndex(4);self.app.processEvents()
        self.page = self.window.blueprint

    def tearDown(self):
        self.window.discard_on_close = True;self.window.close();self.tmp.cleanup()

    def select(self, kind):
        node = next(n for n in self.page.logic.graph.all_nodes().values() if n.kind == kind)
        self.page.select_node(node.id);self.app.processEvents();return node.id

    def test_array_cell_applies_without_button_and_keeps_table_alive(self):
        self.select('array');table = self.page.array_table
        table.item(0, 1).setText('U8 7');self.app.processEvents()
        self.assertIn('[U8 7, 2,]', self.page.logic.source_text)
        self.assertTrue(shiboken6.isValid(table));self.assertIs(self.page.array_table, table)

    def test_generate_array_applies_without_second_click(self):
        self.select('array');self.page.array_length_input.setText('4')
        self.page.generate_array_button.click();self.app.processEvents()
        self.assertIn('[0, 0, 0, 0,]', self.page.logic.source_text)

    def test_struct_value_and_add_remove_apply_without_confirmation(self):
        self.select('struct_literal');self.page.struct_fields_table.item(0, 2).setText('7')
        self.app.processEvents();self.assertIn('x: Int 7', self.page.logic.source_text)
        self.page.struct_add_field_button.click();self.app.processEvents()
        self.assertIn('field2', self.page.logic.source_text)
        self.page.struct_fields_table.selectRow(1);self.page.struct_remove_field_button.click();self.app.processEvents()
        self.assertNotIn('field2', self.page.logic.source_text)

    def test_type_definition_cell_applies_and_renames_on_input_finish(self):
        self.select('type_decl');self.page.type_definition_table.item(0, 0).setText('value')
        self.app.processEvents();self.assertIn('value: Int', self.page.logic.source_text)
        field = self.page.type_definition_name;field.setText('Position');field.editingFinished.emit()
        self.app.processEvents();self.assertIn('type Position Struct', self.page.logic.source_text)

    def test_invalid_array_keeps_draft_blocks_save_and_can_be_corrected(self):
        self.select('array');table = self.page.array_table;before = self.page.logic.source_text
        table.item(0, 1).setText('broken {');self.app.processEvents()
        self.assertEqual(self.page.logic.source_text, before)
        self.assertTrue(shiboken6.isValid(table));self.assertEqual(table.item(0, 1).text(), 'broken {')
        self.assertFalse(self.window.save_current())
        table.item(0, 1).setText('9');self.app.processEvents()
        self.assertTrue(self.window.save_current());self.assertIn('[9, 2,]', self.page.logic.source_text)

    def test_invalid_draft_blocks_node_and_level_switch(self):
        array = self.select('array');self.page.array_table.item(0, 1).setText('bad {');self.app.processEvents()
        other = next(n.id for n in self.page.logic.graph.all_nodes().values() if n.kind == 'struct_literal')
        self.page.select_node(other);self.assertEqual(self.page.current_node, array)
        self.window.open_level('a');self.assertEqual(self.window.current_document.id, 'main')

    def test_scalar_ctrl_s_commits_while_focus_remains_in_field(self):
        self.select('number');field = self.page.property_fields['value'];field.setFocus();self.app.processEvents()
        field.selectAll();QTest.keyClicks(field, '17');QTest.keyClick(field, Qt.Key_S, Qt.ControlModifier)
        self.app.processEvents();self.assertIn('17', self.project.read_file('main', 'test.si').decode('utf-8'))

    def test_save_commits_active_table_editor(self):
        self.select('array');table = self.page.array_table;item = table.item(0, 1)
        table.setCurrentItem(item);table.editItem(item);self.app.processEvents()
        editor = next(c for c in table.findChildren(QLineEdit) if c.isVisible())
        editor.selectAll();QTest.keyClicks(editor, '31')
        self.assertTrue(self.window.save_current())
        self.assertIn('[31, 2,]', self.project.read_file('main', 'test.si').decode('utf-8'))

    def test_declaration_applies_after_typing_pause_without_losing_editor(self):
        node = self.page.canvas.place_node('type', QPointF(100, 300));self.page.select_node(node);self.app.processEvents()
        editor = next(c for c in self.page.property_panel.findChildren(QPlainTextEdit) if c.isVisible())
        editor.setPlainText('type Count U8');QTest.qWait(550)
        self.assertIn('type Count U8', self.page.logic.source_text)
        self.assertTrue(shiboken6.isValid(editor));self.assertEqual(editor.toPlainText(), 'type Count U8')

    def test_regular_apply_buttons_are_not_displayed(self):
        for kind in ('array', 'struct_literal', 'type_decl'):
            self.select(kind)
            labels = [b.text() for b in self.page.property_panel.findChildren(QPushButton) if b.isVisible()]
            self.assertFalse(any(label.startswith('应用') for label in labels), labels)

    def test_switch_flushes_queued_edit_to_old_level_only(self):
        doc = self.window.current_document;self.select('array')
        self.page.array_table.item(0, 1).setText('73');self.window.open_level('a');self.app.processEvents()
        self.assertIn('[73, 2,]', doc.text_document('test.si').text)
        self.assertNotIn('73', self.window.current_document.text_document('test.si').text)

    def test_component_finishing_input_applies_without_button(self):
        w = self.window;w.pages.setCurrentIndex(0);component = w.current_document.circuit.add(4, 1, 1)
        w.circuit_view.rebuild();w.circuit_view.select_ids([component.permanent_id])
        field = w.component_fields['user_label'];field.setText('new label');field.editingFinished.emit();self.app.processEvents()
        self.assertEqual(w.current_document.circuit.component(component.permanent_id).user_label, 'new label')

    def test_focused_scalar_switch_does_not_write_new_level(self):
        old = self.window.current_document;self.select('number')
        field = self.page.property_fields['value'];field.setFocus();self.app.processEvents()
        field.selectAll();QTest.keyClicks(field, '19')
        self.window.open_level('a');self.app.processEvents()
        self.assertIn('19', old.text_document('test.si').text)
        self.assertNotIn('19', self.window.current_document.text_document('test.si').text)

    def test_type_definition_add_row_applies_complete_default(self):
        self.select('type_decl');self.page.type_definition_add_button.click();self.app.processEvents()
        self.assertFalse(self.page.has_pending_properties)
        self.assertIn('field2: Int', self.page.logic.source_text)
        self.assertTrue(self.window.save_current())

    def test_scalar_expression_rebuilds_its_property_schema(self):
        identity = self.select('number');field = self.page.property_fields['value']
        field.setText('1 + 2');field.editingFinished.emit();self.app.processEvents()
        self.assertEqual(self.page.logic.graph.all_nodes()[identity].kind, 'binary')
        self.assertNotIn('value', self.page.property_fields)

    def test_undo_with_focused_pending_scalar_keeps_source_synchronized(self):
        self.select('array');self.page.array_table.item(0, 1).setText('7');self.app.processEvents()
        self.select('number');field = self.page.property_fields['value'];field.setFocus();self.app.processEvents()
        field.selectAll();QTest.keyClicks(field, '9')
        undo = next(button for button in self.page.findChildren(QPushButton) if button.isVisible() and button.text() == '撤销')
        QTest.mouseClick(undo, Qt.LeftButton);self.app.processEvents()
        self.assertEqual(self.page.code.toPlainText(), self.page.logic.source_text)
        self.assertFalse(self.page.has_pending_properties)
        self.assertTrue(self.window.save_current())

    def test_escape_restores_invalid_draft(self):
        self.select('array');self.page.array_table.item(0, 1).setText('bad {');self.app.processEvents()
        self.page.discard_property_edits();self.app.processEvents()
        self.assertEqual(self.page.array_table.item(0, 1).text(), '1')
        self.assertTrue(self.window.save_current())

    def test_pending_changes_to_multiple_fields_are_applied_together(self):
        from tclevel.logic_authoring import set_scalar_field, set_array_values
        number = next(n.id for n in self.page.logic.graph.all_nodes().values() if n.kind == 'number')
        array = next(n.id for n in self.page.logic.graph.all_nodes().values() if n.kind == 'array')
        self.page.queue_property_edit('first value', lambda graph:set_scalar_field(graph, number, 'value', '71'), auto=False)
        self.page.queue_property_edit('second value', lambda graph:set_array_values(graph, array, ['72', '2']), auto=False)
        self.assertTrue(self.page.flush_property_edits())
        self.assertIn('71', self.page.logic.source_text);self.assertIn('72', self.page.logic.source_text)
