import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt,QTimer,QPoint
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.properties import LevelProperties

class DialogueFormattingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        project=Project.create_blank(Path(self.tmp.name)/'project');self.workspace=Workspace(project)
        self.document=self.workspace.document('introduction');self.panel=LevelProperties()
        self.panel.load_document(self.document,self.workspace);self.panel.tabs.setCurrentIndex(2);self.panel.show()
        self.addCleanup(self.panel.close)
        self.editor=self.panel.dialogue_table.cellWidget(0,1)
    def select(self,text='甲😀\n乙'):
        self.editor.setPlainText(text);self.editor.setFocus(Qt.TabFocusReason);self.app.processEvents()
        QTest.mouseClick(self.editor.viewport(),Qt.LeftButton,pos=QPoint(5,12))
        cursor=self.editor.textCursor();cursor.select(QTextCursor.Document);self.editor.setTextCursor(cursor)
    def test_toolbar_wraps_multiline_unicode_and_preserves_localization_and_undo(self):
        self.select();key=self.editor.property('localization_key');history=len(self.document.text_document('meta.txt').history)
        self.panel.dialogue_tools.buttons['b'].click()
        self.assertEqual(self.editor.toPlainText(),'[b]甲😀\n乙[/b]')
        self.assertEqual(self.editor.property('localization_key'),key)
        self.assertEqual(len(self.document.text_document('meta.txt').history),history+1)
        self.editor.undo();self.assertEqual(self.editor.toPlainText(),'甲😀\n乙')
    def test_alignment_and_color_presets_insert_native_tags(self):
        for tag in ('left','center','right'):
            self.select('文字');self.panel.dialogue_tools.buttons[tag].click()
            self.assertEqual(self.editor.toPlainText(),f'[{tag}]文字[/{tag}]')
        self.select('文字');self.panel.dialogue_tools.apply_color('#66ccff')
        self.assertEqual(self.editor.toPlainText(),'[color=#66ccff]文字[/color]')
    def test_new_selection_in_second_dialogue_updates_toolbar_target(self):
        self.select('第一条保留');first=self.editor
        second=self.panel.dialogue_table.cellWidget(1,1)
        second.setPlainText('前缀 第二条文字 后缀')
        keys=[first.property('localization_key'),second.property('localization_key')]
        # Selection can change without another focus-in event. The toolbar
        # must follow the editor receiving the selection, not its cached row.
        second.setTextCursor(second.document().find('第二条文字'))
        self.panel.dialogue_tools.buttons['center'].click()
        self.assertEqual(first.toPlainText(),'第一条保留')
        self.assertEqual(second.toPlainText(),'前缀 [center]第二条文字[/center] 后缀')
        lines=self.document.metadata.get_raw('dialogue')
        self.assertEqual(lines[0][1].text,'第一条保留')
        self.assertEqual(lines[1][1].text,'前缀 [center]第二条文字[/center] 后缀')
        self.assertEqual([lines[0][1].key,lines[1][1].key],keys)
        second.undo()
        self.assertEqual(second.toPlainText(),'前缀 第二条文字 后缀')
        self.assertEqual(first.toPlainText(),'第一条保留')
    def test_drag_selection_then_toolbar_click_only_formats_that_dialogue(self):
        self.panel.resize(1200,800);self.app.processEvents()
        first=self.editor;second=self.panel.dialogue_table.cellWidget(1,1)
        for tag in ('center','left','right','b','color=#66ff99'):
            with self.subTest(tag=tag):
                self.select('first dialogue')
                second.setPlainText('second dialogue')
                view=second.viewport()
                QTest.mousePress(view,Qt.LeftButton,pos=QPoint(5,12))
                QTest.mouseMove(view,QPoint(60,12))
                QTest.mouseRelease(view,Qt.LeftButton,pos=QPoint(60,12))
                self.assertTrue(second.textCursor().hasSelection())
                if tag.startswith('color='):
                    action=next(a for a in self.panel.dialogue_tools.color_button.menu().actions() if '#66ff99' in a.text())
                    action.trigger()
                else:QTest.mouseClick(self.panel.dialogue_tools.buttons[tag],Qt.LeftButton)
                self.assertEqual(first.toPlainText(),'first dialogue')
                self.assertIn(f'[{tag}]',second.toPlainText())
                second.undo();self.assertEqual(second.toPlainText(),'second dialogue')
    def test_no_selection_places_cursor_inside_tags(self):
        self.select('');self.panel.dialogue_tools.buttons['b'].click()
        self.editor.insertPlainText('新文本');self.assertEqual(self.editor.toPlainText(),'[b]新文本[/b]')
    def test_focus_drift_while_crossing_previous_dialogue_keeps_selected_target(self):
        self.panel.resize(1200,800);self.app.processEvents()
        first=self.editor;second=self.panel.dialogue_table.cellWidget(1,1)
        for reason in (Qt.OtherFocusReason,Qt.MouseFocusReason,Qt.ActiveWindowFocusReason):
            with self.subTest(reason=reason):
                self.select('first dialogue');second.setPlainText('second dialogue')
                QTest.mouseClick(second.viewport(),Qt.LeftButton,pos=QPoint(5,12))
                second.setTextCursor(second.document().find('second'))
                QTest.mouseMove(first.viewport(),QPoint(25,12))
                # Model a focus-following-mouse change without clicking or
                # selecting in the dialogue crossed on the way to the toolbar.
                first.setFocus(reason);self.app.processEvents()
                QTest.mouseMove(self.panel.dialogue_tools.buttons['center'])
                QTest.mouseClick(self.panel.dialogue_tools.buttons['center'],Qt.LeftButton)
                self.assertEqual(first.toPlainText(),'first dialogue')
                self.assertEqual(second.toPlainText(),'[center]second[/center] dialogue')
    def test_explicit_click_can_switch_from_a_selected_dialogue(self):
        first=self.editor;second=self.panel.dialogue_table.cellWidget(1,1)
        self.select('first dialogue');second.setPlainText('second dialogue')
        second.setTextCursor(second.document().find('second'))
        QTest.mouseClick(first.viewport(),Qt.LeftButton,pos=QPoint(5,12))
        self.panel.dialogue_tools.buttons['b'].click()
        self.assertIn('[b][/b]',first.toPlainText())
        self.assertEqual(second.toPlainText(),'second dialogue')
    def test_keyboard_navigation_can_switch_from_a_selected_dialogue(self):
        first=self.editor;second=self.panel.dialogue_table.cellWidget(1,1)
        self.select('first dialogue');second.setPlainText('second dialogue')
        QTest.mouseClick(second.viewport(),Qt.LeftButton,pos=QPoint(5,12))
        second.setTextCursor(second.document().find('second'))
        first.setFocus(Qt.TabFocusReason);self.app.processEvents()
        self.panel.dialogue_tools.buttons['b'].click()
        self.assertEqual(first.toPlainText(),'[b]first dialogue[/b]')
        self.assertEqual(second.toPlainText(),'second dialogue')
    def test_typing_after_focus_drift_explicitly_switches_target(self):
        first=self.editor;second=self.panel.dialogue_table.cellWidget(1,1)
        self.select('first dialogue')
        cursor=first.textCursor();cursor.setPosition(0);first.setTextCursor(cursor)
        second.setPlainText('second dialogue')
        QTest.mouseClick(second.viewport(),Qt.LeftButton,pos=QPoint(5,12))
        second.setTextCursor(second.document().find('second'))
        first.setFocus(Qt.OtherFocusReason);self.app.processEvents()
        QTest.keyClicks(first,'x');self.panel.dialogue_tools.buttons['b'].click()
        self.assertEqual(first.toPlainText(),'x[b][/b]first dialogue')
        self.assertEqual(second.toPlainText(),'second dialogue')
    def test_reload_and_readonly_rows_cannot_edit_old_editor(self):
        self.select('before');self.panel.load_dialogue()
        self.panel.dialogue_tools.buttons['b'].click();self.assertNotIn('[b]',self.document.text_document('meta.txt').text)
    def test_custom_color_accept_and_cancel(self):
        self.select('文字')
        def accept(dialog):dialog.picker.setCurrentColor('#123abc');return 1
        with patch('tclevel.ui.dialogue_formatting.TextColorDialog.exec',new=accept):
            self.panel.dialogue_tools.choose_color()
        self.assertEqual(self.editor.toPlainText(),'[color=#123abc]文字[/color]')
        before=self.editor.toPlainText()
        with patch('tclevel.ui.dialogue_formatting.TextColorDialog.exec',new=lambda dialog:0):
            self.panel.dialogue_tools.choose_color()
        self.assertEqual(self.editor.toPlainText(),before)
    def test_readonly_and_clear_document_disable_formatting(self):
        self.select('文字');self.editor.setReadOnly(True);self.panel.dialogue_tools.wrap('b')
        self.assertEqual(self.editor.toPlainText(),'文字')
        self.panel.load_document(None);self.assertFalse(self.panel.dialogue_tools.isEnabled())
    def test_escape_in_color_picker_cancels_outer_dialog(self):
        from tclevel.ui.dialogue_formatting import TextColorDialog
        dialog=TextColorDialog('#66ccff',self.panel);dialog.show();self.app.processEvents()
        QTest.keyClick(dialog.picker,Qt.Key_Escape);self.app.processEvents()
        self.assertFalse(dialog.isVisible());self.assertEqual(dialog.result(),0);dialog.deleteLater()
    def test_real_color_dialog_reopens_after_escape(self):
        self.select('文字');tools=self.panel.dialogue_tools
        visible=[]
        for index in range(3):
            def finish():
                visible.append(tools.color_dialog.picker.isVisible())
                QTest.keyClick(tools.color_dialog.picker,Qt.Key_Escape)
            QTimer.singleShot(30,finish);tools.choose_color()
        self.assertEqual(visible,[True,True,True]);self.assertEqual(self.editor.toPlainText(),'文字')
    def test_existing_color_replaced_for_full_markup_and_inner_selection(self):
        self.select('[color=#ffe666]GPU [/color]');self.panel.dialogue_tools.apply_color('#66ccff')
        self.assertEqual(self.editor.toPlainText(),'[color=#66ccff]GPU [/color]')
        self.panel.dialogue_tools.apply_color('#66ff99')
        self.assertEqual(self.editor.toPlainText(),'[color=#66ff99]GPU [/color]')
        self.editor.undo();self.assertEqual(self.editor.toPlainText(),'[color=#66ccff]GPU [/color]')
    def test_alignment_replaces_old_tags_and_preserves_color_bold_and_neighbors(self):
        self.select('[center][b][color=#ffe666]甲😀\n乙[/color][/b][/center]')
        self.panel.dialogue_tools.wrap('left')
        self.assertEqual(self.editor.toPlainText(),'[left][b][color=#ffe666]甲😀\n乙[/color][/b][/left]')
        self.panel.dialogue_tools.wrap('right')
        self.assertEqual(self.editor.toPlainText(),'[right][b][color=#ffe666]甲😀\n乙[/color][/b][/right]')
    def test_multiple_complete_color_spans_normalize_only_selected_text(self):
        self.select('前[color=#ffe666]A[/color][color=#bbbbbb][b]B[/b][/color]后')
        cursor=self.editor.textCursor();cursor.setPosition(1);cursor.setPosition(len(self.editor.toPlainText())-1,QTextCursor.KeepAnchor);self.editor.setTextCursor(cursor)
        self.panel.dialogue_tools.apply_color('#66ccff')
        self.assertEqual(self.editor.toPlainText(),'前[color=#66ccff]A[b]B[/b][/color]后')
    def test_existing_tags_after_emoji_preserve_neighboring_text(self):
        self.select('😀前[color=#ffe666]GPU[/color]后')
        self.editor.setTextCursor(self.editor.document().find('[color=#ffe666]GPU[/color]'))
        self.panel.dialogue_tools.apply_color('#66ccff')
        self.assertEqual(self.editor.toPlainText(),'😀前[color=#66ccff]GPU[/color]后')
