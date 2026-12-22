import os,tempfile,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from PySide6.QtCore import QPointF,Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.logic_page import LogicPage
from tclevel.logic_layout import resolve_layouts,DEFAULT_WIDTH,DEFAULT_HEIGHT,has_gap
SOURCE='def get_input(cycle: Int) Input { return Input {} }\ndef check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n'
class SectionLayoutUITests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();p=Project.create_blank(Path(self.tmp.name)/'p');p.write_file('main','test.si',SOURCE.encode());self.ws=Workspace(p);self.level=self.ws.document('main');self.page=LogicPage();self.page.resize(1500,1000);self.page.load_document(self.level,self.ws);self.page.show();self.app.processEvents();self.canvas=self.page.canvas
 def tearDown(self):self.page.close();self.tmp.cleanup()
 def drag(self,start,end):
  a=self.canvas.mapFromScene(start);b=self.canvas.mapFromScene(end);QTest.mousePress(self.canvas.viewport(),Qt.LeftButton,pos=a);QTest.mouseMove(self.canvas.viewport(),b,30);QTest.mouseRelease(self.canvas.viewport(),Qt.LeftButton,pos=b);self.app.processEvents()
 def test_layout_mode_moves_frame_with_nodes_and_one_undo(self):
  self.page.layout_button.click();self.assertTrue(self.canvas.layout_mode);sid=self.page.logic.graph.sections[0].id;self.canvas.focus_section(sid);self.app.processEvents();frame=self.canvas.frame_items[sid];before=resolve_layouts(self.page.logic.graph);old=QPointF(self.canvas.node_items[sid].scenePos());history=len(self.page.logic.past)
  start=frame.scenePos()+QPointF(160,24);self.drag(start,start+QPointF(-120,0));after=resolve_layouts(self.page.logic.graph)
  self.assertLess(after[sid].x,before[sid].x-100);delta=self.canvas.node_items[sid].scenePos()-old;self.assertAlmostEqual(delta.x(),after[sid].x-before[sid].x,delta=2);self.assertEqual(self.page.logic.source_text,SOURCE);self.assertEqual(len(self.page.logic.past),history+1)
  self.page.undo();self.assertEqual(resolve_layouts(self.page.logic.graph),before)
 def test_resize_handle_changes_frame_and_leaves_nodes_in_place(self):
  self.page.layout_button.click();sid=self.page.logic.graph.sections[-1].id;frame=self.canvas.frame_items[sid];self.canvas.fitInView(frame.sceneBoundingRect().adjusted(-300,-300,300,300),Qt.KeepAspectRatio);self.app.processEvents();before=resolve_layouts(self.page.logic.graph);node_pos=QPointF(self.canvas.node_items[sid].scenePos());handle=frame.handles['e'];start=handle.scenePos();self.drag(start,start+QPointF(180,0));after=resolve_layouts(self.page.logic.graph)
  self.assertGreater(after[sid].width,before[sid].width+150);self.assertEqual(self.canvas.node_items[sid].scenePos(),node_pos);self.assertTrue(all(has_gap(after[sid],r) for other,r in after.items() if other!=sid));self.assertEqual(self.page.logic.source_text,SOURCE)
 def test_new_function_drop_is_persisted_near_click_and_uses_default_size(self):
  before=resolve_layouts(self.page.logic.graph);pos=QPointF(4000,-2000);nid=self.canvas.place_node('function',pos);geometry=resolve_layouts(self.page.logic.graph)[nid]
  self.assertEqual((geometry.x,geometry.y),(pos.x(),pos.y()));self.assertEqual((geometry.width,geometry.height),(DEFAULT_WIDTH,DEFAULT_HEIGHT));self.assertTrue(all(has_gap(geometry,r) for r in before.values()));self.level.save();other=Workspace(self.level.project).document('main').unified_logic;self.assertEqual(resolve_layouts(other.graph)[nid],geometry)
 def test_layout_mode_disables_node_editing_and_escape_exits(self):
  self.page.layout_button.click();self.assertTrue(self.page.code.isReadOnly());self.assertTrue(all(not item.isEnabled() for item in self.canvas.node_items.values()));QTest.keyClick(self.canvas,Qt.Key_Escape);self.assertFalse(self.page.layout_button.isChecked());self.assertFalse(self.canvas.layout_mode);self.assertFalse(self.page.code.isReadOnly());self.assertTrue(all(item.isEnabled() for item in self.canvas.node_items.values()))
 def test_escape_cancels_a_drag_without_creating_undo(self):
  self.page.layout_button.click();sid=self.page.logic.graph.sections[0].id;self.canvas.focus_section(sid);self.app.processEvents();before=resolve_layouts(self.page.logic.graph);history=len(self.page.logic.past);frame=self.canvas.frame_items[sid];start=frame.scenePos()+QPointF(140,24);end=start-QPointF(100,0)
  QTest.mousePress(self.canvas.viewport(),Qt.LeftButton,pos=self.canvas.mapFromScene(start));QTest.mouseMove(self.canvas.viewport(),self.canvas.mapFromScene(end),30);QTest.keyClick(self.canvas,Qt.Key_Escape);QTest.mouseRelease(self.canvas.viewport(),Qt.LeftButton,pos=self.canvas.mapFromScene(end));self.app.processEvents()
  self.assertFalse(self.canvas.layout_mode);self.assertEqual(resolve_layouts(self.page.logic.graph),before);self.assertEqual(len(self.page.logic.past),history)
 def test_layout_mode_cannot_paste_logic_nodes(self):
  node=self.canvas.place_node('var',QPointF(500,300));self.canvas.select_node(node);QTest.keyClick(self.canvas,Qt.Key_C,Qt.ControlModifier);before=self.page.logic.source_text;self.page.layout_button.click();QTest.keyClick(self.canvas,Qt.Key_V,Qt.ControlModifier);self.assertEqual(self.page.logic.source_text,before)
 def test_new_function_inside_existing_frame_is_adjusted_to_leave_gap(self):
  previous=resolve_layouts(self.page.logic.graph);g=next(iter(previous.values()));nid=self.canvas.place_node('function',QPointF(g.x+100,g.y+100));created=resolve_layouts(self.page.logic.graph)[nid]
  self.assertTrue(all(has_gap(created,other) for other in previous.values()));self.assertEqual((created.width,created.height),(DEFAULT_WIDTH,DEFAULT_HEIGHT))

if __name__=='__main__':unittest.main()
