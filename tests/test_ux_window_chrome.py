import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow


class WindowChromeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.root = Path(self.tmp.name)
        for name in ('main', 'a'):
            folder = self.root / 'source' / name;folder.mkdir(parents=True)
            (folder / 'meta.txt').write_text('kind = misc\nsize = 64\n', encoding='utf-8')
        self.project = Project.create(self.root / 'source', self.root / 'project')
        self.window = MainWindow(settings_path=self.root / 'session.json');self.window.load_project(self.project)
        self.window.show();self.app.processEvents()

    def tearDown(self):
        self.window.discard_on_close = True;self.window.close();self.tmp.cleanup()

    def test_native_caption_is_replaced_by_compact_titlebar(self):
        self.assertTrue(self.window.windowFlags() & Qt.FramelessWindowHint)
        self.assertIs(self.window.menuWidget(), self.window.title_bar)
        self.assertLessEqual(self.window.title_bar.height(), 42)
        self.assertIn(str(self.project.campaign), self.window.project_title.toolTip())
    def test_workspace_tabs_remove_test_script_and_rename_combined_editor(self):
        labels=[self.window.pages.tabText(index) for index in range(self.window.pages.count())]
        self.assertEqual(labels,['电路','关卡属性','底部 UI','相关文件','蓝图/脚本'])
        self.assertNotIn('测试脚本',labels)
    def test_titlebar_compile_button_precedes_save_all_and_uses_hammer_icon(self):
        bar=self.window.title_bar
        self.assertIs(bar.compile_button.defaultAction(),self.window.compile_action)
        self.assertIs(bar.save_all_button.defaultAction(),self.window.save_all_action)
        actions=[button.defaultAction() for button in (bar.compile_button,bar.save_all_button)]
        self.assertEqual(actions,[self.window.compile_action,self.window.save_all_action])
        self.assertFalse(self.window.compile_action.icon().isNull())
    def test_titlebar_compile_opens_blueprint_script_and_starts_check(self):
        with patch.object(self.window.blueprint,'check') as check:
            self.window.compile_current_script()
            self.assertTrue(check.called)
        self.assertIs(self.window.pages.currentWidget(),self.window.blueprint)
    def test_window_show_applies_native_rounding(self):
        with patch('tclevel.ui.window_chrome.enable_windows_rounding') as rounding:
            self.window.hide();self.window.show();self.app.processEvents()
            self.assertTrue(rounding.called)
            self.assertIs(rounding.call_args.args[0],self.window)

    def test_tabs_use_compact_font_and_custom_close_control(self):
        self.window.open_level('a');self.app.processEvents()
        self.assertEqual(self.window.document_tabs.font().pixelSize(), 12)
        self.assertEqual(self.window.pages.tabBar().font().pixelSize(), 12)
        close = self.window.document_tabs.close_button(1)
        close.click();self.assertEqual(self.window.document_tabs.count(), 1)

    def test_caption_maximize_restore_and_double_click(self):
        bar = self.window.title_bar;bar.maximize_button.click();self.app.processEvents()
        self.assertTrue(self.window.isMaximized());self.assertEqual(bar.maximize_button.toolTip(), '还原')
        self.assertFalse(any(handle.isVisible() for handle in self.window.resize_handles))
        bar.maximize_button.click();self.app.processEvents();self.assertFalse(self.window.isMaximized())
        QTest.mouseDClick(bar.drag_area, Qt.LeftButton);self.app.processEvents()
        self.assertTrue(self.window.isMaximized())

    def test_caption_minimize_and_restore(self):
        self.window.title_bar.minimize_button.click();self.app.processEvents();self.assertTrue(self.window.isMinimized())
        self.window.showNormal();self.app.processEvents();self.assertFalse(self.window.isMinimized())

    def test_close_button_respects_unsaved_cancel(self):
        self.window.current_document.text_document('notes.txt').set_text('unsaved')
        with patch('tclevel.ui.workbench.QMessageBox.question', return_value=QMessageBox.Cancel):
            self.window.title_bar.close_button.click();self.app.processEvents()
        self.assertTrue(self.window.isVisible());self.assertFalse(self.window._closing)

    def test_drag_and_resize_use_native_system_requests(self):
        with patch.object(self.window, 'begin_window_move') as move:
            QTest.mouseClick(self.window.title_bar.drag_area, Qt.LeftButton)
        move.assert_called_once()
        with patch.object(self.window, 'begin_window_resize') as resize:
            QTest.mouseClick(self.window.resize_handles[0], Qt.LeftButton)
        self.assertTrue(resize.called)
        self.assertEqual(len({handle.edges for handle in self.window.resize_handles}), 8)

    def test_caption_controls_fit_minimum_width(self):
        self.window.resize(860, 560);self.app.processEvents();bar = self.window.title_bar
        for button in (bar.menu_button, self.window.project_title, bar.minimize_button, bar.maximize_button, bar.close_button):
            self.assertTrue(button.isVisible());self.assertTrue(bar.rect().contains(button.geometry()))

    def test_main_menu_retains_existing_actions(self):
        titles = [action.text() for action in self.window.application_menu.actions()]
        self.assertEqual(titles, ['工程', '关卡', '编辑', '视图'])
        project_menu = self.window.application_menus[0]
        self.assertIn(self.window.save_action, project_menu.actions())

    def test_titlebar_keeps_dirty_marker_after_edit_and_save(self):
        self.window.current_document.text_document('notes.txt').set_text('draft');self.window.changed()
        self.assertIn('*', self.window.project_title.text())
        self.assertTrue(self.window.save_current());self.assertNotIn('*', self.window.project_title.text())
