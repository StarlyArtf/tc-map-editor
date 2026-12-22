import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QAbstractSpinBox
from tclevel.project import Project, ProjectError
from tclevel.workspace import Workspace
from tclevel.metadata import MetaDocument, NativeMap, Symbol
from tclevel.exporting import export_campaign
from tclevel.ui.properties import LevelProperties


class BudgetDefaultsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.root = Path(self.tmp.name)
        self.project = Project.create_blank(self.root / 'project')
        self.project.config['compatibility']['template']='vanilla-2.1.334-minimal-v2'
        # Exercise editable quantities and legacy defaults with explicit ON/OFF.
        for identifier in ('nand_gate','not_gate'):
            meta=MetaDocument.parse(self.project.read_file(identifier,'meta.txt').decode('utf-8'))
            meta.set('no_controls',False);meta.set('kind',Symbol('combinational'))
            if identifier=='not_gate':meta.set('complete_on_load',True)
            meta.set('modify_component_budget',NativeMap({Symbol('com_off'):-1,Symbol('com_on'):-1}))
            self.project.write_file(identifier,'meta.txt',meta.render().encode('utf-8'))
        self.properties = LevelProperties();self.workspace = Workspace(self.project)

    def tearDown(self):
        self.properties.close();self.properties.deleteLater();self.app.processEvents();self.tmp.cleanup()

    def load(self, identifier='nand_gate'):
        self.workspace = Workspace(self.project)
        document = self.workspace.document(identifier)
        self.properties.load_document(document, self.workspace)
        return document

    def write_budget(self, available=None, adjustment=None):
        metadata = MetaDocument.parse(self.project.read_file('nand_gate', 'meta.txt').decode('utf-8'))
        for field, value in [('components_available', available), ('modify_component_budget', adjustment)]:
            if value is None:metadata.remove(field)
            else:metadata.set(field, NativeMap({Symbol(key): quantity for key, quantity in value.items()}))
        self.project.write_file('nand_gate', 'meta.txt', metadata.render().encode('utf-8'))

    def rows(self):
        table = self.properties.budget_table
        return {table.cellWidget(row, 0).currentData(): table.cellWidget(row, 1).value() for row in range(table.rowCount())}

    def test_new_template_shows_inherited_budget_without_on_off_or_dirtying_document(self):
        self.project=Project.create_blank(self.root/'fresh-template')
        for identifier in ('nand_gate', 'not_gate','foundry','sandbox'):
            with self.subTest(identifier=identifier):
                document = self.load(identifier)
                self.assertEqual(self.properties.budget_mode.currentData(), 'modify_component_budget')
                self.assertEqual(self.rows(), {})
                self.assertNotIn('导出时',self.properties.budget_note.text())
                self.assertFalse(document.dirty)

    def test_unlimited_quantities_display_as_unlimited(self):
        self.load()
        self.properties.budget_mode.setCurrentIndex(self.properties.budget_mode.findData('modify_component_budget'))
        self.assertEqual(self.properties.budget_table.rowCount(), 2)
        for row in range(2):self.assertEqual(self.properties.budget_table.cellWidget(row, 1).text(), '不限')

    def test_quantity_uses_plain_text_input_without_stepper(self):
        self.load();field = self.properties.budget_table.cellWidget(0, 1)
        self.assertIsInstance(field, QLineEdit);self.assertNotIsInstance(field, QAbstractSpinBox)
        QTest.keyClick(field, Qt.Key_Up);QTest.keyClick(field, Qt.Key_Down)
        self.assertEqual(field.text(), '不限')

    def test_focusing_default_quantity_without_editing_does_not_write_budget(self):
        self.write_budget();document = self.load()
        self.properties.budget_table.cellWidget(0, 1).editingFinished.emit()
        self.assertIsNone(document.metadata.get('modify_component_budget'))
        self.assertFalse(document.dirty)

    def test_text_quantities_apply_immediately_and_preserve_zero_and_unlimited(self):
        document = self.load();field = self.properties.budget_table.cellWidget(0, 1)
        self.assertIsInstance(field, QLineEdit)
        for text, value in [('12', 12), ('0', 0), ('-1', -1), ('不限', -1), ('2147483647', 2147483647)]:
            with self.subTest(text=text):
                field.setText(text)
                self.assertEqual(document.metadata.get('modify_component_budget')['com_off'], value)
                self.assertTrue(self.properties.flush_pending_numbers())

    def test_invalid_quantity_keeps_metadata_and_blocks_save_until_corrected(self):
        document = self.load();field = self.properties.budget_table.cellWidget(0, 1)
        self.assertIsInstance(field, QLineEdit)
        original = document.text_document('meta.txt').text
        for text in ('', '-', '-2', '1.5', 'invalid', '2147483648'):
            with self.subTest(text=text):
                field.setText(text)
                self.assertEqual(document.text_document('meta.txt').text, original)
                self.assertTrue(self.properties.has_pending_numbers)
                self.assertFalse(self.properties.flush_pending_numbers())
                self.assertTrue(self.properties.error_label.text())
        field.setText('3')
        self.assertTrue(self.properties.flush_pending_numbers());self.assertFalse(self.properties.has_pending_numbers)
        self.assertEqual(document.metadata.get('modify_component_budget')['com_off'], 3)
        self.assertEqual(self.properties.error_label.text(), '')

    def test_switching_budget_type_cannot_discard_invalid_quantity(self):
        self.load();field = self.properties.budget_table.cellWidget(0, 1);field.setText('bad')
        mode = self.properties.budget_mode;mode.setCurrentIndex(mode.findData('components_available'))
        self.assertEqual(mode.currentData(), 'modify_component_budget')
        self.assertIs(self.properties.budget_table.cellWidget(0, 1), field)
        self.assertEqual(field.text(), 'bad');self.assertFalse(self.properties.flush_pending_numbers())
        field.setText('5');mode.setCurrentIndex(mode.findData('components_available'))
        self.assertEqual(mode.currentData(), 'components_available')

    def test_related_property_refreshes_keep_invalid_quantity(self):
        self.write_budget();document = self.load()
        field = self.properties.budget_table.cellWidget(0, 1);field.setText('bad')
        self.properties.flags['no_controls'].setChecked(True)
        self.properties.kind_field.setCurrentIndex(self.properties.kind_field.findData('foundry'))
        self.properties.refresh_form()
        self.assertIs(self.properties.budget_table.cellWidget(0, 1), field)
        self.assertEqual(field.text(), 'bad');self.assertTrue(self.properties.has_pending_numbers)
        self.assertFalse(self.properties.flush_pending_numbers())
        self.assertIsNone(document.metadata.get('modify_component_budget'))

    def test_invalid_quantity_blocks_workbench_save_and_level_switch(self):
        from tclevel.ui.workbench import MainWindow
        window = MainWindow(settings_path=self.root / 'session.json')
        try:
            window.load_project(self.project);window.open_level('nand_gate')
            field = window.properties.budget_table.cellWidget(0, 1)
            self.assertIsInstance(field, QLineEdit);field.setText('bad')
            self.assertFalse(window.save_all());window.open_level('main')
            self.assertEqual(window.current_document.id, 'nand_gate');self.assertEqual(field.text(), 'bad')
            field.setText('7');self.assertTrue(window.save_all());window.open_level('main')
            self.assertEqual(window.current_document.id, 'main')
            meta = MetaDocument.parse(self.project.read_file('nand_gate', 'meta.txt').decode('utf-8'))
            self.assertEqual(meta.get('modify_component_budget')['com_off'], 7)
        finally:
            window.discard_on_close = True;window.close();window.deleteLater();self.app.processEvents()

    def test_legacy_template_previews_export_defaults_without_rewriting_source(self):
        self.write_budget();before = self.project.read_file('nand_gate', 'meta.txt')
        document = self.load()
        self.assertEqual(self.properties.budget_mode.currentData(), 'modify_component_budget')
        self.assertEqual(self.rows(), {'com_off': -1, 'com_on': -1})
        self.assertIn('导出时', self.properties.budget_note.text())
        self.assertFalse(document.dirty);self.assertEqual(self.project.read_file('nand_gate', 'meta.txt'), before)
        exported = export_campaign(self.project, self.root / 'export')
        metadata = MetaDocument.parse((exported / 'nand_gate/meta.txt').read_text(encoding='utf-8'))
        self.assertEqual(self.rows(), metadata.get('modify_component_budget'))

    def test_editing_a_default_preview_creates_an_explicit_budget(self):
        self.write_budget();document = self.load()
        self.assertEqual(self.properties.budget_table.rowCount(), 2)
        self.properties.budget_table.cellWidget(0, 1).setValue(3)
        self.assertEqual(document.metadata.get('modify_component_budget'), {'com_off': 3, 'com_on': -1})
        self.assertTrue(document.dirty)
        self.properties.refresh_form()
        self.assertNotIn('导出时', self.properties.budget_note.text())

    def test_explicit_available_budget_is_shown_and_preserved(self):
        self.write_budget(available={'com_on': 0, 'com_nand_bit': 3})
        document = self.load()
        self.assertEqual(self.properties.budget_mode.currentData(), 'components_available')
        self.assertEqual(self.rows(), {'com_on': 0, 'com_nand_bit': 3});self.assertFalse(document.dirty)

    def test_explicit_empty_budgets_are_not_replaced_with_defaults(self):
        for field in ('available', 'adjustment'):
            with self.subTest(field=field):
                self.write_budget(**{field: {}});document = self.load()
                self.assertEqual(self.rows(), {})
                self.assertNotIn('导出时', self.properties.budget_note.text());self.assertFalse(document.dirty)

    def test_map_and_hidden_control_levels_do_not_get_preview_defaults(self):
        for identifier in ('main', 'introduction'):
            with self.subTest(identifier=identifier):
                self.load(identifier)
                self.assertEqual(self.rows(), {})

    def test_map_still_has_no_defaults_when_controls_are_visible(self):
        metadata = MetaDocument.parse(self.project.read_file('main', 'meta.txt').decode('utf-8'))
        metadata.set('no_controls', False)
        self.project.write_file('main', 'meta.txt', metadata.render().encode('utf-8'))
        self.load('main');self.assertEqual(self.rows(), {})
        with self.assertRaisesRegex(ProjectError, 'main.*基础元件'):export_campaign(self.project, self.root / 'export')
        from tclevel.compatibility import compatibility_export_overrides
        self.assertNotIn(('main', 'meta.txt'), compatibility_export_overrides(self.project, {}))

    def test_imported_project_does_not_get_template_defaults(self):
        self.write_budget();self.project.config.pop('compatibility')
        document = self.load()
        self.assertEqual(self.properties.budget_mode.currentData(), 'modify_component_budget')
        self.assertEqual(self.rows(), {});self.assertFalse(document.dirty)

    def test_user_can_still_inspect_empty_alternative_budget(self):
        self.load();mode = self.properties.budget_mode
        mode.setCurrentIndex(mode.findData('components_available'))
        self.properties.refresh_form()
        self.assertEqual(mode.currentData(), 'components_available');self.assertEqual(self.rows(), {})

    def test_default_preview_updates_immediately_when_controls_are_hidden(self):
        self.write_budget();self.load()
        self.assertEqual(len(self.rows()), 2)
        self.properties.flags['no_controls'].setChecked(True)
        self.assertEqual(self.rows(), {});self.assertNotIn('导出时', self.properties.budget_note.text())
        self.properties.flags['no_controls'].setChecked(False)
        self.assertEqual(self.rows(), {'com_off': -1, 'com_on': -1})

    def test_default_preview_updates_immediately_when_level_kind_changes(self):
        self.write_budget();self.load()
        mode = self.properties.budget_mode;kind = self.properties.kind_field
        kind.setCurrentIndex(kind.findData('foundry'))
        self.assertEqual(self.rows(), {});self.assertNotIn('导出时', self.properties.budget_note.text())
        kind.setCurrentIndex(kind.findData('combinational'))
        self.assertEqual(self.rows(), {'com_off': -1, 'com_on': -1})
        mode.setCurrentIndex(mode.findData('components_available'))
        kind.setCurrentIndex(kind.findData('sequential'))
        self.assertEqual(mode.currentData(), 'components_available');self.assertEqual(self.rows(), {})

    def test_switching_levels_selects_the_new_levels_budget(self):
        self.project.create_level('lesson', 'Lesson')
        self.load('main');self.properties.load_document(self.workspace.document('lesson'), self.workspace)
        self.assertEqual(self.properties.budget_mode.currentData(), 'modify_component_budget')
        self.assertEqual(self.rows(), {})

    def test_scaled_budget_rows_fit_their_controls(self):
        from tclevel.ui.workbench import MainWindow
        window = MainWindow(settings_path=self.root / 'session.json')
        try:
            window.load_project(self.project);window.open_level('nand_gate')
            window.pages.setCurrentWidget(window.properties);window.properties.tabs.setCurrentIndex(1)
            window.show();window.appearance.change('dark', 150);self.app.processEvents()
            table = window.properties.budget_table
            for row in range(table.rowCount()):
                for column in range(2):self.assertGreaterEqual(table.rowHeight(row), table.cellWidget(row, column).sizeHint().height())
        finally:
            window.discard_on_close = True;window.close();window.deleteLater();self.app.processEvents()
