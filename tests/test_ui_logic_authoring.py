import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest,tempfile
from pathlib import Path
from PySide6.QtCore import QPointF,Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tclevel.logic_authoring import library_templates
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.logic_page import LogicPage
SOURCE='def check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n'
class AuthoringUITests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();p=Project.create_blank(Path(self.tmp.name)/'p');p.write_file('main','test.si',SOURCE.encode());self.ws=Workspace(p);self.page=LogicPage();self.page.resize(1500,1000);self.page.load_document(self.ws.document('main'),self.ws);self.page.show();self.app.processEvents()
 def tearDown(self):self.page.close();self.tmp.cleanup()
 def attach_entry(self,node):
  from tclevel.logic_authoring import connect_exec
  section=self.page.logic.graph.section_for_node(node)
  self.page.canvas.edit('attach entry',lambda graph:connect_exec(graph,section.id,'next',node));self.app.processEvents()
 def test_library_places_statement_on_click_and_supports_delete(self):
  self.assertGreater(self.page.library.topLevelItemCount(),0)
  self.page.canvas.begin_place('var');QTest.mouseClick(self.page.canvas.viewport(),Qt.LeftButton,pos=self.page.canvas.viewport().rect().center());self.app.processEvents()
  self.assertNotIn('var value = 0',self.page.logic.source_text)
  node=next(n for n in self.page.logic.graph.all_nodes().values() if n.kind=='var');self.attach_entry(node.id)
  self.assertIn('var value = 0',self.page.logic.source_text);self.page.canvas.select_node(node.id)
  QTest.keyClick(self.page.canvas,Qt.Key_Delete);self.app.processEvents();self.assertNotIn('var value',self.page.logic.source_text)
 def test_placing_execution_node_leaves_it_unconnected(self):
  canvas=self.page.canvas;source=self.page.logic.source_text
  node=canvas.place_node('var',QPointF(300,300));self.app.processEvents()
  section=self.page.logic.graph.section_for_node(node)
  attached=[edge for edge in section.edges if edge.role=='statement' and edge.target==node and section.nodes[edge.source].kind=='block']
  wires=[item for item in canvas.edge_items if item.source.pin.kind=='exec' and item.target.pin.owner==node]
  self.assertFalse(attached)
  self.assertFalse(wires)
  self.assertIn(node,canvas.node_items)
  self.assertEqual(self.page.logic.source_text,source)
 def test_code_editor_is_editable_and_updates_nodes(self):
  self.assertFalse(self.page.code.isReadOnly());self.page.code.setPlainText(SOURCE.replace('return pass','var x = 2 + 3\nreturn pass'));QTest.qWait(250);self.app.processEvents()
  self.assertTrue({'var','binary'}<={n.kind for n in self.page.logic.graph.all_nodes().values()})
 def test_data_wire_and_exec_ports_are_real(self):
  canvas=self.page.canvas;var=canvas.place_node('var',QPointF(300,300));op=canvas.place_node('binary',QPointF(0,300))
  a=canvas.node_items[op].ports['data','out','value',0];b=canvas.node_items[var].ports['data','in','value',0]
  canvas.start_wire(a);canvas.finish_wire(b.scenePos());self.app.processEvents();self.attach_entry(var)
  self.assertIn('var value = 0 + 0',self.page.logic.source_text)
  self.assertIn(('exec','in','exec',0),canvas.node_items[var].ports)
 def test_concat_template_is_a_text_node_with_text_ports(self):
  canvas=self.page.canvas;node_id=canvas.place_node('concat',QPointF(300,300));self.app.processEvents()
  node=self.page.logic.graph.all_nodes()[node_id];item=canvas.node_items[node_id]
  self.assertEqual(node.kind,'concat')
  self.assertEqual(item.title,'拼接文本')
  self.assertEqual(item.ports['data','in','left',0].pin.label,'文本 A · Str')
  self.assertEqual(item.ports['data','in','right',1].pin.label,'文本 B · Str')
 def test_input_and_output_templates_are_dedicated_read_nodes(self):
  canvas=self.page.canvas;input_id=canvas.place_node('input',QPointF(100,300));output_id=canvas.place_node('output',QPointF(400,300));self.app.processEvents()
  nodes=self.page.logic.graph.all_nodes()
  self.assertEqual(nodes[input_id].kind,'input_read')
  self.assertEqual(nodes[output_id].kind,'output_read')
  self.assertEqual(canvas.node_items[input_id].title,'读取输入')
  self.assertEqual(canvas.node_items[output_id].title,'读取输出')
  self.assertNotIn(('data','in','target',0),canvas.node_items[input_id].ports)
  self.assertNotIn(('data','in','target',0),canvas.node_items[output_id].ports)
  self.assertEqual(canvas.node_items[input_id].inline_editors['name'].currentText(),'a')
  self.assertEqual(canvas.node_items[output_id].inline_editors['name'].currentText(),'result')
 def test_binary_operation_templates_are_consolidated(self):
  templates={template.key:template for template in library_templates()}
  self.assertEqual(templates['binary'].title,'运算')
  self.assertNotIn('compare',templates)
  self.assertNotIn('boolean',templates)
  self.assertNotIn('bitwise',templates)
  self.assertEqual(templates['struct_type'].title,'定义结构体')
  self.assertEqual(templates['enum_type'].title,'定义枚举')
 def test_conversion_cycle_and_high_z_templates_are_dedicated_nodes(self):
  canvas=self.page.canvas
  convert=canvas.place_node('to_text',QPointF(100,500));cycle=canvas.place_node('cycle',QPointF(400,500));high_z=canvas.place_node('output_is_z',QPointF(700,500));self.app.processEvents()
  nodes=self.page.logic.graph.all_nodes()
  self.assertEqual(nodes[convert].kind,'to_text');self.assertEqual(canvas.node_items[convert].title,'转换为文本')
  self.assertEqual(nodes[cycle].kind,'cycle');self.assertEqual(canvas.node_items[cycle].title,'获取当前测试周期')
  self.assertEqual(nodes[high_z].kind,'output_is_z');self.assertEqual(canvas.node_items[high_z].title,'读取输出高阻状态')
  self.assertNotIn(('data','in','target',0),canvas.node_items[high_z].ports)
 def test_generic_call_nodes_keep_their_original_titles(self):
  canvas=self.page.canvas;value_call=canvas.place_node('call',QPointF(100,500));statement_call=canvas.place_node('call_statement',QPointF(400,500));self.app.processEvents()
  self.assertEqual(canvas.node_items[value_call].title,'函数调用')
  self.assertEqual(canvas.node_items[statement_call].title,'调用函数')
 def test_switch_hides_case_nodes_and_exposes_case_table(self):
  from tclevel.logic_authoring import children
  from PySide6.QtWidgets import QTableWidget
  canvas=self.page.canvas;switch=canvas.place_node('switch',QPointF(300,300));self.app.processEvents()
  self.assertFalse(any(item.node.kind=='case' for item in canvas.node_items.values()))
  self.page.select_node(switch);self.app.processEvents()
  table=self.page.switch_case_table
  self.assertIsInstance(table,QTableWidget)
  section=self.page.logic.graph.section_for_node(switch)
  cases=[section.nodes[edge.target] for edge in children(section,switch) if section.nodes[edge.target].kind=='case']
  self.assertEqual(table.rowCount(),len(cases))
  value_rows=[row for row in range(table.rowCount()) if table.item(row,0).data(Qt.UserRole)]
  self.assertTrue(value_rows)
  self.assertEqual(table.item(value_rows[0],1).text(),'0')
 def test_switch_case_table_edits_case_value(self):
  from tclevel.logic_authoring import child
  canvas=self.page.canvas;switch=canvas.place_node('switch',QPointF(300,300));self.page.select_node(switch);self.app.processEvents()
  table=self.page.switch_case_table;row=next(row for row in range(table.rowCount()) if table.item(row,0).data(Qt.UserRole));case_id=table.item(row,0).data(Qt.UserRole)
  table.item(row,1).setText('7');self.app.processEvents()
  section=self.page.logic.graph.section_for_node(switch);value=child(section,case_id,'value')
  self.assertEqual(value.fields.get('value'),'7')
 def test_switch_case_table_adds_and_removes_named_cases(self):
  canvas=self.page.canvas;switch=canvas.place_node('switch',QPointF(300,300));self.page.select_node(switch);self.app.processEvents()
  table=self.page.switch_case_table;initial=table.rowCount()
  self.page.switch_add_button.click();self.app.processEvents()
  table=self.page.switch_case_table;self.assertEqual(table.rowCount(),initial+1)
  row=next(row for row in range(table.rowCount()) if table.item(row,0).data(Qt.UserRole));table.selectRow(row)
  self.page.switch_remove_button.click();self.app.processEvents()
  self.assertEqual(self.page.switch_case_table.rowCount(),initial)
 def test_struct_and_enum_definition_templates_enter_global_source(self):
  canvas=self.page.canvas;struct=canvas.place_node('struct_type',QPointF(100,500));enum=canvas.place_node('enum_type',QPointF(400,500));self.app.processEvents()
  self.assertIn('type CustomStruct Struct {',self.page.logic.source_text)
  self.assertIn('type CustomEnum Enum[first, second]',self.page.logic.source_text)
  self.assertEqual(self.page.logic.graph.all_nodes()[struct].kind,'type_decl')
  self.assertEqual(self.page.logic.graph.all_nodes()[enum].kind,'type_decl')
 def test_escape_cancels_placement(self):
  self.page.canvas.begin_place('var');QTest.keyClick(self.page.canvas,Qt.Key_Escape);self.assertIsNone(self.page.canvas.pending_template)
 def test_actual_mouse_drag_connects_value_pin(self):
  canvas=self.page.canvas;var=canvas.place_node('var',QPointF(350,250));op=canvas.place_node('binary',QPointF(0,250));canvas.fit_all();self.app.processEvents()
  a=canvas.mapFromScene(canvas.node_items[op].ports['data','out','value',0].scenePos());b=canvas.mapFromScene(canvas.node_items[var].ports['data','in','value',0].scenePos())
  QTest.mousePress(canvas.viewport(),Qt.LeftButton,pos=a);QTest.mouseMove(canvas.viewport(),b,50);QTest.mouseRelease(canvas.viewport(),Qt.LeftButton,pos=b);self.app.processEvents();self.attach_entry(var);self.assertIn('var value = 0 + 0',self.page.logic.source_text)
 def test_clicking_wire_selects_it_and_changes_it_to_amber(self):
  from tclevel.logic_authoring import connect_data
  canvas=self.page.canvas;var=canvas.place_node('var',QPointF(350,250));op=canvas.place_node('binary',QPointF(0,250))
  canvas.edit('connect',lambda g:connect_data(g,op,var,'value',0));canvas.fit_all();self.app.processEvents()
  wire=next(item for item in canvas.edge_items if item.source.pin.owner==op and item.target.pin.owner==var)
  QTest.mouseClick(canvas.viewport(),Qt.LeftButton,pos=canvas.mapFromScene(wire.path().pointAtPercent(.5)));self.app.processEvents()
  self.assertTrue(wire.isSelected());self.assertEqual(wire.pen().color().name(),'#f0b84c');self.assertEqual(wire.pen().widthF(),2)
 def test_wire_selection_does_not_extend_far_beside_the_visible_line(self):
  from tclevel.logic_authoring import connect_data
  from PySide6.QtCore import QPoint
  canvas=self.page.canvas;var=canvas.place_node('var',QPointF(350,250));op=canvas.place_node('binary',QPointF(0,250))
  canvas.edit('connect',lambda g:connect_data(g,op,var,'value',0));canvas.fit_all();self.app.processEvents();wire=next(item for item in canvas.edge_items if item.source.pin.owner==op and item.target.pin.owner==var)
  point=canvas.mapFromScene(wire.path().pointAtPercent(.5))+QPoint(0,6);QTest.mouseClick(canvas.viewport(),Qt.LeftButton,pos=point);self.app.processEvents()
  self.assertFalse(wire.isSelected())
 def test_delete_selected_data_wire_uses_default_and_undo_restores_it(self):
  from tclevel.logic_authoring import connect_data
  canvas=self.page.canvas;var=canvas.place_node('var',QPointF(350,250));op=canvas.place_node('binary',QPointF(0,250))
  canvas.edit('connect',lambda g:connect_data(g,op,var,'value',0));self.attach_entry(var);canvas.fit_all();self.app.processEvents();self.assertIn('var value = 0 + 0',self.page.logic.source_text)
  wire=next(item for item in canvas.edge_items if item.source.pin.owner==op and item.target.pin.owner==var)
  QTest.mouseClick(canvas.viewport(),Qt.LeftButton,pos=canvas.mapFromScene(wire.path().pointAtPercent(.5)));QTest.keyClick(canvas,Qt.Key_Delete);self.app.processEvents()
  self.assertIn('var value = 0',self.page.logic.source_text);self.assertFalse(any(i.source.pin.owner==op and i.target.pin.owner==var for i in canvas.edge_items))
  self.assertTrue(self.page.logic.undo());self.assertIn('var value = 0 + 0',self.page.logic.source_text)
 def test_delete_selected_execution_wire_detaches_statement_as_draft(self):
  from tclevel.logic_authoring import connect_exec
  canvas=self.page.canvas;first=canvas.place_node('var',QPointF(100,200));second=canvas.place_node('var',QPointF(100,360));self.attach_entry(first);self.attach_entry(second);canvas.edit('sequence',lambda g:connect_exec(g,first,'next',second));canvas.fit_all();self.app.processEvents()
  self.assertIn('var value2 = 0',self.page.logic.source_text)
  wire=next(item for item in canvas.edge_items if item.source.pin.owner==first and item.target.pin.owner==second)
  QTest.mouseClick(canvas.viewport(),Qt.LeftButton,pos=canvas.mapFromScene(wire.path().pointAtPercent(.5)));QTest.keyClick(canvas,Qt.Key_Delete);self.app.processEvents()
  self.assertNotIn('var value2 = 0',self.page.logic.source_text);self.assertIn(second,self.page.logic.graph.all_nodes())
  self.assertTrue(self.page.logic.undo());self.assertIn('var value2 = 0',self.page.logic.source_text)
 def test_delete_selected_switch_case_wire_removes_that_branch(self):
  from tclevel.logic_authoring import children,connect_exec
  canvas=self.page.canvas;switch=canvas.place_node('switch',QPointF(200,220));statement=canvas.place_node('var',QPointF(500,400));section=self.page.logic.graph.section_for_node(switch)
  case_id=next(edge.target for edge in children(section,switch) if section.nodes[edge.target].kind=='case' and not section.nodes[edge.target].fields.get('default'))
  self.attach_entry(switch);canvas.edit('case body',lambda g:connect_exec(g,switch,'case:'+case_id,statement));canvas.fit_all();self.app.processEvents()
  self.assertIn('case 0 {',self.page.logic.source_text);self.assertFalse(any(item.node.kind=='case' for item in canvas.node_items.values()))
  wire=next(item for item in canvas.edge_items if item.source.pin.owner==switch and item.target.pin.owner==statement)
  QTest.mouseClick(canvas.viewport(),Qt.LeftButton,pos=canvas.mapFromScene(wire.path().pointAtPercent(.5)));QTest.keyClick(canvas,Qt.Key_Delete);self.app.processEvents()
  self.assertIn(statement,self.page.logic.graph.all_nodes());self.assertNotIn('var value = 0',self.page.logic.source_text);self.assertIn('case 0 {',self.page.logic.source_text)
 def test_escape_is_not_stolen_by_a_parent_window_shortcut(self):
  from PySide6.QtGui import QShortcut,QKeySequence
  shortcut=QShortcut(QKeySequence('Esc'),self.page);fired=[];shortcut.activated.connect(lambda:fired.append(True))
  self.page.canvas.begin_place('var');QTest.keyClick(self.page.canvas,Qt.Key_Escape);self.assertIsNone(self.page.canvas.pending_template);self.assertFalse(fired)

 def wheel(self,delta,pos=None):
  from PySide6.QtCore import QPoint
  from PySide6.QtGui import QWheelEvent
  canvas=self.page.canvas;pos=pos or QPointF(canvas.viewport().rect().center())
  event=QWheelEvent(pos,QPointF(canvas.viewport().mapToGlobal(pos.toPoint())),QPoint(),QPoint(0,delta),Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False)
  self.app.sendEvent(canvas.viewport(),event);self.app.processEvents()
 def test_arrange_large_blueprint_keeps_readable_zoom_and_can_zoom_back_in(self):
  from PySide6.QtWidgets import QPushButton
  source=SOURCE.replace('return pass','\n'.join('var item_'+str(i)+' = '+str(i) for i in range(200))+'\nreturn pass')
  self.page.logic.source_document.set_text(source);self.page.refresh_from_source()
  button=next(b for b in self.page.findChildren(QPushButton) if b.text()=='整理节点');button.click();self.app.processEvents()
  canvas=self.page.canvas;before=canvas.transform().m11();self.assertGreaterEqual(before,.55,'Large graphs must keep the readable overview floor')
  for _ in range(3):
   previous=canvas.transform().m11();self.wheel(120);self.assertGreater(canvas.transform().m11(),previous)
  self.assertEqual(self.page.logic.source_text,source)
 def test_zoom_can_recover_above_maximum_and_saturates_at_limits(self):
  from PySide6.QtGui import QTransform
  canvas=self.page.canvas;canvas.setTransform(QTransform.fromScale(4,4));self.wheel(-120);self.assertLess(canvas.transform().m11(),4)
  canvas.setTransform(QTransform.fromScale(2.59,2.59));self.wheel(120);self.assertAlmostEqual(canvas.transform().m11(),2.6);self.wheel(120);self.assertAlmostEqual(canvas.transform().m11(),2.6)
  canvas.setTransform(QTransform.fromScale(.081,.081));self.wheel(-120);self.assertAlmostEqual(canvas.transform().m11(),.08)
 def test_zoom_after_tiny_fit_keeps_cursor_point_and_ignores_zero_delta(self):
  from PySide6.QtGui import QTransform
  canvas=self.page.canvas;canvas.setTransform(QTransform.fromScale(.02,.02));pos=QPointF(310,210);before=canvas.mapToScene(pos.toPoint())
  self.wheel(120,pos);self.assertGreater(canvas.transform().m11(),.02);after=canvas.mapToScene(pos.toPoint());error=canvas.transform().m11()*(after-before).manhattanLength();self.assertLess(error,3)
  previous=canvas.transform();self.wheel(0,pos);self.assertEqual(canvas.transform(),previous)

if __name__=='__main__':unittest.main()
