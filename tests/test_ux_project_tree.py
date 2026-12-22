import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QPushButton, QDialog, QDialogButtonBox
from tclevel.project import Project, ProjectError
from tclevel.ui.workbench import MainWindow


class ProjectTreeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.root = Path(self.tmp.name)
        for name in ('main', 'a'):
            folder = self.root / 'source' / name;folder.mkdir(parents=True)
            (folder / 'meta.txt').write_text('kind = misc\nsize = 64\n', encoding='utf-8')
        self.project = Project.create(self.root / 'source', self.root / 'project')
        self.window = MainWindow(settings_path=self.root / 'session.json');self.window.load_project(self.project)

    def tearDown(self):
        self.window.discard_on_close = True;self.window.close();self.tmp.cleanup()

    def test_tree_is_compact_and_has_no_permanent_new_level_button(self):
        self.window.show();self.app.processEvents();tree = self.window.tree
        self.assertLessEqual(tree.font().pixelSize(), 12)
        self.assertLessEqual(tree.visualItemRect(tree.topLevelItem(0).child(0)).height(), 26)
        self.assertFalse(any(b.text() == '新建关卡' for b in self.window.tree_panel.findChildren(QPushButton)))

    def test_root_new_submenu_has_level_and_text_formats(self):
        root = self.window.tree.topLevelItem(0);menu = self.window.create_tree_menu(root)
        new = next(a.menu() for a in menu.actions() if a.text() == '新建')
        self.assertEqual([a.text() for a in new.actions()], ['关卡…', '文本文件…', 'Simplex 脚本…', 'ISA 文件…', '汇编文件…'])
        self.assertEqual(self.window.tree.contextMenuPolicy(), Qt.CustomContextMenu)

    def test_right_clicked_level_is_used_even_if_another_level_is_open(self):
        item = self.window.tree.topLevelItem(0).child(1);self.assertEqual(item.data(0, Qt.UserRole), 'a')
        menu = self.window.create_tree_menu(item);new = next(a.menu() for a in menu.actions() if a.text() == '新建')
        with patch.object(self.window, 'new_text_file') as create:
            next(a for a in new.actions() if a.text() == '文本文件…').trigger()
        self.assertEqual(create.call_args.kwargs['identifier'], 'a')
        self.assertEqual(self.window.current_document.id, 'main')

    def test_new_level_action_uses_existing_create_flow(self):
        menu = self.window.create_tree_menu(self.window.tree.topLevelItem(0));new = menu.actions()[0].menu()
        with patch('tclevel.ui.workbench.QInputDialog.getText', return_value=('lesson', True)):
            new.actions()[0].trigger()
        self.assertEqual(self.window.current_document.id, 'lesson')
        self.assertTrue(self.project.file_path('lesson', 'test.si').is_file())

    def tree_action(self, identifier, text):
        root = self.window.tree.topLevelItem(0)
        item = root if identifier is None else next(root.child(i) for i in range(root.childCount()) if root.child(i).data(0, Qt.UserRole) == identifier)
        menu = self.window.create_tree_menu(item)
        self.addCleanup(menu.deleteLater)
        matches = [action for action in menu.actions() if action.text() == text]
        self.assertEqual(len(matches), 1, f'missing tree action: {text}')
        return matches[0]

    def test_delete_uses_right_clicked_level_and_preserves_other_tabs(self):
        self.project.create_level('b', 'B');self.window.refresh_tree()
        for identifier in ('a', 'b', 'main'):self.window.open_level(identifier)
        self.window.tab_menus.pin_level('b', True)
        action = self.tree_action('a', '删除关卡…')
        from tclevel.ui.workbench import QMessageBox
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes) as confirm:
            action.trigger()
        self.assertIn('a', confirm.call_args.args[2])
        self.assertFalse((self.project.campaign / 'a').exists())
        self.assertEqual(self.window.current_document.id, 'main')
        self.assertEqual(self.window.tab_menus.level_ids(), ['main', 'b'])
        self.assertIn('b', self.window.tab_menus.pinned_levels)
        recovery = next((self.project.root / '.editor/recovery').glob('*/level'))
        self.assertTrue((recovery / 'meta.txt').is_file())

    def test_cancel_delete_does_not_change_project(self):
        from tclevel.ui.workbench import QMessageBox
        action = self.tree_action('a', '删除关卡…')
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Cancel):action.trigger()
        self.assertTrue((self.project.campaign / 'a').is_dir())
        self.assertFalse((self.project.root / '.editor/recovery').exists())

    def test_delete_current_level_returns_to_main(self):
        from tclevel.ui.workbench import QMessageBox
        self.window.open_level('a')
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):self.window.delete_current_level()
        self.assertFalse((self.project.campaign / 'a').exists())
        self.assertEqual(self.window.current_document.id, 'main')

    def test_protected_levels_have_disabled_delete_with_reason(self):
        self.project.config['compatibility'] = {'required_levels': ['a']}
        for identifier in ('main', 'a'):
            action = self.tree_action(identifier, '删除关卡…')
            self.assertFalse(action.isEnabled());self.assertTrue(action.toolTip())
        root_menu = self.window.create_tree_menu(self.window.tree.topLevelItem(0))
        self.assertNotIn('删除关卡…', [a.text() for a in root_menu.actions()])

    def test_delete_stops_when_pending_edits_cannot_be_saved(self):
        from tclevel.ui.workbench import QMessageBox
        action = self.tree_action('a', '删除关卡…')
        with patch.object(self.window, 'flush_pending_properties', return_value=False), patch.object(QMessageBox, 'question') as confirm:
            action.trigger()
        confirm.assert_not_called();self.assertTrue((self.project.campaign / 'a').is_dir())

    def test_stale_menu_cannot_delete_from_another_project(self):
        from tclevel.ui.workbench import QMessageBox
        action = self.tree_action('a', '删除关卡…')
        other = Project.create(self.root / 'source', self.root / 'other')
        self.window.load_project(other)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes) as confirm:action.trigger()
        confirm.assert_not_called()
        self.assertTrue((self.project.campaign / 'a').is_dir());self.assertTrue((other.campaign / 'a').is_dir())

    def test_restore_is_available_on_tree_and_recovers_deleted_level(self):
        from tclevel.ui.workbench import QMessageBox
        action = self.tree_action('a', '删除关卡…')
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):action.trigger()
        action = self.tree_action(None, '恢复已删除关卡…')
        with patch('tclevel.ui.workbench.QInputDialog.getItem', side_effect=lambda *args: (args[3][0], True)):action.trigger()
        self.assertTrue((self.project.campaign / 'a' / 'meta.txt').is_file())
        self.assertEqual(self.window.current_document.id, 'a')

    def test_cancel_save_preserves_unsaved_text_and_target(self):
        from tclevel.ui.workbench import QMessageBox
        draft = self.window.current_document.text_document('notes.txt');draft.set_text('pending notes')
        action = self.tree_action('a', '删除关卡…')
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Cancel) as confirm:action.trigger()
        self.assertEqual(confirm.call_count, 1);self.assertEqual(confirm.call_args.args[1], '保存后管理关卡')
        self.assertEqual(draft.text, 'pending notes');self.assertTrue(draft.dirty)
        self.assertTrue((self.project.campaign / 'a').is_dir())

    def test_delete_preserves_unsaved_ui_editor_view_preferences(self):
        from tclevel.ui.workbench import QMessageBox
        self.window.pages.setCurrentWidget(self.window.designer)
        self.window.designer.source_toggle.setChecked(True)
        self.assertTrue(self.window.model.views['ui_editor']['source_visible'])
        action = self.tree_action('a', '删除关卡…')
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):action.trigger()
        self.assertIs(self.window.pages.currentWidget(), self.window.designer)
        self.assertTrue(self.window.designer.source_toggle.isChecked())
        self.assertTrue(self.window.model.views['ui_editor']['source_visible'])

    def test_delete_cleans_map_reference_and_restore_recovers_it(self):
        from tclevel.ui.workbench import QMessageBox
        document = self.window.current_document
        document.circuit.add(59, 0, 0, user_label='a')
        self.assertTrue(self.window.save_all())
        original = self.project.read_file('main', 'circuit.data')
        action = self.tree_action('a', '删除关卡…')
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes) as confirm:action.trigger()
        self.assertIn('main', confirm.call_args.args[2])
        self.assertFalse(any(c.user_label == 'a' for c in self.window.current_document.circuit.data.components))
        action = self.tree_action(None, '恢复已删除关卡…')
        with patch('tclevel.ui.workbench.QInputDialog.getItem', side_effect=lambda *args: (args[3][0], True)):action.trigger()
        self.assertEqual(self.project.read_file('main', 'circuit.data'), original)

    def test_project_switch_during_confirmation_cannot_delete(self):
        from tclevel.ui.workbench import QMessageBox
        action = self.tree_action('a', '删除关卡…')
        other = Project.create(self.root / 'source', self.root / 'other')
        def switch(*args):
            self.window.load_project(other)
            return QMessageBox.Yes
        with patch.object(QMessageBox, 'question', side_effect=switch):action.trigger()
        self.assertTrue((self.project.campaign / 'a').is_dir());self.assertTrue((other.campaign / 'a').is_dir())

    def test_new_text_file_opens_selected_level_and_saves(self):
        self.window.create_level_text_file('a', '说明.txt')
        self.assertEqual(self.window.current_document.id, 'a')
        self.assertIs(self.window.pages.currentWidget(), self.window.file_editor)
        self.assertEqual(self.window.file_editor.current_relative, '说明.txt')
        self.assertEqual(self.project.read_file('a', '说明.txt'), b'')
        self.window.file_editor.editor.setPlainText('notes\n');self.assertTrue(self.window.save_current())
        self.assertEqual(self.project.read_file('a', '说明.txt'), b'notes\n')
        self.assertFalse((self.root / 'source' / 'a' / '说明.txt').exists())

    def test_duplicate_and_buffered_draft_are_not_overwritten(self):
        self.window.create_level_text_file('main', 'notes.txt')
        self.project.file_path('main', 'notes.txt').write_bytes(b'existing')
        with self.assertRaises(ProjectError):self.project.create_text_file('main', 'notes.txt')
        self.assertEqual(self.project.read_file('main', 'notes.txt'), b'existing')
        draft = self.window.current_document.text_document('default.isa');draft.set_text('// draft')
        with self.assertRaises(ProjectError):self.window.create_level_text_file('main', 'default.isa')
        self.assertEqual(draft.text, '// draft');self.assertFalse(draft.path.exists())

    def test_clean_optional_file_buffer_can_be_created_and_saved(self):
        self.window.file_editor.select_file('default.isa')
        self.window.create_level_text_file('main', 'default.isa')
        self.window.file_editor.editor.setPlainText('// ISA\n')
        self.assertTrue(self.window.save_current())
        self.assertEqual(self.project.read_file('main', 'default.isa'), b'// ISA\n')

    @unittest.skipUnless(os.name == 'nt', 'Windows filenames are case insensitive')
    def test_case_variant_cannot_create_over_pending_draft(self):
        draft = self.window.current_document.text_document('default.isa');draft.set_text('// pending')
        with self.assertRaises(ProjectError):self.window.create_level_text_file('main', 'DEFAULT.ISA')
        self.assertFalse(draft.path.exists());self.assertEqual(draft.text, '// pending')
        self.assertTrue(self.window.save_current())

    def test_externally_deleted_cached_file_is_not_recreated_with_stale_baseline(self):
        self.project.write_file('main', 'notes.txt', b'old text')
        document = self.window.current_document;cached = document.text_document('notes.txt');cached.path.unlink()
        with self.assertRaises(ProjectError):self.window.create_level_text_file('main', 'notes.txt')
        self.assertEqual(cached.text, 'old text');self.assertFalse(cached.path.exists())

    def test_new_level_does_not_create_when_pending_properties_cannot_commit(self):
        with patch('tclevel.ui.workbench.QInputDialog.getText', return_value=('lesson', True)), patch.object(self.window, 'flush_pending_properties', return_value=False):
            self.window.new_level()
        self.assertFalse((self.project.campaign / 'lesson').exists())

    def test_invalid_filenames_do_not_escape_or_create_files(self):
        for name in ('../outside.txt', 'x/y.txt', 'C:\\outside.txt', '', 'NUL.txt', 'trailing.', 'bad?.txt'):
            with self.subTest(name=name), self.assertRaises(ProjectError):self.project.create_text_file('a', name)

    def test_file_dialog_can_choose_target_and_cancel_without_creating(self):
        from tclevel.ui.workbench import NewTextFileDialog
        dialog = NewTextFileDialog(self.project, 'a', 'default.isa', self.window)
        self.assertEqual(dialog.level.currentData(), 'a');self.assertEqual(dialog.filename.text(), 'default.isa')
        dialog.filename.setText('../bad.txt');self.assertFalse(dialog.buttons.button(QDialogButtonBox.Ok).isEnabled())
        QTimer.singleShot(0, lambda: QApplication.activeModalWidget().reject())
        self.window.new_text_file(identifier='a')
        self.assertFalse(self.project.file_path('a', 'new_file.txt').exists());dialog.close()
