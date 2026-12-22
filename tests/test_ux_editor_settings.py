import json
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
import unittest

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QComboBox, QWidget, QDialog, QPushButton, QVBoxLayout
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow


class EditorSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.window = MainWindow(settings_path=self.root / 'session.json')
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.discard_on_close = True
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.tmp.cleanup()

    def settings(self):
        self.assertTrue(hasattr(self.window.title_bar, 'settings_button'),
                        'The title bar needs an editor settings entry')
        self.window.title_bar.settings_button.click()
        self.app.processEvents()
        dialog = self.window.settings_dialog
        self.assertTrue(dialog.isVisible())
        return dialog

    def test_theme_changes_open_window_and_source_background_immediately(self):
        dialog = self.settings()
        theme = dialog.findChild(QComboBox, 'themeSelector')
        theme.setCurrentIndex(theme.findData('light'))
        self.app.processEvents()
        self.assertGreater(QWidget.palette(self.window).color(QPalette.Window).lightness(), 220)
        self.assertGreater(self.window.file_editor.editor.palette().color(QPalette.Base).lightness(), 220)
        theme.setCurrentIndex(theme.findData('dark'))
        self.app.processEvents()
        self.assertLess(QWidget.palette(self.window).color(QPalette.Window).lightness(), 70)

    def test_live_scale_resizes_chrome_and_editor_without_accumulation(self):
        dialog = self.settings()
        scale = dialog.findChild(QComboBox, 'scaleSelector')
        baseline = self.window.file_editor.editor.fontMetrics().height()
        for percent, height in [(150, 60), (75, 30), (200, 80), (100, 40)]:
            scale.setCurrentIndex(scale.findData(percent))
            self.app.processEvents()
            self.assertEqual(self.window.title_bar.height(), height)
            self.assertAlmostEqual(self.window.document_tabs.font().pixelSize(), round(13 * percent / 100), delta=1)
            self.assertTrue(dialog.isVisible())
        self.assertEqual(self.window.file_editor.editor.fontMetrics().height(), baseline)

    def test_preferences_are_restored_separately_from_project_session(self):
        dialog = self.settings()
        theme = dialog.findChild(QComboBox, 'themeSelector')
        scale = dialog.findChild(QComboBox, 'scaleSelector')
        theme.setCurrentIndex(theme.findData('light'))
        scale.setCurrentIndex(scale.findData(125))
        self.app.processEvents()
        self.assertFalse((self.root / 'session.json').exists())
        other = MainWindow(settings_path=self.root / 'session.json')
        try:
            other.show(); self.app.processEvents()
            self.assertEqual(other.title_bar.height(), 50)
            self.assertGreater(QWidget.palette(other).color(QPalette.Window).lightness(), 220)
        finally:
            other.discard_on_close = True; other.close(); other.deleteLater()

    def test_changes_preserve_unsaved_source_cursor_and_undo(self):
        source = self.root / 'source' / 'main'
        source.mkdir(parents=True)
        (source / 'meta.txt').write_text('kind = misc\nsize = 64\n', encoding='utf-8')
        project = Project.create(source.parent, self.root / 'project')
        self.window.load_project(project)
        self.window.file_editor.select_file('new_program.asm')
        editor = self.window.file_editor.editor
        editor.insertPlainText('unsaved draft')
        position = editor.textCursor().position()
        dialog = self.settings()
        scale = dialog.findChild(QComboBox, 'scaleSelector')
        scale.setCurrentIndex(scale.findData(150))
        self.app.processEvents()
        self.assertEqual(editor.toPlainText(), 'unsaved draft')
        self.assertEqual(editor.textCursor().position(), position)
        self.assertTrue(editor.document().isUndoAvailable())

    def test_new_dialog_uses_current_scale(self):
        dialog = self.settings()
        scale = dialog.findChild(QComboBox, 'scaleSelector')
        scale.setCurrentIndex(scale.findData(150))
        self.app.processEvents()
        dialog.close()
        reopened = self.settings()
        self.assertEqual(reopened.findChild(QComboBox, 'scaleSelector').currentData(), 150)
        self.assertEqual(reopened.findChild(QComboBox, 'themeSelector').font().pixelSize(), 20)

    def test_controls_created_after_scaling_receive_current_metrics(self):
        self.settings()
        self.window.appearance.change('light', 150)
        child = QDialog(self.window)
        layout = QVBoxLayout(child)
        button = QPushButton('新建控件', child)
        button.setFixedHeight(30)
        button.setStyleSheet('QPushButton { font-size: 14px; }')
        layout.addWidget(button)
        child.show();self.app.processEvents();self.app.processEvents()
        self.assertEqual(button.height(), 45)
        self.assertEqual(button.font().pixelSize(), 21)
        child.close()

    def test_caption_actions_remain_reachable_at_minimum_width_and_large_scale(self):
        self.settings()
        self.window.appearance.change('light', 200)
        self.window.resize(860, 560)
        self.app.processEvents()
        bar = self.window.title_bar
        for button in (bar.settings_button, bar.compile_button, bar.save_all_button,
                       bar.export_button, bar.minimize_button, bar.maximize_button, bar.close_button):
            self.assertTrue(bar.rect().contains(button.geometry()), button.toolTip())

    def test_project_name_uses_available_titlebar_space(self):
        button = self.window.title_bar.project_button
        self.assertGreaterEqual(button.width(), min(230, button.sizeHint().width()))

    def test_background_thumbnails_scale_with_selector(self):
        self.settings()
        combo = self.window.properties.background_selector.combo
        self.window.appearance.change('dark', 200)
        self.assertEqual((combo.iconSize().width(), combo.iconSize().height()), (168, 88))
        self.window.appearance.change('dark', 75)
        self.assertEqual((combo.iconSize().width(), combo.iconSize().height()), (63, 33))

    def test_table_rows_scale_with_text(self):
        from PySide6.QtWidgets import QTableWidget
        self.settings()
        table = self.window.findChildren(QTableWidget)[0]
        table.setRowCount(1)
        self.window.appearance.change('light', 200)
        self.assertGreaterEqual(table.rowHeight(0), table.fontMetrics().height() + 16)

    def test_light_theme_execution_connections_remain_readable(self):
        from tclevel.project import Project
        project = Project.create_blank(self.root / 'blueprint-project')
        project.write_file('main', 'test.si', b'def check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n')
        self.window.load_project(project)
        self.window.open_level('main')
        self.settings()
        self.window.appearance.change('light', 100)
        canvas = self.window.blueprint.canvas
        self.assertTrue(canvas.edge_items)
        edge = next(item for item in canvas.edge_items if item.source.pin.kind == 'exec')
        self.assertLess(edge.pen().color().lightness(), 120)

    def test_invalid_saved_preferences_fall_back_to_defaults(self):
        (self.root / 'editor-settings.json').write_text(json.dumps({'theme': 'missing', 'scale': 'bad'}))
        other = MainWindow(settings_path=self.root / 'session.json')
        try:
            self.assertEqual(other.title_bar.height(), 40)
            self.assertLess(QWidget.palette(other).color(QPalette.Window).lightness(), 70)
        finally:
            other.discard_on_close = True; other.close(); other.deleteLater()
