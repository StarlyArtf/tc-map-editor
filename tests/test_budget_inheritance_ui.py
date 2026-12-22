import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox
from tclevel.codec import decode_circuit, encode_circuit
from tclevel.circuit import CircuitDocument
from tclevel.exporting import apply_unlock_rule, export_campaign
from tclevel.metadata import MetaDocument, NativeMap, Symbol
from tclevel.project import Project
from tclevel.ui.properties import LevelProperties
from tclevel.workspace import Workspace


class BudgetInheritanceUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.root = Path(self.tmp.name)
        self.project = Project.create_blank(self.root / 'project')
        self.project.create_level('lesson', 'Lesson')
        board = CircuitDocument(decode_circuit(self.project.read_file('main', 'circuit.data')))
        apply_unlock_rule(board, 'lesson', 'single', ['nand_gate'])
        self.project.write_file('main', 'circuit.data', encode_circuit(board.data))
        self.workspace = Workspace(self.project);self.document = self.workspace.document('lesson')
        self.properties = LevelProperties();self.properties.load_document(self.document, self.workspace)

    def tearDown(self):
        self.properties.close();self.properties.deleteLater();self.app.processEvents();self.tmp.cleanup()

    def override_control(self):
        self.properties.tabs.setCurrentIndex(1);self.properties.resize(1050, 800)
        self.properties.show();self.app.processEvents()
        controls = [box for box in self.properties.findChildren(QCheckBox) if box.accessibleName() == '覆盖前置解锁元件']
        self.assertEqual(len(controls), 1, '预算表单必须明确区分继承与覆盖')
        return controls[0]

    def click_override(self, control):
        QTest.mouseClick(control, Qt.LeftButton, pos=QPoint(8, control.height() // 2))

    def load_override(self, values):
        self.document.set_metadata('components_available', NativeMap({Symbol(k): v for k, v in values.items()}))
        self.properties.refresh_form()

    def test_submitting_unconfigured_empty_table_does_not_disable_inherited_components(self):
        mode = self.properties.budget_mode
        mode.setCurrentIndex(mode.findData('components_available'))
        self.properties.apply_budget()
        self.assertIsNone(self.document.metadata.get('components_available'))
        self.assertFalse(self.document.dirty)

    def test_deleting_without_a_selected_row_does_not_create_an_empty_override(self):
        mode = self.properties.budget_mode
        mode.setCurrentIndex(mode.findData('components_available'))
        self.properties.remove_budget_row()
        self.assertIsNone(self.document.metadata.get('components_available'))
        self.assertFalse(self.document.dirty)

    def test_unconfigured_level_opens_in_inheritance_mode(self):
        self.project.config.pop('compatibility')
        self.document.metadata.remove('modify_component_budget')
        self.document.text_document('meta.txt').set_text(self.document.metadata.render())
        self.document.save()
        self.properties.load_document(None)
        self.properties.load_document(self.document, self.workspace)
        self.assertEqual(self.properties.budget_mode.currentData(), 'modify_component_budget')
        self.assertFalse(self.override_control().isChecked())
        self.assertFalse(self.document.dirty)

    def test_turning_off_override_restores_inheritance_and_survives_export(self):
        self.document.set_metadata('modify_component_budget', NativeMap({Symbol('com_on'): 3}))
        self.load_override({'com_nor_bit': -1})
        control = self.override_control();self.assertTrue(control.isChecked())
        self.click_override(control)
        self.assertIsNone(self.document.metadata.get('components_available'))
        self.assertEqual(self.document.metadata.get('modify_component_budget'), {'com_on': 3})
        self.document.save()
        exported = export_campaign(self.project, self.root / 'export')
        meta = MetaDocument.parse((exported / 'lesson/meta.txt').read_text(encoding='utf-8'))
        self.assertIsNone(meta.get('components_available'))
        self.assertEqual(meta.get('modify_component_budget'), {'com_on': 3})

    def test_existing_empty_override_is_preserved_until_explicitly_disabled(self):
        self.load_override({});self.document.save()
        control = self.override_control()
        self.assertTrue(control.isChecked());self.assertFalse(self.document.dirty)
        self.properties.refresh_form()
        self.assertEqual(self.document.metadata.get('components_available'), [])
        self.click_override(control)
        self.assertIsNone(self.document.metadata.get('components_available'))

    def test_explicitly_enabling_override_can_disable_all_components(self):
        control = self.override_control();self.assertFalse(control.isChecked())
        self.click_override(control)
        self.assertEqual(self.document.metadata.get('components_available'), [])
        self.assertEqual(self.properties.budget_mode.currentData(), 'components_available')
        self.assertIn('空清单', self.properties.budget_note.text())

    def test_empty_override_keeps_existing_adjustments_effective(self):
        self.document.set_metadata('modify_component_budget', NativeMap({Symbol('com_on'): 3}))
        self.properties.refresh_form()
        control = self.override_control();self.click_override(control)
        self.assertEqual(self.document.metadata.get('components_available'), [])
        self.assertEqual(self.document.metadata.get('modify_component_budget'), {'com_on': 3})
        self.assertIn('仍会应用', self.properties.budget_note.text())
        self.document.save()
        exported = export_campaign(self.project, self.root / 'export')
        meta = MetaDocument.parse((exported / 'lesson/meta.txt').read_text(encoding='utf-8'))
        self.assertEqual(meta.get('components_available'), [])
        self.assertEqual(meta.get('modify_component_budget'), {'com_on': 3})

    def test_invalid_quantity_blocks_override_toggle_without_discarding_edit(self):
        self.document.set_metadata('modify_component_budget', NativeMap({Symbol('com_on'): 3}))
        self.properties.refresh_form()
        field = self.properties.budget_table.cellWidget(0, 1);field.setText('bad')
        control = self.override_control();self.click_override(control)
        self.assertFalse(control.isChecked())
        self.assertIsNone(self.document.metadata.get('components_available'))
        self.assertIs(self.properties.budget_table.cellWidget(0, 1), field)
        self.assertEqual(field.text(), 'bad');self.assertFalse(self.properties.flush_pending_numbers())


if __name__ == '__main__':unittest.main()
