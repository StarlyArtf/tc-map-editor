import json
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt,QPoint,QRect
from PySide6.QtGui import QImage,QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QDialog,QWidget
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.workbench import MainWindow,ProjectWizard,ProjectImport
from tclevel.ui.dialogue_preview import DialoguePreviewDialog,DialogueLine
from tclevel.ui.theme import theme_color


class DialogChromeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.workspace=Workspace(Project.create_blank(self.root/'project'))
        self.document=self.workspace.document('main');self.windows=[]

    def tearDown(self):
        for window in reversed(self.windows):
            if isinstance(window,MainWindow):window.discard_on_close=True
            window.close();window.deleteLater()
        self.app.processEvents();self.tmp.cleanup()

    def dialog(self,kind,parent=None):
        dialog=(ProjectWizard(parent) if kind=='wizard' else
                DialoguePreviewDialog(self.document,[DialogueLine('info_centered','Preview text')],parent=parent))
        self.windows.append(dialog);dialog.show();self.app.processEvents();return dialog

    def bar(self,dialog):
        self.assertTrue(hasattr(dialog,'title_bar'),'Dialog needs the editor-style custom caption')
        return dialog.title_bar

    def test_both_dialogs_replace_system_caption(self):
        for kind in ('wizard','preview'):
            with self.subTest(kind=kind):
                dialog=self.dialog(kind)
                self.assertTrue(dialog.windowFlags() & Qt.FramelessWindowHint)
                bar=self.bar(dialog)
                self.assertEqual(bar.title_label.text(),dialog.windowTitle())
                dialog.setWindowTitle('Updated title')
                self.assertEqual(bar.title_label.text(),'Updated title')
                self.assertGreaterEqual(dialog.content.mapTo(dialog,QPoint()).y(),bar.geometry().bottom())

    def test_caption_controls_maximize_restore_minimize_and_close(self):
        for kind in ('wizard','preview'):
            with self.subTest(kind=kind):
                dialog=self.dialog(kind);bar=self.bar(dialog)
                bar.maximize_button.click();self.app.processEvents()
                self.assertTrue(dialog.isMaximized());self.assertEqual(bar.maximize_button.glyph,'restore')
                self.assertFalse(any(handle.isVisible() for handle in dialog.resize_handles))
                bar.maximize_button.click();self.app.processEvents()
                self.assertFalse(dialog.isMaximized());self.assertTrue(all(handle.isVisible() for handle in dialog.resize_handles))
                bar.minimize_button.click();self.app.processEvents();self.assertTrue(dialog.isMinimized())
                dialog.showNormal();self.app.processEvents()
                bar.close_button.click();self.app.processEvents();self.assertFalse(dialog.isVisible())

    def test_caption_does_not_take_initial_focus_from_content(self):
        for kind in ('wizard','preview'):
            dialog=self.dialog(kind);dialog.activateWindow();self.app.processEvents()
            focus=dialog.focusWidget()
            self.assertIsNotNone(focus)
            self.assertTrue(dialog.content.isAncestorOf(focus),str(focus))

    def test_caption_drag_hit_testing_and_double_click(self):
        for kind in ('wizard','preview'):
            dialog=self.dialog(kind);bar=self.bar(dialog)
            point=bar.drag_area.mapTo(dialog,bar.drag_area.rect().center())
            self.assertTrue(dialog.is_caption_area(point))
            point=bar.close_button.mapTo(dialog,bar.close_button.rect().center())
            self.assertFalse(dialog.is_caption_area(point))
            QTest.mouseDClick(bar.drag_area,Qt.LeftButton);self.app.processEvents()
            self.assertTrue(dialog.isMaximized())

    def test_wizard_caption_close_cancels_and_waits_for_import(self):
        dialog=self.dialog('wizard');bar=self.bar(dialog)
        job=ProjectImport(self.root/'source',self.root/'destination',blank=True)
        dialog.import_job=job
        bar.close_button.click();self.app.processEvents()
        self.assertTrue(job.cancelled.is_set());self.assertTrue(dialog.isVisible())
        self.assertTrue(dialog.close_after_import)
        dialog.import_finished(None,'Cancelled');self.app.processEvents()
        self.assertFalse(dialog.isVisible());self.assertEqual(dialog.result(),QDialog.Rejected)

    def test_dialog_chrome_inherits_theme_and_scale_even_before_main_show(self):
        (self.root/'editor-settings.json').write_text(json.dumps({'theme':'light','scale':125}))
        main=MainWindow(settings_path=self.root/'session.json');self.windows.append(main)
        for kind in ('wizard','preview'):
            with self.subTest(kind=kind):
                dialog=self.dialog(kind,main);bar=self.bar(dialog)
                self.assertEqual(bar.height(),50)
                self.assertGreater(QWidget.palette(dialog).color(QPalette.Window).lightness(),220)
                dialog.hide();dialog.show();self.app.processEvents()
                self.assertEqual(bar.height(),50)

    def test_parented_dialog_caption_tracks_live_theme_and_scale(self):
        main=MainWindow(settings_path=self.root/'session.json');self.windows.append(main)
        main.show();self.app.processEvents();main.appearance.change('light',125)
        dialog=self.dialog('preview',main);bar=self.bar(dialog)
        self.assertLess(theme_color('#c9cbd1',bar.close_button).lightness(),128)
        main.appearance.change('dark',150);self.app.processEvents()
        self.assertEqual(bar.height(),60)
        self.assertGreater(theme_color('#c9cbd1',bar.close_button).lightness(),160)

    def test_preview_export_does_not_include_editor_caption(self):
        dialog=self.dialog('preview');self.bar(dialog)
        path=self.root/'preview.png';self.assertTrue(dialog.save_image(path))
        image=QImage(str(path));self.assertEqual(image.size(),dialog.stage.size())

    def test_startup_wizard_keeps_independent_window_and_saved_appearance(self):
        (self.root/'editor-settings.json').write_text(json.dumps({'theme':'light','scale':125}))
        main=MainWindow(settings_path=self.root/'session.json');self.windows.append(main)
        dialog=ProjectWizard(appearance=main.appearance);self.windows.append(dialog)
        dialog.show();self.app.processEvents()
        self.assertIsNone(dialog.parentWidget())
        self.assertEqual(self.bar(dialog).height(),50)
        self.assertGreater(QWidget.palette(dialog).color(QPalette.Window).lightness(),220)
        self.assertLess(theme_color('#c9cbd1',dialog.title_bar.close_button).lightness(),128)
        self.bar(dialog).minimize_button.click();self.app.processEvents()
        self.assertTrue(dialog.isMinimized());self.assertFalse(main.isVisible())
        dialog.showNormal();self.app.processEvents();self.assertTrue(dialog.isVisible())

    def test_large_scale_dialogs_fit_small_screen_with_scrollable_content(self):
        main=MainWindow(settings_path=self.root/'session.json');self.windows.append(main)
        main.appearance.change('light',200)
        screen=SimpleNamespace(availableGeometry=lambda:QRect(0,0,1366,728))
        for kind in ('wizard','preview'):
            dialog=(ProjectWizard(appearance=main.appearance) if kind=='wizard' else
                    DialoguePreviewDialog(self.document,[DialogueLine('info_centered','Preview text')],parent=main))
            self.windows.append(dialog)
            with patch.object(dialog,'screen',return_value=screen):
                dialog.show();self.app.processEvents()
            self.assertLessEqual(dialog.width(),1366)
            self.assertLessEqual(dialog.height(),728)
            self.assertLessEqual(dialog.minimumHeight(),728)
            self.assertGreater(dialog.content_scroll.verticalScrollBar().maximum(),0)
