import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tclevel.exporting import apply_unlock_rule
from tclevel.metadata import MetaDocument, NativeMap, Symbol
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow


class BudgetValidationUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.root = Path(self.tmp.name)
        self.project = Project.create_blank(self.root / 'project')
        for identifier in ('a', 'b'):
            self.project.create_level(identifier, f'关卡 {identifier}')
            metadata = MetaDocument.parse(self.project.read_file(identifier, 'meta.txt').decode('utf-8'))
            metadata.set('modify_component_budget', NativeMap())
            self.project.write_file(identifier, 'meta.txt', metadata.render().encode('utf-8'))
        self.window = MainWindow(settings_path=self.root / 'session.json');self.window.load_project(self.project)

    def tearDown(self):
        self.window.discard_on_close = True;self.window.close();self.window.deleteLater();self.app.processEvents();self.tmp.cleanup()

    def warnings(self):
        tree = self.window.problems
        return [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount()) if tree.topLevelItem(i).data(0, Qt.UserRole) == 'component_budget']

    def test_save_current_succeeds_and_checks_unopened_levels(self):
        self.window.current_document.text_document('notes.txt').set_text('saved despite budget warnings')
        self.assertTrue(self.window.save_current())
        self.assertEqual(self.project.read_file('main', 'notes.txt'), b'saved despite budget warnings')
        self.assertEqual(set(self.warnings()), {'a', 'b'})
        self.assertFalse(self.window.problem_dock.isHidden())
        self.assertEqual(self.window.current_document.id, 'main')

    def test_save_all_keeps_empty_budget_and_only_warns(self):
        self.window.open_level('a');self.window.current_document.text_document('notes.txt').set_text('notes')
        self.assertTrue(self.window.save_all());self.assertEqual(set(self.warnings()), {'a', 'b'})
        metadata = MetaDocument.parse(self.project.read_file('a', 'meta.txt').decode('utf-8'))
        self.assertIn('modify_component_budget', metadata.entries);self.assertFalse(metadata.get('modify_component_budget'))
        self.assertEqual(self.project.read_file('a', 'notes.txt'), b'notes')

    def test_save_check_uses_pending_metadata_from_other_open_documents(self):
        document = self.window.model.document('a')
        document.set_metadata('modify_component_budget', NativeMap({Symbol('com_on'): -1}))
        self.assertTrue(self.window.save_current())
        self.assertEqual(self.warnings(), ['b']);self.assertTrue(document.dirty)
        self.assertNotIn('com_on', self.project.read_file('a', 'meta.txt').decode('utf-8'))

    def test_hidden_component_bar_and_inherited_unlock_clear_warnings(self):
        self.assertTrue(self.window.save_all())
        self.window.model.document('a').set_metadata('no_controls', True)
        self.window.model.document('a').set_metadata('next_level', 'b')
        self.window.model.document('a').set_metadata('unlocks_components', [Symbol('com_nand_bit')])
        self.assertTrue(self.window.save_all());self.assertEqual(self.warnings(), [])

    def test_export_stops_before_compilation_and_publishing(self):
        target = self.root / 'export'
        with patch('tclevel.ui.workbench.BlueprintExportJob') as job:
            self.window.start_blueprint_export(target, allow_unchecked=True)
        job.assert_not_called();self.assertFalse(target.exists())
        self.assertEqual(set(self.warnings()), {'a', 'b'})
        self.assertIn('拒绝导出', self.window.statusBar().currentMessage())

    def test_tab_save_checks_all_levels_too(self):
        self.window.open_level('a')
        self.window.current_document.text_document('notes.txt').set_text('tab save')
        self.window.tab_menus.save_level('a')
        self.assertEqual(self.project.read_file('a', 'notes.txt'), b'tab save')
        self.assertEqual(set(self.warnings()), {'a', 'b'})

    def test_pending_map_and_unlock_edits_are_used_together(self):
        self.window.model.document('nand_gate').set_metadata('unlocks_components', [Symbol('com_on')])
        apply_unlock_rule(self.window.current_document.circuit, 'a', 'single', ['nand_gate'])
        self.window.check_component_budgets()
        self.assertEqual(self.warnings(), ['b'])

    def test_warning_activation_opens_the_matching_budget_page(self):
        self.window.save_current();item = self.window.problems.topLevelItem(0)
        self.window.problems.itemActivated.emit(item, 0)
        self.assertEqual(self.window.current_document.id, item.text(0))
        self.assertIs(self.window.pages.currentWidget(), self.window.properties)
        self.assertEqual(self.window.properties.tabs.currentIndex(), 1)

    def test_changing_projects_clears_old_budget_warnings(self):
        self.window.save_current();self.assertEqual(len(self.warnings()), 2)
        other = Project.create_blank(self.root / 'other')
        self.window.load_project(other)
        self.assertEqual(self.warnings(), [])

    def live_update(self):QTest.qWait(250);self.app.processEvents()

    def test_budget_fix_and_undo_redo_update_live_without_saving(self):
        self.window.check_component_budgets();self.window.open_level('a')
        properties=self.window.properties
        properties.set_field('modify_component_budget',NativeMap({Symbol('com_nand_bit'):-1}))
        self.live_update();self.assertEqual(self.warnings(),['b'])
        self.assertTrue(self.window.current_document.dirty)
        properties.undo();self.live_update();self.assertEqual(set(self.warnings()),{'a','b'})
        properties.redo();self.live_update();self.assertEqual(self.warnings(),['b'])

    def test_pending_map_changes_update_live_without_save_or_manual_check(self):
        self.window.check_component_budgets()
        self.window.model.document('nand_gate').set_metadata('unlocks_components',[Symbol('com_nand_bit')])
        apply_unlock_rule(self.window.current_document.circuit,'a','single',['nand_gate'])
        self.window.circuit_view.changed.emit()
        self.live_update();self.assertEqual(self.warnings(),['b'])

    def test_live_parse_failure_and_repair_replace_stale_problems(self):
        self.window.check_component_budgets();self.window.open_level('a')
        editor=self.window.properties.source_editor;valid=editor.toPlainText()
        editor.setPlainText('kind = [')
        self.live_update()
        self.assertEqual(self.warnings(),[])
        self.assertTrue(any('检查未完成' in self.window.problems.topLevelItem(i).text(1)
                            for i in range(self.window.problems.topLevelItemCount())))
        self.assertNotIn('保存已完成',self.window.problems.topLevelItem(0).text(1))
        editor.setPlainText(valid);self.live_update()
        self.assertEqual(set(self.warnings()),{'a','b'})
        self.assertEqual(self.window.problems.topLevelItemCount(),2)

    def test_old_operation_error_is_removed_on_subsequent_edit(self):
        self.window.show_error('过去的导出错误','导出');self.window.open_level('a')
        self.window.properties.set_field('modify_component_budget',NativeMap({Symbol('com_nand_bit'):-1}))
        self.live_update()
        self.assertEqual(self.warnings(),['b'])
        self.assertNotIn('过去的导出错误',[self.window.problems.topLevelItem(i).text(1)
                                         for i in range(self.window.problems.topLevelItemCount())])

    def test_live_updates_do_not_open_closed_problem_panel(self):
        self.window.problem_dock.hide();self.window.open_level('a')
        self.window.properties.set_field('no_controls',True);self.live_update()
        self.assertEqual(self.warnings(),['b']);self.assertTrue(self.window.problem_dock.isHidden())

    def test_document_parse_error_remains_until_its_source_is_repaired(self):
        self.window.open_level('a');document=self.window.current_document
        document.text_document('ui.txt').set_text('bad = [')
        self.window.show_error('UI 解析错误','ui.txt:1')
        self.window.properties.set_field('title','Changed title');self.live_update()
        self.assertTrue(any(self.window.problems.topLevelItem(i).text(0).startswith('ui.txt')
                            for i in range(self.window.problems.topLevelItemCount())))
        document.text_document('ui.txt').set_text('');self.window.changed();self.live_update()
        self.assertFalse(any(self.window.problems.topLevelItem(i).text(0).startswith('ui.txt')
                             for i in range(self.window.problems.topLevelItemCount())))

    def test_project_switch_cancels_queued_old_problems_and_clears_status(self):
        self.window.check_component_budgets();self.window.changed()
        other=Project.create_blank(self.root/'other-queued')
        self.window.load_project(other);self.live_update()
        self.assertEqual(self.window.problems.topLevelItemCount(),0)
        self.assertNotIn('缺少可用基础元件',self.window.statusBar().currentMessage())

    def test_new_error_does_not_erase_unrepaired_error_in_another_file(self):
        self.window.open_level('a');document=self.window.current_document
        valid=document.text_document('meta.txt').text
        document.text_document('ui.txt').set_text('bad = [')
        self.window.show_error('UI 解析错误','ui.txt:1')
        self.window.properties.source_editor.setPlainText('kind = [');self.live_update()
        locations=[self.window.problems.topLevelItem(i).text(0) for i in range(self.window.problems.topLevelItemCount())]
        self.assertTrue(any(location.startswith('ui.txt:') for location in locations))
        self.assertTrue(any(location.startswith('meta.txt:') for location in locations))
        self.window.show_error('导出失败','导出')
        self.window.properties.source_editor.setPlainText(valid);self.live_update()
        locations=[self.window.problems.topLevelItem(i).text(0) for i in range(self.window.problems.topLevelItemCount())]
        self.assertTrue(any(location.startswith('ui.txt:') for location in locations))
        self.assertFalse(any(location.startswith('meta.txt:') for location in locations))

    def test_discarding_unsaved_budget_changes_restores_live_warning(self):
        from tclevel.ui.workbench import QMessageBox
        self.window.open_level('a');self.window.properties.set_field('no_controls',True)
        self.live_update();self.assertEqual(self.warnings(),['b'])
        with patch('tclevel.ui.workbench.QMessageBox.question',return_value=QMessageBox.Discard):
            self.assertTrue(self.window.close_document('a'))
        self.live_update();self.assertEqual(set(self.warnings()),{'a','b'})
