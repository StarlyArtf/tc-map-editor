import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor,QImage
from PySide6.QtWidgets import QApplication
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.properties import LevelProperties
from tclevel.ui.message_box import EditorMessageBox


class DialoguePreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);source=self.root/'source'/'main';source.mkdir(parents=True)
        (source/'meta.txt').write_text('kind = misc\nsize = 64\ntitle = "Lesson"\ndialogue = [(mentor_centered, (42, `First [T]`)), (mentor_left, `Second`), (info_centered, `Third`)]\npost_mortem = [(info_left, `Finished`)]\n',encoding='utf-8')
        assets=self.root/'asset'/'dialogue';assets.mkdir(parents=True);image=QImage(100,150,QImage.Format_ARGB32);image.fill(QColor('#d8af70'));image.save(str(assets/'mentor_neutral.png'))
        self.project=Project.create(source.parent,self.root/'project');self.workspace=Workspace(self.project);self.document=self.workspace.document('main')
        self.properties=LevelProperties();self.properties.load_document(self.document,self.workspace);self.properties.show();self.app.processEvents();self.dialogs=[]
    def tearDown(self):
        for dialog in self.dialogs:dialog.close()
        self.properties.close();self.tmp.cleanup()
    def preview(self):
        dialog=self.properties.create_dialogue_preview();self.dialogs.append(dialog);dialog.show();self.app.processEvents();return dialog

    def test_button_previews_current_selected_row_and_unsaved_text(self):
        self.properties.dialogue_table.setCurrentCell(1,1);self.properties.dialogue_table.cellWidget(1,1).setPlainText('Updated draft')
        dialog=self.preview();self.assertEqual(dialog.current_index,1);self.assertEqual(dialog.stage.text_view.toPlainText(),'Updated draft')
        self.assertFalse(dialog.stage.portrait.pixmap().isNull());self.assertEqual(dialog.stage.layout_kind,'mentor')

    def test_navigation_and_centered_info_layouts(self):
        dialog=self.preview();self.assertEqual(dialog.current_index,0);self.assertEqual(dialog.stage.layout_kind,'mentor')
        self.assertFalse(dialog.previous_button.isEnabled());dialog.next_button.click();self.assertEqual(dialog.current_index,1)
        dialog.next_button.click();self.assertEqual(dialog.stage.layout_kind,'info');self.assertTrue(dialog.stage.portrait.isHidden());self.assertFalse(dialog.next_button.isEnabled())
        self.assertEqual(dialog.stage.text_document.rootFrame().frameFormat().topMargin(),0)
        dialog.entries.setCurrentRow(0);self.assertEqual(dialog.current_index,0)

    def test_preview_does_not_change_metadata_localization_or_disk(self):
        before=self.document.text_document('meta.txt').text;disk=self.project.read_file('main','meta.txt')
        dialog=self.preview();dialog.next_button.click();dialog.close()
        self.assertEqual(self.document.text_document('meta.txt').text,before);self.assertEqual(self.project.read_file('main','meta.txt'),disk)
        self.assertEqual(self.document.metadata.get_raw('dialogue')[0][1].key,'42');self.assertFalse(self.document.dirty)

    def test_completion_dialogue_uses_current_mode(self):
        self.properties.dialogue_mode.setCurrentIndex(1);dialog=self.preview()
        self.assertEqual(len(dialog.lines),1);self.assertEqual(dialog.lines[0].text,'Finished');self.assertEqual(dialog.mode,'post_mortem')

    def test_missing_or_unknown_role_stays_readable(self):
        self.properties.dialogue_table.cellWidget(0,0).addItem('custom_role');self.properties.dialogue_table.cellWidget(0,0).setCurrentText('custom_role')
        dialog=self.preview();self.assertIn('custom_role',dialog.stage.role_label.text());self.assertIn('未知',dialog.stage.toolTip())
        self.assertEqual(dialog.stage.text_view.toPlainText(),'First ●')

    def test_invalid_resource_directory_reports_error_and_keeps_current_assets(self):
        dialog=self.preview();before=dialog.resources.asset
        with (patch('tclevel.ui.dialogue_preview.QFileDialog.getExistingDirectory',return_value=str(self.root/'invalid')),
              patch.object(EditorMessageBox,'warning') as warning):
            dialog.choose_resources()
        warning.assert_called_once();self.assertEqual(dialog.resources.asset,before)
        self.assertNotIn('dialogue_asset_dir',dialog.views)

    def test_failed_image_export_reports_error(self):
        dialog=self.preview()
        with (patch('tclevel.ui.dialogue_preview.QFileDialog.getSaveFileName',return_value=(str(self.root/'preview.png'),'PNG')),
              patch.object(dialog,'save_image',return_value=False),patch.object(EditorMessageBox,'warning') as warning):
            dialog.export_image()
        warning.assert_called_once()

    def test_long_dialogue_can_scroll_instead_of_clipping(self):
        self.properties.dialogue_table.cellWidget(0,1).setPlainText('\n'.join('Paragraph '+str(i) for i in range(100)))
        dialog=self.preview();self.app.processEvents();self.assertGreater(dialog.stage.text_view.verticalScrollBar().maximum(),0)
        self.assertIn('Paragraph 99',dialog.stage.text_view.toPlainText())

    def test_common_markup_is_safe_and_links_do_not_open_urls(self):
        self.properties.dialogue_table.cellWidget(0,1).setPlainText('[b]Bold[/b]\n[link="https://example.invalid"]Manual[/link]\n[tip]A hint[/tip]\n<img src="file:///private.png">')
        dialog=self.preview();text=dialog.stage.text_view.toPlainText()
        self.assertIn('Bold',text);self.assertIn('Manual',text);self.assertNotIn('[link=',text);self.assertIn('A hint',text)
        self.assertIn('<img src="file:///private.png">',text);self.assertFalse(dialog.stage.text_view.openExternalLinks())

    def test_export_png_contains_the_preview(self):
        dialog=self.preview();path=self.root/'preview.png';self.assertTrue(dialog.save_image(path))
        image=QImage(str(path));self.assertFalse(image.isNull());self.assertGreater(image.width(),400)

    def test_empty_and_invalid_metadata_disable_preview(self):
        self.properties.set_field('dialogue',[]);self.properties.load_dialogue()
        self.assertFalse(self.properties.dialogue_preview_button.isEnabled());self.assertIsNone(self.properties.create_dialogue_preview())
        self.properties.source_editor.setPlainText('dialogue = [')
        self.assertFalse(self.properties.dialogue_preview_button.isEnabled());self.assertIsNone(self.properties.create_dialogue_preview())

    def test_preview_button_opens_dialog_without_writing_metadata(self):
        captured=[];button=self.properties.dialogue_preview_button
        def inspect():
            dialog=QApplication.activeModalWidget();captured.append(dialog.current_index);dialog.reject()
        QTimer.singleShot(0,inspect);button.click()
        self.assertEqual(captured,[0]);self.assertFalse(self.document.dirty)

    def test_centered_means_text_alignment_with_portrait_still_on_left(self):
        from PySide6.QtCore import Qt
        dialog=self.preview();stage=dialog.stage
        self.assertLess(stage.portrait.geometry().right(),stage.text_view.geometry().left())
        self.assertTrue(stage.text_document.begin().blockFormat().alignment() & Qt.AlignHCenter)
        dialog.next_button.click()
        self.assertTrue(stage.text_document.begin().blockFormat().alignment() & Qt.AlignLeft)

    def test_native_mentor_geometry_matches_game_reference(self):
        from tclevel.ui.dialogue_preview import native_mentor_layout
        layout=native_mentor_layout(1508,894,4/3,1828/2947)
        # The attached game screenshot has a popup origin around (34, 29).
        self.assertAlmostEqual(layout['portrait'].height(),745.9333,places=3)
        self.assertAlmostEqual(layout['separator'].x()+34,511.37,delta=1)
        self.assertAlmostEqual(layout['separator'].y()+29,141,delta=1)
        self.assertAlmostEqual(layout['button'].x()+34,919.35,delta=1)
        self.assertAlmostEqual(layout['button'].y()+29,829.67,delta=2)

    def test_native_speaker_choices_and_smiling_portrait(self):
        combo=self.properties.dialogue_table.cellWidget(0,0)
        for name in ('mentor_left','mentor_centered','mentor_smile','info_left','info_centered'):self.assertGreaterEqual(combo.findText(name),0)
        image=QImage(100,150,QImage.Format_ARGB32);image.fill(QColor('#33bb77'));image.save(str(self.root/'asset/dialogue/mentor_smile.png'))
        combo.setCurrentText('mentor_smile');dialog=self.preview()
        self.assertEqual(dialog.stage.portrait_source.toImage().pixelColor(20,20),QColor('#33bb77'))

    def test_game_continue_and_close_buttons_follow_entry_position(self):
        dialog=self.preview();self.assertEqual(dialog.stage.continue_button.text(),'继续')
        dialog.stage.continue_button.click();self.assertEqual(dialog.current_index,1)
        dialog.entries.setCurrentRow(2);self.assertEqual(dialog.stage.continue_button.text(),'关闭')
        dialog.stage.continue_button.click();self.assertFalse(dialog.isVisible())

    def test_inner_left_alignment_returns_to_center_after_closing_tag(self):
        from PySide6.QtCore import Qt
        self.properties.dialogue_table.cellWidget(0,1).setPlainText('Intro\n[left]\nPUSH\nPOP\n[/left]\nSummary')
        document=self.preview().stage.text_document;blocks=[];block=document.begin()
        while block.isValid():blocks.append((block.text(),block.blockFormat().alignment()));block=block.next()
        self.assertEqual([text for text,_ in blocks],['Intro','PUSH','POP','Summary'])
        self.assertTrue(blocks[0][1] & Qt.AlignHCenter);self.assertTrue(blocks[1][1] & Qt.AlignLeft);self.assertTrue(blocks[-1][1] & Qt.AlignHCenter)

    def test_inline_alignment_closing_tag_preserves_that_paragraph(self):
        from PySide6.QtCore import Qt
        self.properties.dialogue_table.cellWidget(0,1).setPlainText('Intro\n[left]PUSH[/left]\n[right]POP[/right]\nSummary')
        block=self.preview().stage.text_document.begin();alignments=[]
        while block.isValid():alignments.append(block.blockFormat().alignment());block=block.next()
        self.assertTrue(alignments[0]&Qt.AlignHCenter);self.assertTrue(alignments[1]&Qt.AlignLeft);self.assertTrue(alignments[2]&Qt.AlignRight);self.assertTrue(alignments[3]&Qt.AlignHCenter)

    def test_loading_close_icon_clears_text_placeholder(self):
        dialog=self.preview();self.assertEqual(dialog.stage.close_button.text(),'×')
        image=QImage(30,30,QImage.Format_ARGB32);image.fill(QColor('white'));image.save(str(self.root/'asset/dialogue/close.png'))
        dialog.stage.reload_resources();self.app.processEvents()
        self.assertFalse(dialog.stage.close_button.icon().isNull());self.assertEqual(dialog.stage.close_button.text(),'')
