import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from PySide6.QtCore import Qt,QTimer,QRect,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QMessageBox,QDialogButtonBox
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow
from tclevel.ui.message_box import EditorMessageBox


class MessageChromeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.window=MainWindow(settings_path=self.root/'session.json')
        self.window.load_project(Project.create_blank(self.root/'project'))
        self.window.show();self.app.processEvents();self.captured=[]
        self.dialogs=[]

    def tearDown(self):
        for dialog in self.dialogs:dialog.close();dialog.deleteLater()
        self.window.discard_on_close=True;self.window.close();self.window.deleteLater()
        self.app.processEvents();self.tmp.cleanup()

    def prompt(self,choice,theme='dark',scale=100,draft='unsaved draft'):
        self.window.appearance.change(theme,scale)
        document=self.window.current_document
        document.text_document('notes.txt').set_text(draft)
        def respond():
            dialog=self.app.activeModalWidget()
            self.captured.append((bool(dialog.windowFlags() & Qt.FramelessWindowHint),
                                  hasattr(dialog,'title_bar'),dialog.windowTitle()))
            if hasattr(dialog,'title_bar'):
                if choice=='close':dialog.title_bar.close_button.click()
                elif choice=='escape':QTest.keyClick(dialog,Qt.Key_Escape)
                elif choice=='enter':QTest.keyClick(dialog,Qt.Key_Return)
                else:dialog.button(choice).click()
            else:dialog.reject()
        QTimer.singleShot(50,respond)
        result=self.window.close_document('main');self.app.processEvents()
        return document,result

    def assert_custom(self):
        self.assertTrue(self.captured[0][0],'Unsaved prompt still has a Windows caption')
        self.assertTrue(self.captured[0][1],'Unsaved prompt needs the editor caption')
        self.assertEqual(self.captured[0][2],'未保存的关卡')

    def test_unsaved_prompt_reuses_editor_frame_and_cancel_keeps_draft(self):
        document,result=self.prompt(QMessageBox.Cancel)
        self.assert_custom();self.assertFalse(result)
        self.assertEqual(document.text_document('notes.txt').text,'unsaved draft')
        self.assertIs(self.window.current_document,document)

    def test_save_and_discard_keep_original_close_semantics(self):
        document,result=self.prompt(QMessageBox.Save)
        self.assert_custom();self.assertTrue(result)
        self.assertEqual(self.window.project.read_file('main','notes.txt'),b'unsaved draft')
        self.window.open_level('main');self.captured=[]
        _,result=self.prompt(QMessageBox.Discard,draft='second draft')
        self.assert_custom();self.assertTrue(result)
        self.assertEqual(self.window.project.read_file('main','notes.txt'),b'unsaved draft')

    def test_caption_close_and_escape_both_cancel(self):
        for choice in ('close','escape'):
            self.captured=[]
            _,result=self.prompt(choice)
            self.assert_custom();self.assertFalse(result)
            self.assertIsNotNone(self.window.current_document)

    def test_enter_activates_default_save(self):
        _,result=self.prompt('enter')
        self.assert_custom();self.assertTrue(result)
        self.assertEqual(self.window.project.read_file('main','notes.txt'),b'unsaved draft')

    def test_light_and_large_scale_use_editor_caption(self):
        _,result=self.prompt(QMessageBox.Cancel,'light',200)
        self.assert_custom();self.assertFalse(result)

    def test_yes_no_default_and_close_keep_no_result(self):
        for escape in (False,True):
            dialog=EditorMessageBox(EditorMessageBox.Question,'确认','继续吗？',
                                    QMessageBox.Yes|QMessageBox.No,QMessageBox.No,self.window)
            self.dialogs.append(dialog)
            QTimer.singleShot(30,lambda d=dialog,e=escape: d.title_bar.close_button.click() if e else QTest.keyClick(d,Qt.Key_Return))
            self.assertEqual(dialog.exec(),int(QMessageBox.No))

    def test_all_message_kinds_use_custom_frame_and_standard_results(self):
        for method in ('information','warning','critical'):
            def respond():
                dialog=self.app.activeModalWidget()
                self.captured.append((bool(dialog.windowFlags() & Qt.FramelessWindowHint),dialog.message_label.text()))
                dialog.button(QMessageBox.Ok).click()
            QTimer.singleShot(30,respond)
            result=getattr(EditorMessageBox,method)(self.window,'提示','A < B & C')
            self.assertEqual(result,QMessageBox.Ok)
            self.assertEqual(self.captured[-1],(True,'A < B & C'))

    def test_long_message_keeps_buttons_visible_while_reading_top_at_200_percent(self):
        self.window.appearance.change('light',200)
        dialog=EditorMessageBox(EditorMessageBox.Question,'确认',('很长的消息内容。\n'*40),
                                QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Save,self.window)
        self.dialogs.append(dialog)
        available=QRect(0,0,1366,728)
        with patch.object(dialog,'screen',return_value=SimpleNamespace(availableGeometry=lambda:available)):
            dialog.show();self.app.processEvents()
            dialog.content_scroll.verticalScrollBar().setValue(0);self.app.processEvents()
            self.assertTrue(available.contains(dialog.frameGeometry()))
            for standard in (QMessageBox.Save,QMessageBox.Discard,QMessageBox.Cancel):
                button=dialog.button(standard)
                self.assertFalse(button.visibleRegion().isEmpty())
                self.assertTrue(available.contains(QRect(button.mapToGlobal(QPoint()),button.size())))
