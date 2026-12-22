import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile,unittest
from pathlib import Path
from PySide6.QtWidgets import QApplication,QComboBox,QFormLayout,QLineEdit
from PySide6.QtCore import QPointF,Qt
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.codec import CircuitData,Component,encode_circuit
from tclevel.ui.logic_page import LogicPage
from tclevel.logic_authoring import child,children
from test_node_semantics_fixes import SOURCE


class NodeInterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.project=Project.create_blank(Path(self.tmp.name)/'p')
        self.project.write_file('main','test.si',SOURCE.encode())
        self.project.write_file('main','ui.txt',b'[text id="status" x=0 y=0]\nready\n')
        self.project.write_file('main','circuit.data',encode_circuit(CircuitData(components=[Component(61,user_label='A',word_size=8,permanent_id=1),Component(69,user_label='Result',word_size=8,permanent_id=2)])))
        self.workspace=Workspace(self.project);self.level=self.workspace.document('main');self.page=LogicPage();self.page.resize(1280,850);self.page.load_document(self.level,self.workspace)
        self.section=next(s for s in self.page.logic.graph.sections if s.function=='check_output')
    def tearDown(self):self.page.close();self.tmp.cleanup()
    def place(self,key):return self.page.canvas.place_node(key,self.page.canvas._section_rects[self.section.id].center())
    def field(self,label):
        for row in range(self.page.form.rowCount()):
            item=self.page.form.itemAt(row,QFormLayout.LabelRole)
            if item and item.widget().text()==label:return self.page.form.itemAt(row,QFormLayout.FieldRole).widget()
        self.fail('Missing property: '+label)
    def test_result_choice_and_type_are_dedicated(self):
        identity=self.place('result');item=self.page.canvas.node_items[identity]
        self.assertEqual(item.title,'测试结果');self.assertEqual(item.ports['data','out','value',0].pin.type_name,'TestResult')
        combo=item.inline_editors['value'];self.assertEqual([combo.itemText(i) for i in range(combo.count())],['pass','win','fail'])
        combo.setCurrentText('fail');combo.activated.emit(2);self.app.processEvents()
        self.assertEqual(self.page.logic.graph.all_nodes()[identity].fields['value'],'fail')
    def test_ui_argument_names_and_types_match_signature(self):
        identity=self.place('ui_color');item=self.page.canvas.node_items[identity]
        args=[port.pin for port in item.ports.values() if port.pin.kind=='data' and port.pin.direction=='in']
        self.assertEqual([p.type_name for p in args],['Str','Int']);self.assertIn('目标',args[0].label);self.assertIn('颜色',args[1].label)
        identity=self.place('ui_hidden');args=[p.pin for p in self.page.canvas.node_items[identity].ports.values() if p.pin.kind=='data']
        self.assertEqual([p.type_name for p in args],['Str','Bool'])
    def test_ui_target_picker_reads_existing_normalized_string(self):
        self.level.text_document('test.si').set_text(SOURCE.replace(' var other = 0',' ui_set_text("status", "ready")\n var other = 0'))
        self.page.refresh_from_source();node=next(n for n in self.page.logic.graph.all_nodes().values() if n.kind=='expression_statement')
        self.page.select_node(node.id);self.assertEqual(self.field('UI 目标').currentText(),'status')
        labels=[self.page.form.itemAt(r,QFormLayout.LabelRole).widget().text() for r in range(self.page.form.rowCount()) if self.page.form.itemAt(r,QFormLayout.LabelRole)]
        self.assertNotIn('参数 1',labels);self.assertIn('文本',labels)
    def test_struct_field_wire_is_visible_and_does_not_hide_external_producer(self):
        identity=self.place('struct');self.page.apply_struct_values(identity,'Packet',[('Int','count','0'),('Bool','flag','false')]);number=self.place('number')
        item=self.page.canvas.node_items[identity];target=next(p.pin for p in item.ports.values() if p.pin.role=='field')
        source=self.page.canvas.node_items[number].ports['data','out','value',0].pin
        self.assertTrue(self.page.canvas.connect_ports(source,target))
        self.assertIn(number,self.page.canvas.node_items)
        self.assertTrue(any(w.source.pin.owner==number and w.target.pin.owner==identity for w in self.page.canvas.edge_items))
    def test_global_declarations_have_no_runtime_execution_ports(self):
        for key in ['type','struct_type','enum_type','extern','call_conv']:
            identity=self.place(key);self.assertIsNotNone(identity)
            self.assertFalse(any(p.pin.kind=='exec' for p in self.page.canvas.node_items[identity].ports.values()),key)
        identity=self.place('const');self.assertEqual(self.page.canvas.node_items[identity].title,'编译期常量')
    def test_function_rename_updates_call_and_parameter_rename_updates_reads(self):
        source=SOURCE.replace(' var value = 0',' var value = helper("hello", true)')
        self.level.text_document('test.si').set_text(source);self.page.refresh_from_source();function=next(s for s in self.page.logic.graph.sections if s.function=='helper')
        self.page.select_node(function.id);field=self.field('函数名称');field.setText('renamed_helper');field.editingFinished.emit()
        self.assertIn('renamed_helper("hello", true)',self.page.logic.source_text)
        self.page.select_node(function.id);field=self.field('参数');field.setText('message: Str');field.editingFinished.emit()
        self.assertIn('return message',self.page.logic.source_text)
    def test_parameter_entry_outputs_can_be_connected_without_text_input(self):
        item=self.page.canvas.node_items[self.section.id];outputs=[p.pin for p in item.ports.values() if p.pin.kind=='data']
        self.assertEqual([p.type_name for p in outputs],['Int','Input','Output'])
        target=next(n for n in self.section.nodes.values() if n.kind=='var' and n.fields['name']=='value');edge=next(e for e in children(self.section,target.id) if e.role=='value')
        pin=next(p for p in self.page.canvas.node_items[target.id].ports.values() if p.pin.kind=='data' and p.pin.direction=='in')
        self.assertTrue(self.page.canvas.connect_ports(outputs[0],pin.pin));self.assertIn('var value = cycle',self.page.logic.source_text)
    def test_variable_storage_and_scope_controls_do_not_promise_unsupported_migration(self):
        panel=self.page.variable_panel;symbol=next(v for v in self.page.logic.graph.variables.values() if v.name=='counter');panel.select_variable(symbol.id)
        self.assertFalse(panel.storage_combo.isEnabled());self.assertFalse(panel.scope_combo.isEnabled());self.assertFalse(panel.function_combo.isEnabled())
    def test_keyboard_copy_paste_uses_independent_variable_symbols(self):
        from PySide6.QtTest import QTest
        node=next(n for n in self.section.nodes.values() if n.kind=='var' and n.fields['name']=='value')
        self.page.canvas.select_node(node.id);QTest.keyClick(self.page.canvas,Qt.Key_C,Qt.ControlModifier);QTest.keyClick(self.page.canvas,Qt.Key_V,Qt.ControlModifier)
        symbols=[s for s in self.page.logic.graph.variables.values() if s.owner_function_id==self.section.id]
        self.assertEqual(len(symbols),3);self.assertEqual(len({s.name for s in symbols}),3)
    def test_saved_call_exposes_one_reusable_result_after_execution_connection(self):
        identity=self.place('call_result');self.page.choose_call_function(identity,'next_value')
        from tclevel.logic_authoring import connect_exec
        self.assertTrue(self.page.canvas.edit('execute saved call',lambda g:connect_exec(g,self.section.id,'next',identity)))
        for name in ['value','other']:
            target=next(n for n in self.section.nodes.values() if n.kind=='var' and n.fields.get('name')==name)
            output=self.page.canvas.node_items[identity].ports['data','out','value',0].pin;port=next(p.pin for p in self.page.canvas.node_items[target.id].ports.values() if p.pin.kind=='data' and p.pin.direction=='in')
            self.assertTrue(self.page.canvas.connect_ports(output,port))
        self.assertEqual(self.page.logic.source_text.split('def check_output')[1].count('next_value()'),1)
    def test_count_loop_has_properties_and_hides_generated_steps(self):
        identity=self.place('count_loop');self.assertIsNotNone(identity);self.page.select_node(identity)
        self.assertEqual(self.page.canvas.node_items[identity].title,'计数循环')
        metadata=self.page.logic.graph.all_nodes()[identity].fields['count_loop']
        self.assertNotIn(metadata['initializer_id'],self.page.canvas.node_items);self.assertNotIn(metadata['increment_id'],self.page.canvas.node_items)
        pending=[child(self.section,identity,'condition').id]
        while pending:
            nid=pending.pop();self.assertNotIn(nid,self.page.canvas.node_items);pending.extend(e.target for e in children(self.section,nid))
        condition=child(self.section,identity,'condition');before=self.page.logic.source_text
        self.page.set_node_result_type(condition.id,'Bool');self.assertNotIn('type',condition.fields)
        self.assertEqual(self.page.logic.source_text,before)
        self.assertEqual(self.field('起点（含）').text(),'0');self.assertEqual(self.field('终点（不含）').text(),'4')
    def test_assert_input_preserves_negation_and_failure_message(self):
        identity=self.place('assert');value=self.place('bool');item=self.page.canvas.node_items[identity]
        source=self.page.canvas.node_items[value].ports['data','out','value',0].pin;target=next(p.pin for p in item.ports.values() if p.pin.role=='condition')
        self.assertTrue(self.page.canvas.connect_ports(source,target))
        condition=child(self.section,identity,'condition');self.assertEqual(condition.kind,'unary');self.assertEqual(condition.fields['op'],'!')
    def test_ui_color_palette_writes_rgba_and_hidden_uses_boolean_choice(self):
        from unittest.mock import patch
        from PySide6.QtGui import QColor
        identity=self.place('ui_color');self.page.select_node(identity)
        from PySide6.QtWidgets import QPushButton
        button=next(w for w in self.page.findChildren(QPushButton) if w.text()=='选择 RGBA 颜色')
        with patch('tclevel.ui.logic_page.QColorDialog.getColor',return_value=QColor(10,20,30,40)):
            button.click()
        call=child(self.section,identity,'expression');args=[e for e in children(self.section,call.id) if e.role=='argument']
        self.assertEqual(int(self.section.nodes[args[1].target].fields['value'],0),0x0A141E28)
        identity=self.place('ui_hidden');self.page.select_node(identity);self.assertIsInstance(self.field('隐藏'),QComboBox)
    def test_enum_value_has_dedicated_choices_and_typed_output(self):
        self.place('enum_type');identity=self.place('enum_value');self.page.select_node(identity)
        combo=self.field('枚举值');self.assertEqual([combo.itemText(i) for i in range(combo.count())],['first','second'])
        combo.setCurrentText('second');combo.activated.emit(1)
        self.assertEqual(child(self.section,identity,'value').fields['name'],'second')
        item=self.page.canvas.node_items[identity];self.assertEqual(item.ports['data','out','value',0].pin.type_name,'CustomEnum')
        self.assertFalse(any(p.pin.direction=='in' and p.pin.kind=='data' for p in item.ports.values()))
