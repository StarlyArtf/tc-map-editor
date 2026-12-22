import json
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt,QPoint,QRect
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QDialog,QLineEdit,QPushButton,QWidget,QTreeWidget
from tclevel.ui.workbench import MainWindow


class SettingsPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.window=MainWindow(settings_path=self.root/'session.json')
        self.window.show();self.app.processEvents();self.window.open_editor_settings();self.app.processEvents()
        self.dialog=self.window.settings_dialog

    def tearDown(self):
        self.dialog.close();self.window.discard_on_close=True;self.window.close();self.window.deleteLater()
        self.app.processEvents();self.tmp.cleanup()

    def search(self):
        field=self.dialog.findChild(QLineEdit,'settingsSearch')
        self.assertIsNotNone(field,'Settings needs a working sidebar search')
        return field

    def test_settings_uses_custom_caption_and_window_controls(self):
        self.assertTrue(self.dialog.windowFlags() & Qt.FramelessWindowHint)
        bar=self.dialog.title_bar;self.assertEqual(bar.title_label.text(),'设置')
        bar.maximize_button.click();self.app.processEvents();self.assertTrue(self.dialog.isMaximized())
        bar.maximize_button.click();self.app.processEvents();self.assertFalse(self.dialog.isMaximized())

    def test_footer_has_only_restore_and_confirm(self):
        footer=self.dialog.findChild(QWidget,'settingsFooter')
        self.assertIsNotNone(footer)
        buttons=footer.findChildren(QPushButton)
        self.assertEqual({button.text() for button in buttons},{'恢复默认','确认'})
        next(b for b in buttons if b.text()=='确认').click();self.app.processEvents()
        self.assertFalse(self.dialog.isVisible());self.assertEqual(self.dialog.result(),QDialog.Accepted)

    def test_search_filters_settings_and_restores_both_groups(self):
        search=self.search()
        theme=self.dialog.findChild(QWidget,'settingsThemeGroup');scale=self.dialog.findChild(QWidget,'settingsScaleGroup')
        search.setText('主题');self.app.processEvents()
        self.assertTrue(theme.isVisible());self.assertFalse(scale.isVisible())
        search.setText('缩放');self.app.processEvents()
        self.assertFalse(theme.isVisible());self.assertTrue(scale.isVisible())
        search.clear();self.app.processEvents()
        self.assertTrue(theme.isVisible());self.assertTrue(scale.isVisible())
        self.assertFalse((self.root/'editor-settings.json').exists())

    def test_no_search_results_has_recoverable_empty_state(self):
        search=self.search();search.setText('no-such-setting');self.app.processEvents()
        empty=self.dialog.findChild(QWidget,'settingsEmpty')
        self.assertTrue(empty.isVisible())
        tree=self.dialog.findChild(QTreeWidget,'settingsCategories')
        self.assertTrue(tree.topLevelItem(0).isHidden())
        search.clear();self.app.processEvents()
        self.assertFalse(empty.isVisible());self.assertFalse(tree.topLevelItem(0).isHidden())

    def test_search_matches_complete_setting_labels(self):
        search=self.search()
        for label,group in [('外观主题',self.dialog.theme_group),('整体界面缩放',self.dialog.scale_group)]:
            search.setText(label);self.app.processEvents()
            self.assertTrue(group.isVisible(),label)

    def test_enter_search_does_not_confirm_and_escape_clears_search(self):
        search=self.search();search.setFocus();search.setText('主题')
        QTest.keyClick(search,Qt.Key_Return);self.app.processEvents()
        self.assertTrue(self.dialog.isVisible())
        search.setFocus();QTest.keyClick(search,Qt.Key_Escape);self.app.processEvents()
        self.assertEqual(search.text(),'');self.assertTrue(self.dialog.isVisible())

    def test_confirm_keeps_immediate_saved_changes(self):
        self.search()
        self.dialog.theme_selector.setCurrentIndex(self.dialog.theme_selector.findData('light'))
        self.dialog.scale_selector.setCurrentIndex(self.dialog.scale_selector.findData(125))
        self.app.processEvents()
        self.assertEqual(json.loads((self.root/'editor-settings.json').read_text()),{'theme':'light','scale':125})
        self.dialog.confirm_button.click();self.app.processEvents()
        self.assertEqual(self.window.title_bar.height(),50)
        self.assertEqual(self.window.appearance.theme,'light')

    def test_restore_defaults_updates_controls_and_saved_preferences(self):
        self.search()
        self.dialog.theme_selector.setCurrentIndex(self.dialog.theme_selector.findData('light'))
        self.dialog.scale_selector.setCurrentIndex(self.dialog.scale_selector.findData(150))
        self.app.processEvents();self.dialog.reset_button.click();self.app.processEvents()
        self.assertEqual(self.dialog.theme_selector.currentData(),'dark')
        self.assertEqual(self.dialog.scale_selector.currentData(),100)
        self.assertEqual(json.loads((self.root/'editor-settings.json').read_text()),{'theme':'dark','scale':100})

    def test_footer_remains_visible_at_large_scale_on_small_screen(self):
        self.search()
        screen=SimpleNamespace(availableGeometry=lambda:QRect(0,0,1366,728))
        with patch.object(self.dialog,'screen',return_value=screen):
            self.dialog.scale_selector.setCurrentIndex(self.dialog.scale_selector.findData(200));self.app.processEvents()
        self.assertLessEqual(self.dialog.width(),1366);self.assertLessEqual(self.dialog.height(),728)
        for button in (self.dialog.confirm_button,self.dialog.reset_button):
            self.assertTrue(self.dialog.rect().contains(QRect(button.mapTo(self.dialog,QPoint()),button.size())))

    def test_live_scale_keeps_footer_inside_screen_work_area(self):
        self.dialog.move(163,120)
        available=QRect(0,0,1366,728)
        screen=SimpleNamespace(availableGeometry=lambda:available)
        with patch.object(self.dialog,'screen',return_value=screen):
            self.dialog.scale_selector.setCurrentIndex(self.dialog.scale_selector.findData(200));self.app.processEvents()
        for button in (self.dialog.confirm_button,self.dialog.reset_button):
            self.assertTrue(available.contains(QRect(button.mapToGlobal(QPoint()),button.size())))
