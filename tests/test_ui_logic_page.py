import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QPointF,Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication,QComboBox,QFormLayout,QPushButton,QTableWidget

from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.logic_page import LogicPage


SOURCE='''var value = 1

def get_input(cycle: Int) Input {
    return Input {}
}

def check_output(cycle: Int, input: Input, output: Output) TestResult {
    return pass
}
'''


class LogicPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.project=Project.create_blank(Path(self.tmp.name)/'project')
        self.project.write_file('main','test.si',SOURCE.encode())
        self.workspace=Workspace(self.project);self.level=self.workspace.document('main')
        self.page=LogicPage();self.page.resize(1280,850);self.page.load_document(self.level,self.workspace)
        self.page.show();self.app.processEvents()

    def tearDown(self):self.page.close();self.tmp.cleanup()

    def test_enter_in_library_places_draft_without_mouse(self):
        library=self.page.library;item=next(library.topLevelItem(i).child(j) for i in range(library.topLevelItemCount()) for j in range(library.topLevelItem(i).childCount()) if library.topLevelItem(i).child(j).data(0,Qt.UserRole)=='var')
        before=len(self.page.logic.graph.all_nodes());library.itemActivated.emit(item,0)
        self.assertGreater(len(self.page.logic.graph.all_nodes()),before)
        self.assertIsNone(self.page.canvas.pending_template)

    def test_keyboard_connection_connects_statement_and_filters_other_functions(self):
        page=self.page;section=next(s for s in page.logic.graph.sections if s.function=='check_output')
        draft=page.canvas.place_node('var',page.canvas._section_rects[section.id].center())
        dialog=page.keyboard_connection_dialog()
        output=next(i for i in range(dialog.outputs.count()) if dialog.outputs.itemData(i)[0]==section.id)
        dialog.outputs.setCurrentIndex(output)
        self.assertTrue(all(dialog.inputs.itemData(i)[5]==section.id for i in range(dialog.inputs.count())))
        target=next(i for i in range(dialog.inputs.count()) if dialog.inputs.itemData(i)[0]==draft)
        dialog.inputs.setCurrentIndex(target);dialog.connect_selected()
        self.assertIn('var value = 0',page.logic.source_text);dialog.close()

    def test_refresh_keeps_selected_node_and_source_caret(self):
        page=self.page;node=next(n for n in page.logic.graph.all_nodes().values() if n.kind=='number')
        page.select_node(node.id);cursor=page.code.textCursor();cursor.setPosition(12);page.code.setTextCursor(cursor)
        page.refresh_context();page.update_preview()
        self.assertIn(node.id,page.canvas.selected_nodes());self.assertEqual(page.code.textCursor().position(),12)

    def test_loads_graph_without_enable_or_convert_actions(self):
        labels={button.text() for button in self.page.findChildren(type(self.page.check_button))}
        self.assertNotIn('启用蓝图…',labels)
        self.assertNotIn('转为手写…',labels)
        self.assertIn('get_input',{section.function for section in self.page.logic.graph.sections})
        self.assertIn('check_output',{section.function for section in self.page.logic.graph.sections})

    def test_shows_unchecked_status_without_compiler(self):
        self.assertIn('未检查',self.page.status.text())
        self.assertTrue(self.page.canvas.isEnabled())
    def test_compile_error_marks_its_source_line_red(self):
        from tclevel.simplex import CheckResult,Diagnostic
        identity=self.page.check_identity();fingerprint=self.page.current_check_fingerprint()
        self.page.check_records[identity]=(fingerprint,CheckResult('compile_error',[Diagnostic('bad expression',3)]))
        self.page.refresh_compile_feedback()
        marked=[selection.cursor.blockNumber()+1 for selection in self.page.code.extraSelections() if selection.format.background().color().name()=='#5a252b']
        self.assertEqual(marked,[3])
    def test_editing_source_clears_stale_compile_error_lines(self):
        self.page.code.set_error_lines([3]);self.page.code.setFocus();self.page.code.moveCursor(QTextCursor.End)
        from PySide6.QtTest import QTest
        QTest.keyClicks(self.page.code,' ')
        self.assertEqual(self.page.code.error_line_numbers(),set())

    def test_editing_literal_regenerates_source_and_marks_dirty(self):
        node=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='number')
        self.page.select_node(node.id);self.page.field_editor.setText('2');self.page.commit_field('value')
        self.assertIn('value = 2',self.level.text_document('test.si').text)
        self.assertTrue(self.level.text_document('test.si').dirty)
        self.assertIn('2',self.page.code.toPlainText())

    def test_invalid_source_marks_canvas_stale_and_read_only(self):
        self.level.text_document('test.si').set_text('def broken( {')
        self.page.refresh_from_source()
        self.assertFalse(self.page.canvas.isEnabled())
        self.assertIn('无法解析',self.page.status.text())

    def test_text_change_is_parsed_automatically_when_returning_to_page(self):
        source=SOURCE.replace('value = 1','value = 7')
        self.level.text_document('test.si').set_text(source)
        self.page.refresh_from_source()
        numbers=[node.fields.get('value') for node in self.page.logic.graph.all_nodes().values() if node.kind=='number']
        self.assertIn('7',numbers)

    def test_stale_compile_result_does_not_replace_newer_status(self):
        from tclevel.simplex import CheckResult,Diagnostic
        before=self.page.status.text()
        self.page.check_finished('stale-token',CheckResult('ok',[Diagnostic('old')]))
        self.assertEqual(self.page.status.text(),before)

    def test_large_array_items_are_not_put_in_a_single_line_editor(self):
        source='var data = ['+', '.join(str(index) for index in range(100))+']\n'
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source()
        array=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='array')
        self.page.select_node(array.id)
        self.assertNotIn('items',self.page.property_fields)

    def test_invalid_field_edit_is_reported_without_crashing(self):
        identity=self.page.canvas.place_node('identifier',QPointF(300,300));node=self.page.logic.graph.all_nodes()[identity]
        self.page.select_node(node.id);self.page.field_editor.setText('bad {');self.page.commit_field('name')
        self.assertIn('不会产生有效 Simplex',self.page.status.text())
        self.assertIn('def get_input',self.level.text_document('test.si').text)

    def test_semantic_edit_invalidates_previous_compile_status(self):
        self.page.logic.compile_status='ok';self.page.status.setText('原版编译通过')
        node=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='number')
        self.page.select_node(node.id);self.page.field_editor.setText('9');self.page.commit_field('value')
        self.assertEqual(self.page.logic.compile_status,'unchecked')
        self.assertIn('未检查',self.page.status.text())

    def test_binary_property_labels_use_operand_and_operation_names(self):
        binary=self.page.canvas.place_node('binary',QPointF(300,300));self.page.select_node(binary);self.app.processEvents()
        labels=[]
        for row in range(self.page.form.rowCount()):
            item=self.page.form.itemAt(row,QFormLayout.LabelRole)
            if item and item.widget():labels.append(item.widget().text())
        self.assertIn('A',labels);self.assertIn('B',labels);self.assertIn('运算类型',labels)
        self.assertNotIn('引脚 left',labels);self.assertNotIn('引脚 right',labels);self.assertNotIn('op',labels)

    def test_concat_node_hides_duplicate_operands_and_fixed_operator(self):
        concat=self.page.canvas.place_node('concat',QPointF(300,300));self.page.select_node(concat);self.app.processEvents()
        labels=[]
        for row in range(self.page.form.rowCount()):
            item=self.page.form.itemAt(row,QFormLayout.LabelRole)
            if item and item.widget():labels.append(item.widget().text())
        self.assertNotIn('A',labels);self.assertNotIn('B',labels)
        self.assertNotIn('运算类型',labels);self.assertNotIn('op',labels)

    def test_to_text_hides_argument_from_property_panel(self):
        node=self.page.canvas.place_node('to_text',QPointF(300,300));self.page.select_node(node);self.app.processEvents()
        labels=[]
        for row in range(self.page.form.rowCount()):
            item=self.page.form.itemAt(row,QFormLayout.LabelRole)
            if item and item.widget():labels.append(item.widget().text())
        self.assertNotIn('值',labels);self.assertNotIn('引脚 argument',labels)
        self.assertTrue(any(key[2]=='argument' for key in self.page.canvas.node_items[node].ports))

    def test_test_cycle_node_has_no_property_editors(self):
        node=self.page.canvas.place_node('cycle',QPointF(300,300));self.page.select_node(node);self.app.processEvents()
        self.assertEqual(self.page.property_fields,{})
        texts=[]
        for row in range(self.page.form.rowCount()):
            for role in (QFormLayout.LabelRole,QFormLayout.FieldRole):
                item=self.page.form.itemAt(row,role)
                if item and item.widget() and hasattr(item.widget(),'text') and item.widget().text():texts.append(item.widget().text())
        self.assertEqual(texts,['获取当前测试周期'])

    def test_high_z_node_hides_member_internals_and_labels_field(self):
        high_z=self.page.canvas.place_node('output_is_z',QPointF(300,300));self.page.select_node(high_z);self.app.processEvents()
        labels=[]
        for row in range(self.page.form.rowCount()):
            item=self.page.form.itemAt(row,QFormLayout.LabelRole)
            if item and item.widget():labels.append(item.widget().text())
        self.assertIn('高阻字段',labels)
        self.assertNotIn('引脚 target',labels);self.assertNotIn('name',labels);self.assertNotIn('target',labels)

    def test_function_call_automatically_uses_defined_parameter_count(self):
        source=SOURCE+'\ndef sum_two(a: Int, b: Int) Int { return a + b }\n'
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source()
        call=self.page.canvas.place_node('call',QPointF(300,300));self.page.select_node(call);self.app.processEvents()
        field=self.page.call_function_combo;field.setCurrentText('sum_two');field.activated.emit(field.currentIndex());self.app.processEvents()
        from tclevel.logic_authoring import children
        section=self.page.logic.graph.section_for_node(call);arguments=[edge for edge in children(section,call) if edge.role=='argument']
        self.assertEqual(len(arguments),2)
        field=self.page.call_function_combo;field.setCurrentText('ui_set_position');field.activated.emit(field.currentIndex());self.app.processEvents()
        section=self.page.logic.graph.section_for_node(call);self.assertEqual(len([edge for edge in children(section,call) if edge.role=='argument']),3)
        field=self.page.call_function_combo;field.setCurrentText('sum_two');field.activated.emit(field.currentIndex());self.app.processEvents()
        section=self.page.logic.graph.section_for_node(call);self.assertEqual(len([edge for edge in children(section,call) if edge.role=='argument']),2)
        self.assertFalse(any(button.text()=='添加调用参数' for button in self.page.findChildren(QPushButton)))

    def test_statement_function_call_uses_the_same_automatic_parameter_count(self):
        source=SOURCE+'\ndef sum_two(a: Int, b: Int) Int { return a + b }\n'
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source()
        call=self.page.canvas.place_node('call_statement',QPointF(300,300));self.page.select_node(call);self.app.processEvents()
        field=self.page.call_function_combo;field.setCurrentText('sum_two');field.activated.emit(field.currentIndex());self.app.processEvents()
        from tclevel.logic_authoring import child,children
        section=self.page.logic.graph.section_for_node(call);effective=child(section,call,'expression')
        self.assertEqual(len([edge for edge in children(section,effective.id) if edge.role=='argument']),2)

    def test_opening_call_function_selector_without_changes_keeps_it_visible(self):
        import shiboken6
        call=self.page.canvas.place_node('call',QPointF(300,300));self.page.select_node(call);self.app.processEvents()
        field=self.page.call_function_combo
        field.lineEdit().editingFinished.emit();self.app.processEvents()
        self.assertTrue(shiboken6.isValid(field))
        self.assertIs(self.page.call_function_combo,field)

    def test_set_error_node_uses_special_title_and_only_shows_its_parameter(self):
        source=SOURCE.replace('return pass','set_error("message")\nreturn pass')
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source()
        node=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='expression_statement')
        self.page.select_node(node.id);self.app.processEvents()
        self.assertEqual(self.page.canvas.node_items[node.id].title,'设置错误提示')
        labels=[]
        for row in range(self.page.form.rowCount()):
            item=self.page.form.itemAt(row,QFormLayout.LabelRole)
            if item and item.widget():labels.append(item.widget().text())
        self.assertIn('错误消息',labels)
        self.assertNotIn('调用函数',labels)
        self.assertNotIn('引脚 argument',labels)

    def test_array_node_exposes_length_fill_tools_and_value_table(self):
        self.level.text_document('test.si').set_text('var data = [1, 2, 3]\n'+SOURCE);self.page.refresh_from_source()
        array=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='array')
        self.page.select_node(array.id);self.app.processEvents()
        table=self.page.array_table
        self.assertIsInstance(table,QTableWidget)
        self.assertEqual(table.rowCount(),3)
        self.assertEqual([table.item(row,1).text() for row in range(3)],['1','2','3'])
        self.assertEqual(self.page.array_length_input.text(),'3')
        self.assertIsInstance(self.page.array_fill_mode,QComboBox)

    def test_array_length_fill_and_cell_edits_apply_to_source(self):
        self.level.text_document('test.si').set_text('var data = [1]\n'+SOURCE);self.page.refresh_from_source()
        array=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='array')
        self.page.select_node(array.id);self.app.processEvents()
        self.page.array_length_input.setText('4');self.page.array_fill_mode.setCurrentText('全 0');self.page.generate_array_button.click();self.app.processEvents()
        self.assertEqual(self.page.array_table.rowCount(),4)
        self.assertEqual([self.page.array_table.item(row,1).text() for row in range(4)],['0']*4)
        self.page.array_table.item(2,1).setText('false');self.page.apply_array_button.click();self.app.processEvents()
        self.assertIn('var data = [0, 0, false, 0,]',self.page.logic.source_text)
        table=self.page.array_table;table.item(1,1).setText('U8 7')
        self.page.array_length_input.setText('2');self.page.array_fill_mode.setCurrentText('自定义值');self.page.array_fill_value.setText('"x"');self.page.generate_array_button.click();self.app.processEvents()
        self.assertEqual([self.page.array_table.item(row,1).text() for row in range(2)],['"x"','"x"'])
        self.page.array_table.item(1,1).setText('U8 7')
        self.page.apply_array_button.click();self.app.processEvents()
        self.assertIn('var data = ["x", U8 7,]',self.page.logic.source_text)

    def test_struct_literal_exposes_type_and_field_table(self):
        self.level.text_document('test.si').set_text('var point = Point { x: 1, y: U8 2 }\n'+SOURCE);self.page.refresh_from_source()
        struct=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='struct_literal')
        self.page.select_node(struct.id);self.app.processEvents()
        self.assertEqual(self.page.canvas.node_items[struct.id].title,'构造结构体')
        self.assertFalse(any(item.node.kind=='field' for item in self.page.canvas.node_items.values()))
        self.assertEqual(self.page.struct_type_input.text(),'Point')
        table=self.page.struct_fields_table
        self.assertEqual(table.rowCount(),2)
        self.assertEqual([table.cellWidget(row,0).currentText() for row in range(2)],['Int','U8'])
        self.assertEqual([table.item(row,1).text() for row in range(2)],['x','y'])
        self.assertEqual([table.item(row,2).text() for row in range(2)],['1','2'])

    def test_struct_table_adds_edits_and_removes_fields(self):
        self.level.text_document('test.si').set_text('var point = Point { x: 1, y: U8 2 }\n'+SOURCE);self.page.refresh_from_source()
        struct=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='struct_literal')
        self.page.select_node(struct.id);self.app.processEvents()
        table=self.page.struct_fields_table;table.item(0,2).setText('3');self.page.struct_add_field_button.click();self.app.processEvents()
        table=self.page.struct_fields_table;table.cellWidget(2,0).setCurrentText('Bool');table.item(2,1).setText('enabled');table.item(2,2).setText('false')
        self.page.struct_apply_button.click();self.app.processEvents()
        self.assertIn('var point = Point {x: Int 3, y: U8 2, enabled: false}',self.page.logic.source_text)
        table=self.page.struct_fields_table;table.selectRow(2);self.page.struct_remove_field_button.click();self.app.processEvents()
        self.page.struct_apply_button.click();self.app.processEvents()
        self.assertNotIn('enabled: false',self.page.logic.source_text)

    def test_custom_struct_and_enum_types_are_available_in_type_selectors(self):
        from tclevel.ui.logic_canvas import type_color
        source='''type Point Struct { x: Int, y: U8 }
type Color Enum[red, green, blue]
def get_y(value: Point) U8 { return value.y }
var point = Point {x: 1, y: U8 2}
var color = Color red
'''+SOURCE
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source()
        struct=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='struct_literal')
        self.page.select_node(struct.id);self.app.processEvents()
        self.assertTrue(hasattr(self.page.struct_type_input,'text'));self.assertEqual(self.page.struct_type_input.text(),'Point')
        field_types=set(self.page.struct_fields_table.cellWidget(0,0).itemText(i) for i in range(self.page.struct_fields_table.cellWidget(0,0).count()))
        self.assertTrue({'Point','Color'}<=field_types)
        cast=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='cast' and node.fields.get('type')=='Color')
        self.page.select_node(cast.id);self.app.processEvents()
        self.assertTrue({'Point','Color'}<=set(self.page.type_value_combo.itemText(i) for i in range(self.page.type_value_combo.count())))
        self.assertEqual(self.page.canvas.node_items[cast.id].ports['data','out','value',0].pin.type_name,'Color')
        member=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='member' and node.fields.get('name')=='y')
        self.assertEqual(self.page.canvas.node_items[member.id].ports['data','out','value',0].pin.type_name,'U8')
        self.assertNotEqual(type_color('Point'),type_color('Color'))

    def test_struct_constructor_rejects_scalar_and_enum_main_types(self):
        source='''type Point Struct { x: Int, y: U8 }
type Color Enum[red, green, blue]
var point = Point {x: 1, y: U8 2}
'''+SOURCE
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source()
        struct=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='struct_literal')
        self.page.select_node(struct.id);self.app.processEvents()
        self.assertFalse(hasattr(self.page.struct_type_input,'count'))
        for invalid_type in ('U9','Color'):
            self.page.struct_type_input.setText(invalid_type);self.page.struct_apply_button.click();self.app.processEvents()
            self.assertIn('结构体',self.page.status.text())
            node=self.page.logic.graph.all_nodes()[struct.id]
            self.assertEqual(node.fields.get('type'),'Point')

    def test_type_definition_name_rejects_keywords_and_existing_types(self):
        source='''type Point Struct { x: Int, y: U8 }
var point = Point {x: 1, y: U8 2}
'''+SOURCE
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source()
        definition=self.page.canvas.place_node('struct_type',QPointF(300,400));self.page.select_node(definition);self.app.processEvents()
        self.page.type_definition_name.setText('Point');self.page.type_definition_apply_button.click();self.app.processEvents()
        self.assertIn('已存在',self.page.status.text());self.assertEqual(self.page.logic.source_text.count('type Point Struct'),1)
        self.page.type_definition_name.setText('def');self.page.type_definition_apply_button.click();self.app.processEvents()
        self.assertIn('关键字',self.page.status.text())

    def test_struct_and_enum_definition_editors_apply_structured_members(self):
        struct=self.page.canvas.place_node('struct_type',QPointF(100,300));self.page.select_node(struct);self.app.processEvents()
        self.assertEqual(self.page.type_definition_name.text(),'CustomStruct')
        self.assertEqual(self.page.type_definition_table.rowCount(),1)
        self.page.type_definition_name.setText('Point');self.page.type_definition_table.cellWidget(0,1).setCurrentText('U8');self.page.type_definition_table.item(0,0).setText('x')
        self.page.type_definition_add_button.click();self.app.processEvents()
        self.page.type_definition_table.cellWidget(1,1).setCurrentText('Int');self.page.type_definition_table.item(1,0).setText('y')
        self.page.type_definition_apply_button.click();self.app.processEvents()
        self.assertIn('type Point Struct {',self.page.logic.source_text);self.assertIn('x: U8',self.page.logic.source_text);self.assertIn('y: Int',self.page.logic.source_text)
        self.assertNotIn('type type',self.page.logic.source_text)
        self.page.refresh_from_source();point_node=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='type_decl' and str(node.fields.get('text','')).startswith('Point Struct {'))
        self.page.select_node(point_node.id);self.app.processEvents();self.assertTrue(hasattr(self.page,'type_definition_name'))
        enum=self.page.canvas.place_node('enum_type',QPointF(400,300));self.page.select_node(enum);self.app.processEvents()
        self.assertEqual(self.page.type_definition_name.text(),'CustomEnum')
        self.page.type_definition_name.setText('Color');self.page.type_definition_table.item(0,0).setText('Red');self.page.type_definition_table.item(1,0).setText('Green');self.page.type_definition_apply_button.click();self.app.processEvents()
        self.assertIn('type Color Enum[Red, Green]',self.page.logic.source_text)

    def test_declaration_property_panel_has_no_stale_visible_controls(self):
        from PySide6.QtWidgets import QPlainTextEdit
        type_id=self.page.canvas.place_node('type',QPointF(100,300));self.page.select_node(type_id);self.app.processEvents()
        extern_id=self.page.canvas.place_node('extern',QPointF(300,300));self.page.select_node(extern_id);self.app.processEvents()
        editors=[editor for editor in self.page.property_panel.findChildren(QPlainTextEdit) if editor.isVisible()]
        buttons=[button for button in self.page.property_panel.findChildren(QPushButton) if button.isVisible() and button.text()=='应用声明']
        self.assertEqual(len(editors),1);self.assertEqual(len(buttons),0)
        editors[0].setPlainText('windows_x64 changed_library');self.assertTrue(self.page.flush_property_edits());self.app.processEvents()
        self.assertIn('extern windows_x64 changed_library',self.page.logic.source_text)

    def test_unconnected_asm_declaration_explains_why_source_is_unchanged(self):
        from PySide6.QtWidgets import QPlainTextEdit
        asm=self.page.canvas.place_node('asm',QPointF(300,300));self.page.select_node(asm);self.app.processEvents()
        editor=next(editor for editor in self.page.property_panel.findChildren(QPlainTextEdit) if editor.isVisible() and editor.toPlainText().startswith('x86_64'))
        editor.setPlainText('x86_64 {\nmov rax, 1\n}');self.assertTrue(self.page.flush_property_edits());self.app.processEvents()
        self.assertIn('未连接草稿',self.page.status.text())

    def test_unsigned_and_signed_pins_use_family_colors_and_type_tooltips(self):
        from tclevel.ui.logic_canvas import type_color
        source='var u8_value = U8 1\nvar u16_value = U16 2\nvar s8_value = S8 -1\n'+SOURCE
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source()
        casts={node.fields.get('type'):node for node in self.page.logic.graph.all_nodes().values() if node.kind=='cast'}
        u8_port=self.page.canvas.node_items[casts['U8'].id].ports['data','out','value',0]
        u16_port=self.page.canvas.node_items[casts['U16'].id].ports['data','out','value',0]
        s8_port=self.page.canvas.node_items[casts['S8'].id].ports['data','out','value',0]
        self.assertEqual(u8_port.pin.type_name,'U8')
        self.assertEqual(s8_port.pin.type_name,'S8')
        self.assertEqual(type_color('U8'),type_color('U16'))
        self.assertNotEqual(type_color('U8'),type_color('S8'))
        self.assertIn('U8',u8_port.toolTip())
        self.assertIn('S8',s8_port.toolTip())
        u8_declaration=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='global_var' and node.fields.get('name')=='u8_value')
        input_port=self.page.canvas.node_items[u8_declaration.id].ports['data','in','value',0]
        self.assertEqual(input_port.pin.type_name,'U8')
        self.assertIn('U8',input_port.pin.label)
        wire=next(item for item in self.page.canvas.edge_items if item.source.pin.owner==casts['U8'].id and item.target.pin.owner==u8_declaration.id)
        self.assertEqual(wire.pen().color().name(),type_color('U8').name())

    def test_binary_result_type_override_updates_pin_type_without_changing_source(self):
        binary=self.page.canvas.place_node('binary',QPointF(300,300));self.page.select_node(binary);self.app.processEvents()
        source=self.page.logic.source_text
        field=self.page.node_type_combo;field.setCurrentText('U8');field.activated.emit(field.currentIndex());self.app.processEvents()
        node=self.page.logic.graph.all_nodes()[binary]
        self.assertEqual(node.fields.get('type'),'U8')
        port=self.page.canvas.node_items[binary].ports['data','out','value',0]
        self.assertEqual(port.pin.type_name,'U8')
        self.assertEqual(self.page.logic.source_text,source)

    def test_function_call_argument_pins_use_declared_parameter_types(self):
        source=SOURCE+'\ndef typed_args(flag: Bool, data: U8) Str { return "" }\n'
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source()
        call=self.page.canvas.place_node('call',QPointF(300,300));self.page.select_node(call);self.app.processEvents()
        field=self.page.call_function_combo;field.setCurrentText('typed_args');field.activated.emit(field.currentIndex());self.app.processEvents()
        ports=self.page.canvas.node_items[call].ports
        self.assertEqual(ports['data','in','argument',0].pin.type_name,'Bool')
        self.assertEqual(ports['data','in','argument',1].pin.type_name,'U8')

    def test_input_output_pin_types_come_from_level_circuit(self):
        from tclevel.codec import CircuitData,Component
        self.level.circuit.data=CircuitData(components=[Component(61,0,0,permanent_id=1,user_label='A',word_size=8),Component(69,2,0,permanent_id=2,user_label='Result',word_size=4),Component(69,4,0,permanent_id=3,user_label='Carry',word_size=2)])
        source='''def get_input(cycle: Int) Input { return Input {} }
def check_output(cycle: Int, input: Input, output: Output) TestResult {
    if input.a != output.result { return fail }
    if output.result_is_z { return fail }
    return pass
}
'''
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source()
        nodes=self.page.logic.graph.all_nodes()
        input_read=next(node for node in nodes.values() if node.kind=='input_read')
        output_read=next(node for node in nodes.values() if node.kind=='output_read')
        output_is_z=next(node for node in nodes.values() if node.kind=='output_is_z')
        self.assertEqual(self.page.canvas.node_items[input_read.id].ports['data','out','value',0].pin.type_name,'U8')
        self.assertEqual(self.page.canvas.node_items[output_read.id].ports['data','out','value',0].pin.type_name,'U4')
        self.assertEqual(self.page.canvas.node_items[output_is_z.id].ports['data','out','value',0].pin.type_name,'Bool')

    def test_io_read_nodes_offer_level_circuit_pin_selectors(self):
        from tclevel.codec import CircuitData,Component
        self.level.circuit.data=CircuitData(components=[Component(61,0,0,permanent_id=1,user_label='A',word_size=8),Component(69,2,0,permanent_id=2,user_label='Result',word_size=4),Component(69,4,0,permanent_id=3,user_label='Carry',word_size=2)])
        source='''def get_input(cycle: Int) Input { return Input {} }
def check_output(cycle: Int, input: Input, output: Output) TestResult {
    if input.a != output.result { return fail }
    if output.result_is_z { return fail }
    return pass
}
'''
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source()
        nodes=self.page.logic.graph.all_nodes()
        input_read=next(node for node in nodes.values() if node.kind=='input_read')
        output_read=next(node for node in nodes.values() if node.kind=='output_read')
        output_is_z=next(node for node in nodes.values() if node.kind=='output_is_z')
        self.page.select_node(input_read.id);self.app.processEvents()
        self.assertIsInstance(self.page.io_field_combo,QComboBox);self.assertFalse(self.page.io_field_combo.isEditable());self.assertIn('a',[self.page.io_field_combo.itemText(i) for i in range(self.page.io_field_combo.count())])
        self.page.select_node(output_read.id);self.app.processEvents()
        output_options=[self.page.io_field_combo.itemText(i) for i in range(self.page.io_field_combo.count())]
        self.assertIn('result',output_options);self.assertIn('result_is_z',output_options)
        self.page.select_node(output_is_z.id);self.app.processEvents()
        high_z_options=[self.page.io_field_combo.itemText(i) for i in range(self.page.io_field_combo.count())]
        self.assertIn('result_is_z',high_z_options);self.assertIn('carry_is_z',high_z_options);self.assertNotIn('result',high_z_options)
        item=self.page.canvas.node_items[output_is_z.id];self.assertIsInstance(item.inline_editors['name'],QComboBox);self.assertFalse(item.inline_editors['name'].isEditable())
        combo=self.page.io_field_combo;combo.setCurrentText('carry_is_z');combo.activated.emit(combo.currentIndex());self.app.processEvents()
        self.assertEqual(self.page.logic.graph.all_nodes()[output_is_z.id].fields.get('name'),'carry_is_z')
        self.assertIn('output.carry_is_z',self.page.logic.source_text)


if __name__=='__main__':
    unittest.main()
