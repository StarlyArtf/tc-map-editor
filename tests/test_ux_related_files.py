import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt,QPoint,QRect
from PySide6.QtWidgets import QApplication,QDialogButtonBox
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow,QMessageBox,NewTextFileDialog
from tclevel.ui.window_chrome import EditorDialog


class RelatedFileActionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        source=self.root/'source/main';source.mkdir(parents=True)
        (source/'meta.txt').write_text('kind = misc\nsize = 64\n',encoding='utf-8')
        (source/'a.txt').write_bytes(b'a');(source/'b.txt').write_bytes(b'b')
        self.project=Project.create(source.parent,self.root/'project')
        self.window=MainWindow(settings_path=self.root/'session.json');self.window.load_project(self.project)
        self.editor=self.window.file_editor;self.window.pages.setCurrentWidget(self.editor)

    def tearDown(self):
        self.window.discard_on_close=True;self.window.close();self.tmp.cleanup()

    def menu(self,name=None):
        self.assertTrue(hasattr(self.editor,'create_file_menu'),'相关文件缺少右键菜单')
        item=next((self.editor.files.item(i) for i in range(self.editor.files.count()) if self.editor.files.item(i).text()==name),None)
        menu=self.editor.create_file_menu(item);self.addCleanup(menu.deleteLater)
        return {a.text():a for a in menu.actions() if not a.isSeparator()}

    def test_file_and_blank_area_menus_offer_four_actions(self):
        actions=self.menu('a.txt')
        self.assertEqual(set(actions),{'新建文件…','导入文件…','重命名…','删除文件…'})
        self.assertTrue(all(a.isEnabled() for a in actions.values()))
        blank=self.menu();self.assertFalse(blank['删除文件…'].isEnabled());self.assertFalse(blank['重命名…'].isEnabled())
        self.assertTrue(blank['新建文件…'].isEnabled());self.assertTrue(blank['导入文件…'].isEnabled())
        self.assertEqual(self.editor.files.contextMenuPolicy(),Qt.CustomContextMenu)

    def test_delete_uses_right_clicked_file_not_current_selection(self):
        self.editor.select_file('a.txt');self.editor.editor.setPlainText('a draft')
        action=self.menu('b.txt')['删除文件…']
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):action.trigger()
        self.assertTrue(self.project.file_path('main','a.txt').exists());self.assertFalse(self.project.file_path('main','b.txt').exists())
        self.assertEqual(self.window.current_document.text_document('a.txt').text,'a draft')

    def test_cancel_delete_keeps_draft_and_disk(self):
        self.editor.select_file('a.txt');self.editor.editor.setPlainText('draft')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Cancel):self.menu('a.txt')['删除文件…'].trigger()
        self.assertEqual(self.editor.editor.toPlainText(),'draft');self.assertEqual(self.project.read_file('main','a.txt'),b'a')

    def test_confirm_delete_refreshes_list_and_cannot_reappear_on_save(self):
        self.editor.select_file('a.txt');self.editor.editor.setPlainText('draft')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):self.menu('a.txt')['删除文件…'].trigger()
        self.assertNotIn('a.txt',[self.editor.files.item(i).text() for i in range(self.editor.files.count())])
        self.assertTrue(self.window.save_current());self.assertFalse(self.project.file_path('main','a.txt').exists())

    def test_rename_opens_new_name_and_keeps_unsaved_text(self):
        self.assertTrue(hasattr(self.window,'rename_related_file'))
        self.editor.select_file('a.txt');self.editor.editor.setPlainText('draft')
        self.window.rename_related_file('a.txt',new_name='notes.si')
        self.assertEqual(self.editor.current_relative,'notes.si');self.assertEqual(self.editor.editor.toPlainText(),'draft')
        self.assertTrue(self.window.save_current());self.assertEqual(self.project.read_file('main','notes.si'),b'draft')
        self.assertFalse(self.project.file_path('main','a.txt').exists())

    def test_import_binary_refreshes_preview_without_changing_external_source(self):
        self.assertTrue(hasattr(self.window,'import_related_files'))
        source=self.root/'hint_0.data';source.write_bytes(b'\0\xffbinary')
        self.window.import_related_files(paths=[str(source)])
        self.assertEqual(self.editor.current_relative,'hint_0.data');self.assertTrue(self.editor.editor.isReadOnly())
        self.assertEqual(self.project.read_file('main','hint_0.data'),source.read_bytes())

    def test_import_overwrite_requires_confirmation_and_clears_old_draft(self):
        self.assertTrue(hasattr(self.window,'import_related_files'))
        self.editor.select_file('a.txt');self.editor.editor.setPlainText('old draft')
        source=self.root/'a.txt';source.write_bytes(b'imported')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.No):self.window.import_related_files(paths=[str(source)])
        self.assertEqual(self.editor.editor.toPlainText(),'old draft')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):self.window.import_related_files(paths=[str(source)])
        self.assertEqual(self.editor.editor.toPlainText(),'imported');self.assertTrue(self.window.save_current())
        self.assertEqual(self.project.read_file('main','a.txt'),b'imported')

    def test_stale_menu_does_not_mutate_switched_project(self):
        action=self.menu('a.txt')['删除文件…'];other=Project.create(self.root/'source',self.root/'other')
        self.window.load_project(other)
        with patch.object(QMessageBox,'question') as confirm:action.trigger()
        confirm.assert_not_called();self.assertTrue(self.project.file_path('main','a.txt').exists());self.assertTrue(other.file_path('main','a.txt').exists())

    def test_project_switch_during_delete_confirmation_is_respected(self):
        action=self.menu('a.txt')['删除文件…'];other=Project.create(self.root/'source',self.root/'other')
        def switch(*args):self.window.load_project(other);return QMessageBox.Yes
        with patch.object(QMessageBox,'question',side_effect=switch):action.trigger()
        self.assertTrue(self.project.file_path('main','a.txt').exists());self.assertTrue(other.file_path('main','a.txt').exists())

    def test_core_files_have_fixed_name_explanation(self):
        for name in ['meta.txt','test.si']:
            if not self.editor.files.findItems(name,Qt.MatchExactly):continue
            actions=self.menu(name)
            for label in ['重命名…','删除文件…']:
                self.assertFalse(actions[label].isEnabled());self.assertIn('固定',actions[label].toolTip())

    def test_new_file_dialog_supports_extensions_and_custom_window_frame(self):
        dialog=NewTextFileDialog(self.project,'main','custom.shader.si',self.window);self.addCleanup(dialog.deleteLater)
        self.assertIsInstance(dialog,EditorDialog)
        self.assertTrue(dialog.windowFlags() & Qt.FramelessWindowHint)
        self.assertTrue(dialog.buttons.button(QDialogButtonBox.Ok).isEnabled())
        self.window.create_level_text_file('main','custom.shader.si')
        self.assertEqual(self.editor.current_relative,'custom.shader.si');self.assertTrue(self.project.file_path('main','custom.shader.si').exists())

    def test_deleted_optional_shortcut_file_disappears_from_list(self):
        self.window.create_level_text_file('main','new_program.asm')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):self.menu('new_program.asm')['删除文件…'].trigger()
        self.assertNotIn('new_program.asm',[self.editor.files.item(i).text() for i in range(self.editor.files.count())])
        self.editor.file_shortcuts['new_program.asm'].click()
        self.assertEqual(self.editor.current_relative,'new_program.asm');self.assertFalse(self.project.file_path('main','new_program.asm').exists())

    def test_import_metadata_reloads_properties_without_closing_other_tabs(self):
        self.project.create_level('other','Other');self.window.open_level('other')
        other=self.window.current_document;other.text_document('notes.txt').set_text('other draft')
        self.window.open_level('main')
        source=self.root/'meta.txt';source.write_bytes(b'kind = misc\nsize = 90\ntitle = "Replacement"\n')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):self.window.import_related_files(paths=[str(source)])
        self.assertEqual(self.window.current_document.metadata.get('size'),90)
        self.assertEqual(self.window.current_document.title,'Replacement')
        self.assertEqual(self.window.circuit_view.size,90)
        self.assertIs(self.window.open_documents['other'],other);self.assertTrue(other.dirty)
        self.assertEqual(self.editor.current_relative,'meta.txt')

    def test_import_circuit_refreshes_actual_canvas_model(self):
        from tclevel.codec import CircuitData,Component,encode_circuit
        source=self.root/'circuit.data';source.write_bytes(encode_circuit(CircuitData(components=[Component(kind=2,x=4,y=5,permanent_id=1)])))
        self.window.import_related_files(paths=[str(source)])
        self.assertEqual([(c.x,c.y) for c in self.window.current_document.circuit.data.components],[(4,5)])
        self.assertIs(self.window.circuit_view.document,self.window.current_document.circuit)
        self.assertTrue(self.editor.editor.isReadOnly())

    def test_import_script_refreshes_blueprint_source_and_stays_saved(self):
        source=self.root/'test.si';source.write_bytes(b'def get_input(cycle: Int) Input { return Input {} }\n')
        self.window.import_related_files(paths=[str(source)])
        self.assertEqual(self.window.current_document.unified_logic.source_text,source.read_text())
        self.assertTrue(self.window.save_current());self.assertEqual(self.project.read_file('main','test.si'),source.read_bytes())

    def test_core_import_can_cancel_or_save_pending_edits_before_reload(self):
        self.editor.select_file('a.txt');self.editor.editor.setPlainText('keep my draft')
        source=self.root/'meta.txt';source.write_bytes(b'kind = misc\nsize = 90\n')
        with patch.object(QMessageBox,'question',side_effect=[QMessageBox.Yes,QMessageBox.Cancel]):
            self.assertFalse(self.window.import_related_files(paths=[str(source)]))
        self.assertEqual(self.window.current_document.metadata.get('size'),64)
        self.assertEqual(self.project.read_file('main','a.txt'),b'a')
        with patch.object(QMessageBox,'question',side_effect=[QMessageBox.Yes,QMessageBox.Save]):
            self.assertTrue(self.window.import_related_files(paths=[str(source)]))
        self.assertEqual(self.window.current_document.metadata.get('size'),90)
        self.assertEqual(self.project.read_file('main','a.txt'),b'keep my draft')

    def test_invalid_core_import_does_not_save_or_replace_anything(self):
        self.editor.select_file('a.txt');self.editor.editor.setPlainText('unsaved')
        source=self.root/'meta.txt';source.write_bytes(b'kind = [')
        with patch.object(self.window,'show_error') as error,patch.object(QMessageBox,'question') as confirm:
            self.assertFalse(self.window.import_related_files(paths=[str(source)]))
        error.assert_called_once();confirm.assert_not_called()
        self.assertEqual(self.project.read_file('main','a.txt'),b'a')
        self.assertEqual(self.window.current_document.text_document('a.txt').text,'unsaved')

    def test_rename_dialog_uses_custom_frame_and_keeps_extension_editable(self):
        from tclevel.ui.file_editor import RenameFileDialog
        dialog=RenameFileDialog('old.txt',self.window);self.addCleanup(dialog.deleteLater)
        self.assertIsInstance(dialog,EditorDialog);self.assertTrue(dialog.windowFlags() & Qt.FramelessWindowHint)
        self.assertEqual(dialog.filename.selectedText(),'old')
        dialog.filename.setText('new.asm');self.assertTrue(dialog.buttons.button(QDialogButtonBox.Ok).isEnabled())
        dialog.filename.setText('../bad');self.assertFalse(dialog.buttons.button(QDialogButtonBox.Ok).isEnabled())

    @unittest.skipUnless(os.name=='nt','Windows case-insensitive files')
    def test_optional_shortcut_uses_existing_filename_case_and_buffer(self):
        self.project.write_file('main','default.ISA',b'original');self.editor.load_document(self.window.current_document)
        self.editor.select_file('default.ISA');self.editor.editor.setPlainText('keep this draft')
        text=self.editor.current_text;self.editor.file_shortcuts['default.isa'].click()
        self.assertIs(self.editor.current_text,text);self.assertEqual(self.editor.editor.toPlainText(),'keep this draft')
        names=[self.editor.files.item(i).text().casefold() for i in range(self.editor.files.count())]
        self.assertEqual(names.count('default.isa'),1)

    def test_image_import_overwrite_and_delete_refresh_designer_without_saving_ui_draft(self):
        from PySide6.QtGui import QImage,QColor
        document=self.window.current_document
        ui='[image id="pic" file="sample.png"]\n[text id="label" text="unsaved"]\n'
        document.apply_ui_text(ui);self.window.designer.reload_source();designer=self.window.designer
        widget=next(w for w in designer.layout_document.widgets if w.export_id=='pic')
        designer.select_widget(widget.uid);scale=designer.view.transform().m11()
        def rendering():return designer.items[widget.uid].rendering
        self.assertTrue(rendering().missing)
        source=self.root/'sample.png';image=QImage(20,10,QImage.Format_ARGB32);image.fill(QColor('red'));image.save(str(source))
        self.window.import_related_files(paths=[str(source)])
        self.assertFalse(rendering().missing);self.assertEqual(rendering().image.pixelColor(0,0),QColor('red'))
        image=QImage(40,30,QImage.Format_ARGB32);image.fill(QColor('blue'));image.save(str(source))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):self.window.import_related_files(paths=[str(source)])
        self.assertEqual(rendering().image.pixelColor(0,0),QColor('blue'));self.assertEqual(rendering().image.width(),40)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):self.window.delete_related_file('sample.png')
        self.assertTrue(rendering().missing)
        self.assertEqual(document.text_document('ui.txt').text,ui);self.assertTrue(document.text_document('ui.txt').dirty)
        self.assertFalse(self.project.file_path('main','ui.txt').exists())
        self.assertEqual(designer.current_uid,widget.uid);self.assertEqual(designer.view.transform().m11(),scale)

    def test_dialog_confirmation_buttons_remain_visible_at_large_scale(self):
        from tclevel.ui.file_editor import RenameFileDialog
        for scale in (150,200):
            self.window.appearance.change('light',scale)
            for dialog in [NewTextFileDialog(self.project,'main','notes.custom.si',self.window),RenameFileDialog('a.txt',self.window)]:
                self.addCleanup(dialog.deleteLater);dialog.show();self.app.processEvents()
                for button in dialog.buttons.buttons():
                    bounds=QRect(button.mapTo(dialog,QPoint()),button.size())
                    self.assertTrue(dialog.rect().contains(bounds),f'{scale}%: {button.text()} is outside the dialog')
                dialog.reject()
