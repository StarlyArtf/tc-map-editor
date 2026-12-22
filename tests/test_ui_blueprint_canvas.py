import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from PySide6.QtWidgets import QApplication,QLineEdit,QWidget,QVBoxLayout
from PySide6.QtCore import Qt,QPoint,QPointF
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.blueprint.templates import make_empty_blueprint
from tclevel.ui.blueprint_canvas import BlueprintCanvas

class BlueprintCanvasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.project=Project.create_blank(Path(self.tmp.name)/'p');self.ws=Workspace(self.project)
        self.level=self.ws.document('main');self.logic=self.level.logic;self.logic.enable_blueprint(make_empty_blueprint(self.logic.context()),confirmed=True)
        self.canvas=BlueprintCanvas();self.canvas.resize(900,650);self.canvas.load_document(self.logic,self.logic.context());self.canvas.show();self.app.processEvents();self.canvas.fit_all()
    def tearDown(self):self.canvas.close();self.tmp.cleanup()
    def test_default_document_view_shows_both_function_sections(self):
        kinds={item.kind for item in self.canvas.node_items.values()}
        self.assertIn('entry_input',kinds)
        self.assertIn('entry_check',kinds)
    def test_function_sections_are_separate_and_clickable(self):
        rects=self.canvas.section_rects();self.assertEqual(len(rects),2);left,right=rects.values()
        self.assertFalse(left.intersects(right))
        check_id=next(g.id for g in self.logic.blueprint.graphs.values() if g.function=='check_output')
        point=self.canvas.mapFromScene(rects[check_id].center())
        QTest.mouseClick(self.canvas.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        self.assertEqual(self.canvas.graph.function,'check_output')
    def test_place_ghost_and_escape(self):
        before=len(self.canvas.graph.nodes);self.canvas.begin_placement('const');QTest.mouseMove(self.canvas.viewport(),QPoint(400,280))
        self.assertIsNotNone(self.canvas.ghost);self.assertEqual(len(self.canvas.graph.nodes),before)
        QTest.keyClick(self.canvas,Qt.Key_Escape);self.assertIsNone(self.canvas.ghost)
        self.canvas.begin_placement('const');QTest.mouseClick(self.canvas.viewport(),Qt.LeftButton,Qt.NoModifier,QPoint(420,300))
        self.assertEqual(len(self.canvas.graph.nodes),before+1);self.logic.history.undo();self.assertEqual(len(self.canvas.graph.nodes),before)
    def test_port_drag_and_invalid_type(self):
        a=self.canvas.add_node('const',(-250,100));b=self.canvas.add_node('arithmetic',(100,100));self.canvas.fit_all();self.app.processEvents()
        source=self.canvas.node_items[a].ports['out','value'];target=self.canvas.node_items[b].ports['in','a']
        start=self.canvas.mapFromScene(source.scenePos());end=self.canvas.mapFromScene(target.scenePos())
        QTest.mousePress(self.canvas.viewport(),Qt.LeftButton,Qt.NoModifier,start);QTest.mouseMove(self.canvas.viewport(),end,20);QTest.mouseRelease(self.canvas.viewport(),Qt.LeftButton,Qt.NoModifier,end)
        self.assertTrue(any(e.source==(a,'value') and e.target==(b,'a') for e in self.canvas.graph.edges))
        c=self.canvas.add_node('const',(300,300),{'type':'Bool','value':True})
        self.assertFalse(self.canvas.connect_ports((c,'value'),(b,'b')))
    def test_drag_and_delete_are_single_undo(self):
        a=self.canvas.add_node('const',(0,0));self.canvas.fit_all();self.app.processEvents();item=self.canvas.node_items[a];before=len(self.logic.history.past)
        start=self.canvas.mapFromScene(item.scenePos())+QPoint(50,12)
        QTest.mousePress(self.canvas.viewport(),Qt.LeftButton,Qt.NoModifier,start);QTest.mouseMove(self.canvas.viewport(),start+QPoint(90,50),20);QTest.mouseRelease(self.canvas.viewport(),Qt.LeftButton,Qt.NoModifier,start+QPoint(90,50))
        self.assertEqual(len(self.logic.history.past),before+1);self.assertNotEqual(self.canvas.graph.nodes[a].x,0)
        QTest.keyClick(self.canvas,Qt.Key_Delete);self.assertNotIn(a,self.canvas.graph.nodes)
        self.canvas.undo();self.assertIn(a,self.canvas.graph.nodes)
    def test_drag_in_check_output_saves_section_local_coordinates(self):
        check_id=next(g.id for g in self.logic.blueprint.graphs.values() if g.function=='check_output')
        self.canvas.set_active_graph(check_id);a=self.canvas.add_node('const',(0,0));self.canvas.fit_all();self.app.processEvents();item=self.canvas.node_items[a]
        start=self.canvas.mapFromScene(item.scenePos())+QPoint(50,12)
        QTest.mousePress(self.canvas.viewport(),Qt.LeftButton,Qt.NoModifier,start);QTest.mouseMove(self.canvas.viewport(),start+QPoint(40,0),20);QTest.mouseRelease(self.canvas.viewport(),Qt.LeftButton,Qt.NoModifier,start+QPoint(40,0))
        self.assertLess(abs(self.canvas.graph.nodes[a].x),500)
    def test_connection_between_function_sections_is_rejected(self):
        get_id=next(g.id for g in self.logic.blueprint.graphs.values() if g.function=='get_input')
        check_id=next(g.id for g in self.logic.blueprint.graphs.values() if g.function=='check_output')
        self.canvas.set_active_graph(get_id);target=self.canvas.add_node('arithmetic',(0,0))
        self.canvas.set_active_graph(check_id);source=self.canvas.add_node('const',(0,0))
        messages=[];self.canvas.diagnostic.connect(messages.append);before=sum(len(g.edges) for g in self.logic.blueprint.graphs.values())
        self.assertFalse(self.canvas.connect_ports((source,'value'),(target,'a')))
        self.assertEqual(sum(len(g.edges) for g in self.logic.blueprint.graphs.values()),before)
        self.assertEqual(messages,['不能连接不同函数分区的节点。'])
    def test_ghost_click_in_check_output_uses_section_coordinates(self):
        check_id=next(g.id for g in self.logic.blueprint.graphs.values() if g.function=='check_output')
        self.canvas.set_active_graph(check_id);before=set(self.canvas.graph.nodes);self.canvas.begin_placement('const')
        entry=self.canvas.logic.blueprint.graphs[check_id].entry
        point=self.canvas.mapFromScene(self.canvas.node_items[entry].scenePos()+QPointF(40,150))
        QTest.mouseClick(self.canvas.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        added=set(self.canvas.graph.nodes)-before;self.assertEqual(len(added),1);node=self.canvas.graph.nodes[added.pop()]
        self.assertLess(abs(node.x),500)
    def test_clicking_wire_focuses_its_function_section(self):
        get_id=next(g.id for g in self.logic.blueprint.graphs.values() if g.function=='get_input')
        check_id=next(g.id for g in self.logic.blueprint.graphs.values() if g.function=='check_output')
        self.canvas.set_active_graph(check_id);a=self.canvas.add_node('const',(0,0));b=self.canvas.add_node('arithmetic',(300,0))
        self.assertTrue(self.canvas.connect_ports((a,'value'),(b,'a')));self.canvas.fit_all();self.app.processEvents()
        wire=self.canvas.wire_items[-1];point=self.canvas.mapFromScene(wire.path().pointAtPercent(.5));self.canvas.set_active_graph(get_id)
        QTest.mouseClick(self.canvas.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        self.assertEqual(self.canvas.graph.function,'check_output')
    def test_port_interaction_targets_the_ports_function(self):
        get_id=next(g.id for g in self.logic.blueprint.graphs.values() if g.function=='get_input')
        check_id=next(g.id for g in self.logic.blueprint.graphs.values() if g.function=='check_output')
        self.canvas.set_active_graph(check_id);node=self.canvas.add_node('const',(0,0));self.canvas.set_active_graph(get_id)
        self.canvas.begin_placement('arithmetic',((node,'value'),'out'))
        self.assertEqual(self.canvas.graph.function,'check_output')
    def test_reconnect_cancel_preserves_old_wire(self):
        a=self.canvas.add_node('const',(0,0));b=self.canvas.add_node('arithmetic',(300,0));self.canvas.connect_ports((a,'value'),(b,'a'));edges=list(self.canvas.graph.edges)
        self.canvas.start_wire((b,'a'),'in');self.canvas.cancel_interaction();self.assertEqual(self.canvas.graph.edges,edges)
    def test_copy_group_single_undo_and_cross_level_unresolved(self):
        a=self.canvas.add_node('input_field',(0,0),{'binding':{'component_id':123,'direction':'in','width':8}})
        self.canvas.node_items[a].setSelected(True);self.canvas.copy_selection();before=len(self.canvas.graph.nodes)
        self.canvas.paste_selection();self.assertEqual(len(self.canvas.graph.nodes),before+1);self.canvas.undo();self.assertEqual(len(self.canvas.graph.nodes),before)
        self.project.create_level('other','other');other=self.ws.document('other');other.logic.enable_blueprint(make_empty_blueprint(other.logic.context()),confirmed=True)
        self.canvas.load_document(other.logic,other.logic.context());ids=self.canvas.paste_selection()
        self.assertTrue(self.canvas.graph.nodes[ids[0]].properties['binding']['unresolved'])
    def test_cursor_anchored_zoom_and_document_switch_cancel(self):
        self.canvas.begin_placement('const');self.canvas.load_document(self.logic,self.logic.context());self.assertIsNone(self.canvas.ghost)
        pos=QPointF(310,220);before=self.canvas.mapToScene(pos.toPoint())
        event=QWheelEvent(pos,self.canvas.mapToGlobal(pos.toPoint()),QPoint(),QPoint(0,120),Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False)
        self.app.sendEvent(self.canvas.viewport(),event);after=self.canvas.mapToScene(pos.toPoint())
        self.assertLess((after-before).manhattanLength(),3)
    def test_delete_in_property_field_does_not_delete_nodes(self):
        host=QWidget();layout=QVBoxLayout(host);field=QLineEdit('abc');layout.addWidget(field);layout.addWidget(self.canvas);host.show();self.app.processEvents()
        node=self.canvas.add_node('const',(0,0));self.canvas.node_items[node].setSelected(True)
        field.setFocus();field.setCursorPosition(1);QTest.keyClick(field,Qt.Key_Delete)
        self.assertEqual(field.text(),'ac');self.assertIn(node,self.canvas.graph.nodes)
        self.canvas.setParent(None);host.close()
    def test_group_selection_and_disabled_node(self):
        a=self.canvas.add_node('const',(0,0));b=self.canvas.add_node('const',(300,0))
        self.canvas.node_items[a].setSelected(True);self.canvas.node_items[b].setSelected(True)
        before=len(self.logic.history.past);group=self.canvas.group_selection()
        self.assertEqual(set(self.canvas.graph.nodes[group].properties['members']),{a,b});self.assertEqual(len(self.logic.history.past),before+1)
        self.canvas.undo();self.assertNotIn(group,self.canvas.graph.nodes)
    def test_group_comment_uses_function_local_coordinates(self):
        check_id=next(g.id for g in self.logic.blueprint.graphs.values() if g.function=='check_output')
        self.canvas.set_active_graph(check_id);a=self.canvas.add_node('const',(0,0));b=self.canvas.add_node('const',(300,0))
        self.canvas.node_items[a].setSelected(True);self.canvas.node_items[b].setSelected(True);group=self.canvas.group_selection();comment=self.canvas.graph.nodes[group]
        self.assertGreater(comment.x,-100);self.assertLess(comment.x,50)

if __name__=='__main__':unittest.main()
