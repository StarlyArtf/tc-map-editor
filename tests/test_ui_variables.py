import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QPointF,Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QComboBox,QLineEdit

from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.logic_page import LogicPage


SOURCE='''type Fixed S32
var global_count = U8 2
var message = "hello"
def first() Int {
    var local_count = U16 3
    return Int local_count
}
def second() Int {
    var local_count = Bool false
    return 0
}
'''


class VariableUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();project=Project.create_blank(Path(self.tmp.name)/'p')
        project.write_file('main','test.si',SOURCE.encode());self.workspace=Workspace(project);self.level=self.workspace.document('main')
        self.page=LogicPage();self.page.resize(1500,1000);self.page.load_document(self.level,self.workspace);self.page.show();self.app.processEvents()

    def tearDown(self):self.page.close();self.tmp.cleanup()

    def test_variable_panel_groups_globals_and_functions(self):
        panel=self.page.variable_panel
        self.assertEqual([panel.tree.topLevelItem(i).text(0) for i in range(panel.tree.topLevelItemCount())],['全局变量','first','second'])
        self.assertEqual([panel.function_combo.itemText(i) for i in range(panel.function_combo.count())],['first','second'])
        self.assertIn('Fixed',[panel.type_combo.itemText(i) for i in range(panel.type_combo.count())])

    def test_variable_type_selector_includes_array_types(self):
        types=[self.page.variable_panel.type_combo.itemText(i) for i in range(self.page.variable_panel.type_combo.count())]
        self.assertIn('Arr[U8]',types)

    def test_variable_panel_and_declaration_node_offer_custom_struct_and_enum_types(self):
        definitions='type Point Struct {\n    x: Int,\n}\ntype Color Enum[Red, Green]\n'
        self.level.text_document('test.si').set_text(definitions+SOURCE);self.page.refresh_from_source()
        panel_types={self.page.variable_panel.type_combo.itemText(i) for i in range(self.page.variable_panel.type_combo.count())}
        self.assertTrue({'Point','Color'}<=panel_types)
        declaration=self.page.canvas.place_node('var',QPointF(300,600));self.app.processEvents()
        combo=self.page.canvas.node_items[declaration].inline_editors['type']
        inline_types={combo.itemText(i) for i in range(combo.count())}
        self.assertTrue({'Point','Color'}<=inline_types)

    def test_type_definition_nodes_refresh_variable_type_choices(self):
        self.page.canvas.place_node('struct_type',QPointF(200,500));self.page.canvas.place_node('enum_type',QPointF(500,500));self.app.processEvents()
        panel_types={self.page.variable_panel.type_combo.itemText(i) for i in range(self.page.variable_panel.type_combo.count())}
        self.assertTrue({'CustomStruct','CustomEnum'}<=panel_types)
        declaration=self.page.canvas.place_node('var',QPointF(300,650));self.app.processEvents()
        combo=self.page.canvas.node_items[declaration].inline_editors['type']
        inline_types={combo.itemText(i) for i in range(combo.count())}
        self.assertTrue({'CustomStruct','CustomEnum'}<=inline_types)

    def test_global_variable_declaration_has_no_execution_pins(self):
        global_declaration=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='global_var')
        local_declaration=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='var')
        global_ports=self.page.canvas.node_items[global_declaration.id].ports
        local_ports=self.page.canvas.node_items[local_declaration.id].ports
        self.assertNotIn(('exec','in','exec',0),global_ports)
        self.assertNotIn(('exec','out','next',0),global_ports)
        self.assertIn(('data','in','value',0),global_ports)
        self.assertIn(('exec','in','exec',0),local_ports)
        self.assertIn(('exec','out','next',0),local_ports)

    def test_create_local_variable_from_existing_function_selector(self):
        panel=self.page.variable_panel;panel.name_input.setText('created');panel.type_combo.setCurrentText('U8');panel.storage_combo.setCurrentText('var');panel.scope_combo.setCurrentText('local');panel.function_combo.setCurrentText('first')
        panel.create_button.click();self.app.processEvents()
        self.assertIn('var created = U8 0',self.page.logic.source_text)
        first=next(section for section in self.page.logic.graph.sections if section.function=='first')
        created=next(symbol for symbol in self.page.logic.graph.variables.values() if symbol.name=='created')
        self.assertEqual(created.owner_function_id,first.id)

    def test_text_constant_is_edited_without_quotes(self):
        string=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='string')
        item=self.page.canvas.node_items[string.id];editor=item.inline_editors['value'];self.assertIsInstance(editor,QLineEdit)
        editor.setText('say "hi"');editor.editingFinished.emit();self.app.processEvents()
        self.assertIn('"say \\"hi\\""',self.page.logic.source_text)
        updated=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='string')
        self.assertEqual(updated.fields['value'],'say "hi"')

    def test_number_constant_inline_editor_uses_value(self):
        number=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='number')
        item=self.page.canvas.node_items[number.id];editor=item.inline_editors['value'];self.assertIsInstance(editor,QLineEdit)
        self.assertEqual(editor.text(),'2');editor.setText('42');editor.editingFinished.emit();self.app.processEvents()
        self.assertIn('var global_count = U8 42',self.page.logic.source_text)

    def test_inline_text_editor_owns_backspace_without_moving_or_deleting_node(self):
        string=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='string')
        item=self.page.canvas.node_items[string.id];editor=item.inline_editors['value']
        editor.setText('hello');editor.setFocus();editor.end(False)
        position=item.pos()
        QTest.keyClick(editor,Qt.Key_Backspace);self.app.processEvents()
        self.assertEqual(editor.text(),'hell')
        self.assertIn(string.id,self.page.logic.graph.all_nodes())
        self.assertEqual(item.pos(),position)

    def test_local_variable_read_uses_variable_combo(self):
        read=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='local_var_read')
        combo=self.page.canvas.node_items[read.id].inline_editors['variable'];self.assertIsInstance(combo,QComboBox)
        self.assertTrue(any(combo.itemText(i).startswith('local_count') for i in range(combo.count())))

    def test_generic_variable_read_selector_only_lists_symbols_in_scope(self):
        from tclevel.logic_authoring import add_node
        first=next(section for section in self.page.logic.graph.sections if section.function=='first')
        second=next(section for section in self.page.logic.graph.sections if section.function=='second')
        created=[]
        self.page.canvas.edit('add read',lambda graph:created.append(add_node(graph,first.id,'identifier',0,800,attach=False)))
        node_id=created[0];combo=self.page.canvas.node_items[node_id].inline_editors['variable']
        self.assertIsInstance(combo,QComboBox)
        candidates=[combo.itemData(i) for i in range(1,combo.count())]
        symbols=[self.page.logic.graph.variables[value] for value in candidates]
        self.assertTrue(any(symbol.name=='global_count' for symbol in symbols))
        self.assertTrue(any(symbol.name=='local_count' and symbol.owner_function_id==first.id for symbol in symbols))
        self.assertFalse(any(symbol.owner_function_id==second.id for symbol in symbols))
        local=next(symbol for symbol in symbols if symbol.name=='local_count' and symbol.owner_function_id==first.id)
        combo.setCurrentIndex(combo.findData(local.id));combo.activated.emit(combo.currentIndex());self.app.processEvents()
        bound=self.page.logic.graph.all_nodes()[node_id]
        self.assertEqual(bound.kind,'local_var_read')
        self.assertEqual(bound.fields['variable_id'],local.id)

    def test_local_variable_selector_excludes_global_and_other_function_variables(self):
        read=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='local_var_read')
        combo=self.page.canvas.node_items[read.id].inline_editors['variable']
        labels=[combo.itemText(i) for i in range(combo.count())]
        self.assertTrue(any(label.startswith('local_count') for label in labels))
        self.assertFalse(any(label.startswith('global_count') for label in labels))
        self.assertEqual(sum(label.startswith('local_count') for label in labels),1)

    def test_global_variable_selector_excludes_local_variables(self):
        from tclevel.logic_authoring import add_node
        first=next(section for section in self.page.logic.graph.sections if section.function=='first')
        created=[]
        self.page.canvas.edit('add global read',lambda graph:created.append(add_node(graph,first.id,'global_var_read',0,500,attach=False)))
        read=self.page.logic.graph.all_nodes()[created[0]]
        self.assertEqual(read.kind,'global_var_read')
        combo=self.page.canvas.node_items[read.id].inline_editors['variable']
        labels=[combo.itemText(i) for i in range(combo.count())]
        self.assertTrue(any(label.startswith('global_count') for label in labels))
        self.assertFalse(any(label.startswith('local_count') for label in labels))

    def test_variable_declaration_inline_controls_change_name_and_type(self):
        declaration=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='var' and node.fields.get('name')=='local_count')
        item=self.page.canvas.node_items[declaration.id]
        item.inline_editors['name'].setText('renamed_count');item.inline_editors['name'].editingFinished.emit();self.app.processEvents()
        declaration=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='var' and node.fields.get('name')=='renamed_count')
        item=self.page.canvas.node_items[declaration.id];item.inline_editors['type'].setCurrentText('U32');item.inline_editors['type'].activated.emit(item.inline_editors['type'].currentIndex());self.app.processEvents()
        self.assertIn('var renamed_count = U32 3',self.page.logic.source_text)

    def test_inline_rename_does_not_destroy_its_editor_inside_editing_finished(self):
        import shiboken6
        declaration=next(node for node in self.page.logic.graph.all_nodes().values() if node.kind=='var' and node.fields.get('name')=='local_count')
        item=self.page.canvas.node_items[declaration.id];editor=item.inline_editors['name']
        editor.setText('deferred_rename');editor.editingFinished.emit()
        self.assertTrue(shiboken6.isValid(editor))
        self.assertIs(self.page.canvas.node_items[declaration.id],item)
        self.app.processEvents()
        self.assertFalse(shiboken6.isValid(editor))
        self.assertIn('var deferred_rename = U16 3',self.page.logic.source_text)

    def test_newly_created_variable_can_be_renamed_in_blueprint(self):
        panel=self.page.variable_panel
        panel.name_input.setText('created_for_rename');panel.type_combo.setCurrentText('U8');panel.storage_combo.setCurrentText('var');panel.scope_combo.setCurrentText('local');panel.function_combo.setCurrentText('first')
        panel.create_button.click();self.app.processEvents()
        symbol=next(value for value in self.page.logic.graph.variables.values() if value.name=='created_for_rename')
        editor=self.page.canvas.node_items[symbol.declaration_node_id].inline_editors['name']
        editor.setFocus();editor.selectAll();QTest.keyClicks(editor,'renamed_from_blueprint');QTest.keyClick(editor,Qt.Key_Return);self.app.processEvents()
        self.assertIn('var renamed_from_blueprint = U8 0',self.page.logic.source_text)
        self.assertTrue(any(value.name=='renamed_from_blueprint' for value in self.page.logic.graph.variables.values()))

    def test_variable_panel_renames_and_changes_type_through_selectors(self):
        panel=self.page.variable_panel
        first=next(section for section in self.page.logic.graph.sections if section.function=='first')
        symbol=next(value for value in self.page.logic.graph.variables.values() if value.name=='local_count' and value.owner_function_id==first.id)
        panel.select_variable(symbol.id);panel.name_input.setText('renamed_count');panel.type_combo.setCurrentText('U32');panel.apply_button.click();self.app.processEvents()
        self.assertIn('var renamed_count = U32 3',self.page.logic.source_text)

    def test_variable_panel_reports_referenced_delete_without_removing_symbol(self):
        panel=self.page.variable_panel
        first=next(section for section in self.page.logic.graph.sections if section.function=='first')
        symbol=next(value for value in self.page.logic.graph.variables.values() if value.name=='local_count' and value.owner_function_id==first.id)
        panel.select_variable(symbol.id);panel.delete_button.click();self.app.processEvents()
        self.assertIn('仍被引用',self.page.status.text());self.assertIn(symbol.id,self.page.logic.graph.variables)


if __name__=='__main__':
    unittest.main()
