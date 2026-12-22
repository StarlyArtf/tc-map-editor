import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from PySide6.QtWidgets import QApplication,QLineEdit
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.metadata import MetaDocument,Symbol,NativeMap
from tclevel.ui.properties import LevelProperties
from tclevel.ui.file_editor import FileEditor


class NativePropertyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);source=self.root/'source'
        for identifier in ['main','a']:
            folder=source/identifier;folder.mkdir(parents=True)
            (folder/'meta.txt').write_text('kind = combinational\nsize = 64\nbackground = 5\ntitle = (31337_123, `Original`)\nunknown = [1, 2]\ndialogue = [(mentor_centered, (42, `Old dialogue`))]\n',encoding='utf-8')
            (folder/'second.si').write_text('// second source\n',encoding='utf-8')
            (folder/'blob.bin').write_bytes(b'\0\xffdata')
        self.project=Project.create(source,self.root/'project');self.workspace=Workspace(self.project);self.document=self.workspace.document('a')
        self.properties=LevelProperties();self.properties.load_document(self.document,self.workspace)
    def tearDown(self):self.properties.close();self.tmp.cleanup()
    def test_form_updates_real_metadata_and_preserves_unknown_and_localization(self):
        self.properties.title_field.setText('Changed');self.properties.title_field.editingFinished.emit()
        self.properties.set_field('kind',Symbol('sequential'));self.properties.size_selector.setValue(500)
        self.properties.flags['no_score'].setChecked(True)
        text=self.document.text_document('meta.txt').text
        self.assertIn('31337_123',text);self.assertIn('unknown = [1, 2]',text)
        self.document.save();parsed=MetaDocument.parse(self.project.read_file('a','meta.txt').decode('utf-8'))
        self.assertEqual(parsed.get('title'),'Changed');self.assertEqual(parsed.get('kind'),'sequential');self.assertEqual(parsed.get('size'),256);self.assertTrue(parsed.get('no_score'))
    def test_title_and_dialogues_show_their_localization_ids(self):
        self.assertTrue(self.properties.title_id_field.isReadOnly())
        self.assertEqual(self.properties.title_id_field.text(),'31337_123')
        self.assertEqual(self.properties.dialogue_table.horizontalHeaderItem(2).text(),'本地化 ID')
        self.assertEqual(self.properties.dialogue_table.item(0,2).text(),'42')
    def test_new_dialogue_row_receives_a_reserved_localization_id(self):
        self.properties.add_dialogue_row(text='New translated line')
        row=self.properties.dialogue_table.rowCount()-1
        identifier=self.properties.dialogue_table.item(row,2).text()
        self.assertRegex(identifier,r'^31337_\d+$')
        self.assertTrue(self.document.project.localization.is_reserved(identifier))
        value=MetaDocument.parse(self.document.text_document('meta.txt').text).get_raw('dialogue')[-1][1]
        self.assertEqual(value.key,identifier)
    def test_editing_an_unlocalized_title_assigns_a_permanent_id_once(self):
        from tclevel.metadata import Localized
        self.document.text_document('meta.txt').set_text('kind = combinational\nsize = 64\ntitle = "Plain title"\n')
        self.properties.load_document(self.document,self.workspace)
        self.assertEqual(self.properties.title_id_field.text(),'无本地化 ID')
        self.properties.title_field.setText('Translated title');self.properties.title_field.editingFinished.emit()
        first=MetaDocument.parse(self.document.text_document('meta.txt').text).get_raw('title')
        self.assertIsInstance(first,Localized)
        self.properties.title_field.setText('Changed again');self.properties.title_field.editingFinished.emit()
        second=MetaDocument.parse(self.document.text_document('meta.txt').text).get_raw('title')
        self.assertEqual(second.key,first.key)
        self.assertEqual(self.properties.title_id_field.text(),first.key)
    def test_editing_an_unlocalized_dialogue_assigns_a_permanent_id(self):
        from tclevel.metadata import Localized
        self.document.text_document('meta.txt').set_text('kind = combinational\nsize = 64\ndialogue = [(mentor_centered, `Plain line`)]\n')
        self.properties.load_document(self.document,self.workspace)
        self.assertEqual(self.properties.dialogue_table.item(0,2).text(),'无本地化 ID')
        editor=self.properties.dialogue_table.cellWidget(0,1);editor.setPlainText('Translated line')
        first=MetaDocument.parse(self.document.text_document('meta.txt').text).get_raw('dialogue')[0][1]
        self.assertIsInstance(first,Localized)
        editor.setPlainText('Changed again')
        second=MetaDocument.parse(self.document.text_document('meta.txt').text).get_raw('dialogue')[0][1]
        self.assertEqual(second.key,first.key)
        self.assertEqual(self.properties.dialogue_table.item(0,2).text(),first.key)
    def test_invalid_raw_source_keeps_buffer_and_blocks_visual_writes(self):
        invalid='size = 64\ndialogue = ['
        self.properties.source_editor.setPlainText(invalid)
        self.assertIsNotNone(self.document.metadata_error)
        self.assertIn('2',self.properties.error_label.text())
        self.assertFalse(self.properties.set_field('title','Lost'))
        self.assertEqual(self.document.text_document('meta.txt').text.replace('\r\n','\n'),invalid)
    def test_budget_and_dialogue_edit_actual_native_fields(self):
        self.properties.set_budget('components_available',NativeMap({Symbol('com_and_bit'):3}))
        self.properties.dialogue_table.cellWidget(0,1).setPlainText('New dialogue')
        self.properties.apply_dialogue()
        document=MetaDocument.parse(self.document.text_document('meta.txt').text)
        self.assertEqual(document.get('components_available')['com_and_bit'],3)
        self.assertEqual(document.get_raw('dialogue')[0][1].key,'42')
        self.assertEqual(document.get_raw('dialogue')[0][1].text,'New dialogue')
    def test_related_text_files_are_independent_and_binary_stays_readonly(self):
        editor=FileEditor();editor.load_document(self.document);editor.open_file('second.si');editor.editor.setPlainText('// edited second')
        self.assertIn('edited second',self.document.text_document('second.si').text)
        editor.open_file('blob.bin');self.assertTrue(editor.editor.isReadOnly())
        self.document.save();self.assertEqual(self.project.read_file('a','blob.bin'),b'\0\xffdata')
        self.assertFalse(self.workspace.document('main').dirty);editor.close()

    def test_dialogue_typing_is_kept_without_an_extra_apply_click(self):
        self.properties.dialogue_table.cellWidget(0,1).setPlainText('Unsaved draft')
        self.assertTrue(self.document.dirty)
        self.properties.load_document(self.workspace.document('main'),self.workspace)
        self.properties.load_document(self.document,self.workspace)
        self.assertEqual(self.properties.dialogue_table.cellWidget(0,1).toPlainText(),'Unsaved draft')

    def test_valid_syntax_with_wrong_field_type_is_reported_instead_of_crashing_form(self):
        self.document.text_document('meta.txt').set_text('kind = misc\nsize = "large"\n')
        self.document.refresh_metadata()
        self.assertIsNotNone(self.document.metadata_error)
        self.assertEqual(self.document.metadata_error.line,2)

    def test_unlock_component_checklist_updates_native_field(self):
        from PySide6.QtCore import Qt
        row=next(self.properties.unlock_list.item(i) for i in range(self.properties.unlock_list.count()) if self.properties.unlock_list.item(i).data(Qt.UserRole)=='com_and_bit')
        row.setCheckState(Qt.Checked)
        self.assertIn('com_and_bit',self.document.metadata.get('unlocks_components'))

    def test_select_all_normal_unlocks_preserves_unknown_items_and_commits_once(self):
        from PySide6.QtCore import Qt
        self.document.set_metadata('unlocks_components',[Symbol('future_component')])
        self.properties.load_document(self.document,self.workspace)
        changes=[];self.properties.changed.connect(lambda:changes.append(True))
        self.properties.select_all_unlocks_button.click()
        self.assertTrue(all(self.properties.unlock_list.item(i).checkState()==Qt.Checked for i in range(self.properties.unlock_list.count())))
        expected={Symbol(self.properties.unlock_list.item(i).data(Qt.UserRole)) for i in range(self.properties.unlock_list.count())}
        expected.add(Symbol('future_component'))
        self.assertEqual(set(self.document.metadata.get('unlocks_components')),expected)
        self.assertEqual(len(changes),1)

    def test_invert_normal_unlocks_preserves_other_categories_and_commits_once(self):
        from PySide6.QtCore import Qt
        self.document.set_metadata('unlocks_components',[Symbol('com_and_bit'),Symbol('future_component')])
        self.properties.load_document(self.document,self.workspace)
        changes=[];self.properties.changed.connect(lambda:changes.append(True))
        self.properties.invert_unlocks_button.click()
        rows={listing.item(i).data(Qt.UserRole):listing.item(i).checkState() for listing in self.properties.unlock_lists.values() for i in range(listing.count())}
        self.assertEqual(rows['com_and_bit'],Qt.Unchecked)
        self.assertEqual(rows['future_component'],Qt.Checked)
        self.assertEqual(rows['com_none'],Qt.Unchecked)
        self.assertNotIn(Symbol('com_and_bit'),self.document.metadata.get('unlocks_components'))
        self.assertNotIn(Symbol('com_none'),self.document.metadata.get('unlocks_components'))
        self.assertEqual(len(changes),1)

    def test_default_numeric_setting_removes_override(self):
        self.properties.set_field('tests',64);self.properties.set_field('tests',-1)
        self.assertNotIn('tests',self.document.metadata.entries)

    def test_numeric_fields_are_plain_inputs_with_unset_placeholder(self):
        for field in self.properties.numbers.values():
            self.assertIsInstance(field,QLineEdit)
            self.assertEqual(field.text(),'')
            self.assertEqual(field.placeholderText(),'默认 / 未设置')

    def test_numeric_input_writes_decimal_and_hex_values_on_commit(self):
        decimals=self.properties.numbers['tests'];decimals.setText('128');decimals.editingFinished.emit()
        hexadecimal=self.properties.numbers['cycle_past_fail'];hexadecimal.setText('0xff');hexadecimal.editingFinished.emit()
        self.assertEqual(self.document.metadata.get('tests'),128)
        self.assertEqual(self.document.metadata.get('cycle_past_fail'),255)

    def test_blank_numeric_input_removes_override(self):
        field=self.properties.numbers['tests'];field.setText('64');field.editingFinished.emit()
        field.clear();field.editingFinished.emit()
        self.assertNotIn('tests',self.document.metadata.entries)
        self.assertNotIn('tests =',self.document.text_document('meta.txt').text)

    def test_invalid_or_out_of_range_numeric_input_does_not_modify_metadata(self):
        field=self.properties.numbers['max_delay'];source=self.document.text_document('meta.txt').text
        for invalid in ('12x','-1','2147483648'):
            field.setText(invalid);field.editingFinished.emit()
            self.assertNotIn('max_delay',self.document.metadata.entries)
            self.assertEqual(self.document.text_document('meta.txt').text,source)
            self.assertIn('非负整数',self.properties.error_label.text())

    def test_leaving_an_already_blank_numeric_field_does_not_dirty_document(self):
        changes=[];self.properties.changed.connect(lambda:changes.append(True))
        self.properties.numbers['tests'].editingFinished.emit()
        self.assertFalse(self.document.dirty)
        self.assertEqual(changes,[])

    def test_recommitting_an_unchanged_numeric_value_does_not_emit_change(self):
        changes=[];self.properties.changed.connect(lambda:changes.append(True));field=self.properties.numbers['tests']
        field.setText('64');field.editingFinished.emit();field.editingFinished.emit()
        self.assertEqual(len(changes),1)


if __name__=='__main__':unittest.main()
