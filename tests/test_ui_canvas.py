import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
import time
from PySide6.QtWidgets import QApplication,QStyleOptionGraphicsItem,QStyle
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint,Qt,QEvent
from PySide6.QtCore import QPointF
from PySide6.QtGui import QWheelEvent,QImage,QColor,QPainter,QPixmap,QMouseEvent,QFocusEvent,QPainterPathStroker
from tclevel.circuit import CircuitDocument
from tclevel.ui.native_canvas import NativeCircuitView,CELL


class NativeCanvasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.doc=CircuitDocument();self.a=self.doc.add(2,0,0);self.b=self.doc.add(4,10,0)
        self.view=NativeCircuitView();self.view.resize(800,600);self.view.load_document(self.doc,64);self.view.show();self.view.fit_all();self.app.processEvents()
    def tearDown(self):self.view.close()
    def test_mouse_drag_commits_native_move_and_undo(self):
        item=self.view.nodes[self.b.permanent_id]
        start=self.view.mapFromScene(item.scenePos());end=start+QPoint(40,30)
        QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,start)
        QTest.mouseMove(self.view.viewport(),end,20);QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,end)
        self.assertNotEqual((self.doc.component(self.b.permanent_id).x,self.doc.component(self.b.permanent_id).y),(10,0))
        self.view.undo();self.assertEqual(self.doc.component(self.b.permanent_id).x,10)
    def test_rotate_connect_delete_and_history(self):
        self.view.select_ids([self.b.permanent_id]);self.view.rotate_selected()
        self.assertEqual(self.doc.component(self.b.permanent_id).rotation,1)
        self.view.connect_pins((self.a.permanent_id,'out',0),(self.b.permanent_id,'in',0))
        self.assertEqual(len(self.doc.data.wires),1)
        self.view.select_ids([self.b.permanent_id]);self.view.delete_selection()
        self.assertEqual(len(self.doc.data.components),1)
        self.view.undo();self.assertEqual(len(self.doc.data.components),2)

    def test_zoom_anchors_cursor_and_middle_button_pans(self):
        cursor=QPoint(340,220);before=self.view.mapToScene(cursor)
        event=QWheelEvent(QPointF(cursor),QPointF(cursor),QPoint(),QPoint(0,120),Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False)
        self.view.wheelEvent(event);after=self.view.mapToScene(cursor)
        self.assertLess(abs(after.x()-before.x())+abs(after.y()-before.y()),2)
        horizontal=self.view.horizontalScrollBar().value()
        QTest.mousePress(self.view.viewport(),Qt.MiddleButton,Qt.NoModifier,cursor)
        QTest.mouseMove(self.view.viewport(),cursor+QPoint(70,20),20)
        QTest.mouseRelease(self.view.viewport(),Qt.MiddleButton,Qt.NoModifier,cursor+QPoint(70,20))
        self.assertNotEqual(horizontal,self.view.horizontalScrollBar().value())

    def test_wire_mode_clears_selection_and_uses_crosshair(self):
        self.view.select_ids([self.b.permanent_id]);self.view.set_link_mode(True)
        self.assertEqual(self.view.selected_ids(),[])
        self.assertEqual(self.view.viewport().cursor().shape(),Qt.CrossCursor)
        self.view.set_link_mode(False)
        self.assertEqual(self.view.viewport().cursor().shape(),Qt.ArrowCursor)

    def test_wire_drag_from_empty_space_creates_octilinear_route_with_visible_width(self):
        self.view.set_link_mode(True)
        start=self.view.mapFromScene(QPointF(0,4*CELL));end=self.view.mapFromScene(QPointF(5*CELL,7*CELL))
        QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,start)
        QTest.mouseMove(self.view.viewport(),end,20);QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,end)
        self.assertEqual([w.points for w in self.doc.data.wires],[[(0,4),(2,4)],[(2,4),(5,7)]])
        self.view.undo();self.assertEqual(self.doc.data.wires,[])
        self.view.redo()
        pen=self.view.wires[0].pen();self.assertEqual(pen.widthF(),4)
        self.assertEqual(pen.capStyle(),Qt.RoundCap);self.assertEqual(pen.joinStyle(),Qt.RoundJoin)

    def test_wire_drag_accepts_input_input_and_output_output(self):
        for direction in ('in','out'):
            with self.subTest(direction=direction):
                doc=CircuitDocument();a=doc.add(4,0,0);b=doc.add(4,10,0)
                self.view.load_document(doc,64);self.view.fit_all();self.view.set_link_mode(True);self.app.processEvents()
                endpoints=[(-1,-1),(9,-1)] if direction=='in' else [(2,0),(12,0)]
                start=self.view.mapFromScene(QPointF(endpoints[0][0]*CELL,endpoints[0][1]*CELL))
                end=self.view.mapFromScene(QPointF(endpoints[1][0]*CELL,endpoints[1][1]*CELL))
                QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,start)
                QTest.mouseMove(self.view.viewport(),end,20)
                QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,end)
                self.assertEqual([wire.points for wire in doc.data.wires],[endpoints])
                self.view.undo();self.assertEqual(doc.data.wires,[])
                self.view.redo();self.assertEqual([wire.points for wire in doc.data.wires],[endpoints])

    def test_wire_width_scales_with_canvas_zoom_instead_of_staying_screen_cosmetic(self):
        self.doc.add_wire([(0,0),(10,0)]);self.view.rebuild();item=self.view.wires[0]
        self.assertFalse(item.pen().isCosmetic())
        def thickness(scale):
            image=QImage(400,200,QImage.Format_ARGB32);image.fill(Qt.transparent)
            painter=QPainter(image);painter.setRenderHint(QPainter.Antialiasing);painter.translate(40,100);painter.scale(scale,scale)
            option=QStyleOptionGraphicsItem();option.exposedRect=item.boundingRect()
            item.paint(painter,option);painter.end()
            return sum(1 for y in range(image.height()) if image.pixelColor(70,y).alpha()>10)
        normal=thickness(1);zoomed=thickness(2)
        self.assertGreaterEqual(normal,3);self.assertGreaterEqual(zoomed,normal*1.7)

    def render_wire(self,item,selected):
        item.setSelected(selected)
        image=QImage(240,300,QImage.Format_ARGB32);image.fill(Qt.transparent)
        painter=QPainter(image);painter.setRenderHint(QPainter.Antialiasing);painter.translate(40,30)
        option=QStyleOptionGraphicsItem()
        if selected:option.state|=QStyle.State_Selected
        item.paint(painter,option);painter.end()
        return image

    def test_wire_selection_changes_color_and_deselect_restores_original(self):
        self.doc.add_wire([(0,4),(8,4),(8,12)]);self.view.rebuild();item=self.view.wires[0]
        original=self.render_wire(item,False)
        point=self.view.mapFromScene(QPointF(4*CELL,4*CELL))
        QTest.mouseClick(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        self.assertTrue(item.isSelected())
        selected=self.render_wire(item,True)
        self.assertNotEqual(original.pixelColor(80,102),selected.pixelColor(80,102))
        self.assertEqual(self.render_wire(item,False),original)
        self.assertEqual(item.pen().widthF(),4)
        self.assertEqual(self.doc.data.wires[0].color,0)

    def test_selected_bent_wire_does_not_paint_a_bounding_box(self):
        self.doc.add_wire([(0,4),(8,4),(8,12)]);self.view.rebuild();item=self.view.wires[0]
        stroker=QPainterPathStroker();stroker.setWidth(8);allowed=stroker.createStroke(item.path())
        for theme in ('dark','light'):
            self.view.setProperty('editorTheme',theme)
            image=self.render_wire(item,True)
            outside=sum(image.pixelColor(x,y).alpha()>0 and not allowed.contains(QPointF(x-40+.5,y-30+.5))
                        for y in range(image.height()) for x in range(image.width()))
            self.assertEqual(outside,0,theme)

    def test_wires_render_above_component_artwork_and_below_pins(self):
        self.doc.add_wire([(0,0),(10,0)]);self.view.rebuild();wire=self.view.wires[0];node=self.view.nodes[self.b.permanent_id]
        self.assertGreater(wire.zValue(),node.zValue())
        self.assertTrue(all(child.zValue()>wire.zValue() for child in node.childItems() if child.data(1) is not None))

    def test_eraser_click_deletes_hit_wire_and_undo_restores_it(self):
        self.view.set_erase_mode(True)
        self.doc.add_wire([(0,10),(10,10)]);self.view.rebuild()
        point=self.view.mapFromScene(QPointF(4*CELL,10*CELL))
        QTest.mouseClick(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        self.assertEqual(len(self.doc.data.wires),0)
        self.view.undo();self.assertEqual(len(self.doc.data.wires),1)

    def test_eraser_click_deletes_hit_component_and_undo_restores_it(self):
        self.view.set_erase_mode(True)
        count=len(self.doc.data.components);point=self.view.mapFromScene(QPointF(10*CELL,0))
        QTest.mouseClick(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        self.assertEqual(len(self.doc.data.components),count-1)
        self.view.undo();self.assertEqual(len(self.doc.data.components),count)

    def right_move(self,position):
        event=QMouseEvent(QEvent.MouseMove,QPointF(position),QPointF(self.view.viewport().mapToGlobal(position)),Qt.NoButton,Qt.RightButton,Qt.NoModifier)
        QApplication.sendEvent(self.view.viewport(),event)
    def erase_move(self,position):
        event=QMouseEvent(QEvent.MouseMove,QPointF(position),QPointF(self.view.viewport().mapToGlobal(position)),Qt.NoButton,Qt.LeftButton,Qt.NoModifier)
        QApplication.sendEvent(self.view.viewport(),event)

    def test_eraser_drag_sweeps_components_and_thin_wire_in_one_undo(self):
        self.view.set_erase_mode(True)
        self.doc.add_wire([(4,-5),(4,5)]);self.view.rebuild();before=len(self.doc.history)
        start=self.view.mapFromScene(QPointF(-5*CELL,0));end=self.view.mapFromScene(QPointF(10*CELL,0))
        QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,start);self.erase_move(end)
        QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,end)
        self.assertEqual(self.doc.data.components,[]);self.assertEqual(self.doc.data.wires,[])
        self.assertEqual(len(self.doc.history),before+1)
        self.view.undo();self.assertEqual(len(self.doc.data.components),2);self.assertEqual(len(self.doc.data.wires),1)
        self.view.redo();self.assertEqual(self.doc.data.components,[]);self.assertEqual(self.doc.data.wires,[])

    def test_eraser_hold_keeps_deleting_overlapping_objects_without_moving(self):
        self.view.set_erase_mode(True)
        self.doc.add(2,0,0);self.view.rebuild();point=self.view.mapFromScene(QPointF(0,0))
        QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point);QTest.qWait(350)
        QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        self.assertEqual([c.permanent_id for c in self.doc.data.components],[self.b.permanent_id])
        self.view.undo();self.assertEqual(len(self.doc.data.components),3)

    def test_brief_eraser_click_does_not_peel_overlapping_objects(self):
        self.view.set_erase_mode(True)
        self.doc.add(2,0,0);self.view.rebuild();point=self.view.mapFromScene(QPointF(0,0))
        QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point);QTest.qWait(100)
        QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point);QTest.qWait(200)
        self.assertEqual(len(self.doc.data.components),2)
        self.view.undo();self.assertEqual(len(self.doc.data.components),3)

    def test_eraser_drag_stops_on_release_escape_and_focus_loss(self):
        for stop in ('release','escape','focus'):
            with self.subTest(stop=stop):
                self.view.set_erase_mode(True)
                point=self.view.mapFromScene(QPointF(10*CELL,0));other=self.view.mapFromScene(QPointF(0,0))
                QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
                if stop=='release':QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
                elif stop=='escape':QTest.keyClick(self.view,Qt.Key_Escape)
                else:QApplication.sendEvent(self.view,QFocusEvent(QEvent.FocusOut))
                self.erase_move(other);QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,other)
                self.assertEqual([c.permanent_id for c in self.doc.data.components],[self.a.permanent_id])
                self.view.undo();self.assertEqual(len(self.doc.data.components),2)

    def test_right_drag_exiting_wire_or_placement_mode_never_starts_deleting(self):
        for mode in ('wire','placement'):
            with self.subTest(mode=mode):
                if mode=='wire':self.view.set_link_mode(True)
                else:self.view.begin_placement(2)
                start=self.view.mapFromScene(QPointF(10*CELL,0));end=self.view.mapFromScene(QPointF(0,0))
                QTest.mousePress(self.view.viewport(),Qt.RightButton,Qt.NoModifier,start);self.right_move(end)
                QTest.mouseRelease(self.view.viewport(),Qt.RightButton,Qt.NoModifier,end)
                self.assertEqual(len(self.doc.data.components),2)

    def test_switching_document_finishes_erase_and_never_erases_next_level(self):
        self.view.set_erase_mode(True)
        point=self.view.mapFromScene(QPointF(10*CELL,0));QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        following=CircuitDocument();following.add(2,0,0);self.view.load_document(following)
        other=self.view.mapFromScene(QPointF(0,0));self.erase_move(other)
        QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,other)
        self.assertEqual(len(following.data.components),1)
        self.doc.undo();self.assertEqual(len(self.doc.data.components),2)

    def test_empty_erase_gesture_keeps_redo_available(self):
        self.view.set_erase_mode(True)
        self.doc.delete([self.b.permanent_id]);self.doc.undo();before=len(self.doc.history)
        point=self.view.mapFromScene(QPointF(-4*CELL,-6*CELL))
        QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        self.assertEqual(len(self.doc.history),before);self.view.redo()
        self.assertEqual(len(self.doc.data.components),1)

    def test_right_click_exits_wire_mode_without_deleting_hit_wire(self):
        self.doc.add_wire([(0,10),(10,10)]);self.view.rebuild();self.view.set_link_mode(True)
        point=self.view.mapFromScene(QPointF(4*CELL,10*CELL))
        QTest.mouseClick(self.view.viewport(),Qt.RightButton,Qt.NoModifier,point)
        self.assertEqual(len(self.doc.data.wires),1)
        self.assertFalse(self.view.link_mode)
        self.assertEqual(self.view.viewport().cursor().shape(),Qt.ArrowCursor)

    def test_right_click_while_dragging_wire_only_cancels_the_draft(self):
        self.doc.add_wire([(0,10),(10,10)]);self.view.rebuild();self.view.set_link_mode(True);count=len(self.doc.data.wires)
        start=self.view.mapFromScene(QPointF(4*CELL,10*CELL));end=self.view.mapFromScene(QPointF(8*CELL,6*CELL))
        QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,start);QTest.mouseMove(self.view.viewport(),end,20)
        QTest.mouseClick(self.view.viewport(),Qt.RightButton,Qt.NoModifier,end)
        self.assertEqual(len(self.doc.data.wires),count)
        self.assertIsNone(self.view.link_start)
        self.assertFalse(self.view.link_mode)

    def test_clicking_existing_wire_splits_it_into_independent_segments(self):
        self.doc.add_wire([(0,10),(10,10)]);self.view.rebuild();self.view.set_link_mode(True)
        point=self.view.mapFromScene(QPointF(4*CELL,10*CELL))
        QTest.mouseClick(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        self.assertEqual([w.points for w in self.doc.data.wires],[[(0,10),(4,10)],[(4,10),(10,10)]])
        self.view.undo();self.assertEqual([w.points for w in self.doc.data.wires],[[(0,10),(10,10)]])

    def test_escape_cancels_in_progress_wire_without_writing_data(self):
        self.view.set_link_mode(True);count=len(self.doc.data.wires)
        start=self.view.mapFromScene(QPointF(0,4*CELL));end=self.view.mapFromScene(QPointF(5*CELL,7*CELL))
        QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,start);QTest.mouseMove(self.view.viewport(),end,20)
        QTest.keyClick(self.view,Qt.Key_Escape);QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,end)
        self.assertEqual(len(self.doc.data.wires),count)
        self.assertIsNone(self.view.link_start)
        self.assertIsNone(self.view.rubber)
        self.assertFalse(self.view.link_mode)

    def test_escape_exits_idle_wire_mode(self):
        self.view.set_link_mode(True);QTest.keyClick(self.view,Qt.Key_Escape)
        self.assertFalse(self.view.link_mode)
        self.assertEqual(self.view.viewport().cursor().shape(),Qt.ArrowCursor)

    def test_drawn_bend_segments_can_be_selected_and_deleted_separately(self):
        self.view.set_link_mode(True)
        start=self.view.mapFromScene(QPointF(0,4*CELL));end=self.view.mapFromScene(QPointF(5*CELL,7*CELL))
        QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,start);QTest.mouseMove(self.view.viewport(),end,20)
        QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,end);QTest.keyClick(self.view,Qt.Key_Escape)
        point=self.view.mapFromScene(QPointF(CELL,4*CELL));QTest.mouseClick(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        QTest.keyClick(self.view,Qt.Key_Delete)
        self.assertEqual([w.points for w in self.doc.data.wires],[[(2,4),(5,7)]])
        self.view.undo();self.assertEqual(len(self.doc.data.wires),2)

    def test_placement_ghost_follows_grid_under_cursor(self):
        self.view.begin_placement(4)
        self.assertEqual(self.view.placement_kind,4)
        self.assertIsNotNone(self.view.placement_ghost)
        self.assertLess(self.view.placement_ghost.opacity(),.8)
        cursor=QPoint(420,260);QTest.mouseMove(self.view.viewport(),cursor,20)
        point=self.view.mapToScene(cursor)
        expected=QPoint(round(point.x()/CELL)*CELL,round(point.y()/CELL)*CELL)
        self.assertEqual(QPoint(round(self.view.placement_ghost.x()),round(self.view.placement_ghost.y())),expected)

    def test_placement_hotkeys_rotate_ghost_in_90_degree_steps(self):
        count=len(self.doc.data.components);self.view.begin_placement(2);self.view.setFocus()
        QTest.keyClick(self.view,Qt.Key_R);QTest.keyClick(self.view,Qt.Key_Space)
        self.assertEqual(self.view.placement_rotation,2)
        self.assertEqual(self.view.placement_ghost.component.rotation,2)
        self.assertEqual(len(self.doc.data.components),count)

    def test_component_body_uses_game_sprite_canvas_at_twenty_pixels_per_cell(self):
        with tempfile.TemporaryDirectory() as folder:
            image=QImage(140,100,QImage.Format_ARGB32);image.fill(QColor(255,0,0,255));image.save(str(Path(folder)/'com_and_bit.png'))
            self.view.set_sprite_directory(folder);self.view.rebuild()
            item=self.view.nodes[self.b.permanent_id]
            self.assertAlmostEqual(item.body.width(),140*CELL/20)
            self.assertAlmostEqual(item.body.height(),100*CELL/20)
            self.assertAlmostEqual(item.body.center().x(),0)
            self.assertAlmostEqual(item.body.center().y(),0)

    def test_component_paint_preserves_the_sprite_transparent_canvas(self):
        with tempfile.TemporaryDirectory() as folder:
            sprite=QImage(40,40,QImage.Format_ARGB32);sprite.fill(Qt.transparent)
            painter=QPainter(sprite);painter.fillRect(10,10,20,20,QColor(255,0,0,255));painter.end()
            sprite.save(str(Path(folder)/'com_and_bit.png'))
            self.view.set_sprite_directory(folder);self.view.rebuild();item=self.view.nodes[self.b.permanent_id]
            rendered=QImage(120,120,QImage.Format_ARGB32);rendered.fill(Qt.transparent)
            painter=QPainter(rendered);painter.translate(60,60);item.paint(painter,None);painter.end()
            self.assertGreater(rendered.pixelColor(60,60).alpha(),0)
            self.assertEqual(rendered.pixelColor(42,60).alpha(),0)

    def test_node_selection_uses_visible_sprite_alpha_instead_of_full_canvas(self):
        with tempfile.TemporaryDirectory() as folder:
            sprite=QImage(40,40,QImage.Format_ARGB32);sprite.fill(Qt.transparent)
            painter=QPainter(sprite);painter.fillRect(10,5,20,30,QColor(255,0,0));painter.end()
            sprite.save(str(Path(folder)/'com_and_bit.png'))
            self.view.set_sprite_directory(folder);self.view.rebuild();item=self.view.nodes[self.b.permanent_id]
            shape=item.shape().boundingRect()
            self.assertAlmostEqual(shape.width(),18);self.assertAlmostEqual(shape.height(),27)
            self.assertAlmostEqual(item.selection_rect.width(),18);self.assertAlmostEqual(item.selection_rect.height(),27)
            self.assertLessEqual(item.hit_shape.elementCount(),5)
            self.assertTrue(item.shape().contains(QPointF(0,0)))
            self.assertFalse(item.shape().contains(QPointF(-15,0)))

    def test_visible_selection_rect_follows_component_rotation(self):
        with tempfile.TemporaryDirectory() as folder:
            sprite=QImage(40,40,QImage.Format_ARGB32);sprite.fill(Qt.transparent)
            painter=QPainter(sprite);painter.fillRect(10,5,20,30,QColor(255,0,0));painter.end()
            sprite.save(str(Path(folder)/'com_and_bit.png'))
            self.b.rotation=1;self.view.set_sprite_directory(folder);self.view.rebuild();item=self.view.nodes[self.b.permanent_id]
            self.assertAlmostEqual(item.selection_rect.width(),27)
            self.assertAlmostEqual(item.selection_rect.height(),18)

    def test_auto_routing_bounds_match_visible_body_after_rotation(self):
        with tempfile.TemporaryDirectory() as folder:
            sprite=QImage(80,60,QImage.Format_ARGB32);sprite.fill(Qt.transparent)
            painter=QPainter(sprite);painter.fillRect(20,10,30,40,QColor('red'));painter.end()
            sprite.save(str(Path(folder)/'com_and_bit.png'))
            for rotation in range(4):
                self.b.rotation=rotation;self.view.set_sprite_directory(folder)
                item=self.view.nodes[self.b.permanent_id];rect=item.selection_rect.translated(item.pos())
                expected=(rect.left()/CELL,rect.top()/CELL,rect.right()/CELL,rect.bottom()/CELL)
                for actual,wanted in zip(self.view.component_body_bounds(self.b),expected):self.assertAlmostEqual(actual,wanted)
            self.view.set_sprite_directory(None)
            item=self.view.nodes[self.b.permanent_id];rect=item.body.translated(item.pos())
            expected=(rect.left()/CELL,rect.top()/CELL,rect.right()/CELL,rect.bottom()/CELL)
            for actual,wanted in zip(self.view.component_body_bounds(self.b),expected):self.assertAlmostEqual(actual,wanted)

    def test_opaque_sprite_uses_its_full_rectangle_for_selection_and_routing(self):
        with tempfile.TemporaryDirectory() as folder:
            sprite=QImage(80,60,QImage.Format_RGB32);sprite.fill(QColor('red'))
            sprite.save(str(Path(folder)/'com_and_bit.png'));self.view.set_sprite_directory(folder)
            item=self.view.nodes[self.b.permanent_id]
            self.assertAlmostEqual(item.selection_rect.width(),80*CELL/20)
            self.assertAlmostEqual(item.selection_rect.height(),60*CELL/20)
            left,top,right,bottom=self.view.component_body_bounds(self.b)
            self.assertAlmostEqual(right-left,4);self.assertAlmostEqual(bottom-top,3)

    def test_sprite_visible_bounds_are_cached_for_repeated_component_types(self):
        with tempfile.TemporaryDirectory() as folder:
            sprite=QImage(40,40,QImage.Format_ARGB32);sprite.fill(Qt.transparent)
            painter=QPainter(sprite);painter.fillRect(10,5,20,30,QColor(255,0,0));painter.end()
            sprite.save(str(Path(folder)/'com_and_bit.png'))
            self.doc.add(4,20,0);self.view.set_sprite_directory(folder)
            self.assertIn(('com_and_bit',False),self.view.sprite_content_cache)
            self.assertEqual(len([key for key in self.view.sprite_content_cache if key[0]=='com_and_bit']),1)

    def test_sprite_tint_preserves_color_classes_transparency_and_channel_ties(self):
        colors=[(255,0,0),(0,255,0),(0,0,255),(80,80,20),(80,20,80),(20,80,80),(90,90,90)]
        alphas=[0,1,27,128,254,255]
        source=QImage(len(colors),len(alphas),QImage.Format_RGBA8888)
        for y,alpha in enumerate(alphas):
            for x,rgb in enumerate(colors):source.setPixelColor(x,y,QColor(*rgb,alpha))
        original=QPixmap.fromImage(source)
        for level in (False,True):
            expected=original.toImage().convertToFormat(QImage.Format_ARGB32)
            for y in range(expected.height()):
                for x in range(expected.width()):
                    pixel=expected.pixelColor(x,y)
                    if not pixel.alpha():continue
                    color=QColor('#e0e8f2' if pixel.blue()>=max(pixel.red(),pixel.green()) else '#61758e' if pixel.green()>=pixel.red() else '#293c4d' if level else '#263548')
                    color.setAlpha(pixel.alpha());expected.setPixelColor(x,y,color)
            actual=self.view._sprite_theme(original,level).toImage().convertToFormat(QImage.Format_ARGB32)
            expected=QPixmap.fromImage(expected).toImage().convertToFormat(QImage.Format_ARGB32)
            self.assertEqual(actual,expected)

    def test_sprite_tint_library_sized_batch_has_bounded_cpu_cost(self):
        # About two million pixels: smaller than the measured startup library.
        # CPU time excludes scheduling delays; the budget allows substantial
        # headroom over bulk conversion, but catches per-pixel Qt object calls.
        source=QPixmap(1024,1024);source.fill(QColor(255,0,0))
        start=time.process_time()
        for level in (False,True):self.view._sprite_theme(source,level)
        self.assertLess(time.process_time()-start,2.0,'元件图片配色阻塞了启动，请使用批量像素处理。')

    def test_sprite_rotation_swaps_canvas_and_keeps_pins_at_native_coordinates(self):
        with tempfile.TemporaryDirectory() as folder:
            image=QImage(140,100,QImage.Format_ARGB32);image.fill(QColor(255,0,0,255));image.save(str(Path(folder)/'com_and_bit.png'))
            self.b.rotation=1;self.view.set_sprite_directory(folder);self.view.rebuild();item=self.view.nodes[self.b.permanent_id]
            self.assertAlmostEqual(item.body.width(),100*CELL/20)
            self.assertAlmostEqual(item.body.height(),140*CELL/20)
            expected={('in',0):QPointF(CELL,-CELL),('in',1):QPointF(-CELL,-CELL),('out',0):QPointF(0,2*CELL)}
            for child in item.childItems():
                data=child.data(1)
                if data is not None:self.assertEqual(child.pos(),expected[(data[1],data[2])])

    def test_left_click_places_repeated_components_and_keeps_ghost_active(self):
        self.view.begin_placement(2);self.view.setFocus();QTest.keyClick(self.view,Qt.Key_R)
        count=len(self.doc.data.components);points=[]
        for cursor in (QPoint(360,240),QPoint(500,320)):
            QTest.mouseMove(self.view.viewport(),cursor,20);scene=self.view.mapToScene(cursor)
            points.append((round(scene.x()/CELL),round(scene.y()/CELL)))
            QTest.mouseClick(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,cursor)
        self.assertEqual(len(self.doc.data.components),count+2)
        placed=self.doc.data.components[-2:]
        self.assertEqual([(component.x,component.y) for component in placed],points)
        self.assertEqual([component.rotation for component in placed],[1,1])
        self.assertEqual(self.view.placement_kind,2)
        self.assertIsNotNone(self.view.placement_ghost)

    def test_escape_and_right_click_cancel_continuous_placement(self):
        count=len(self.doc.data.components);self.view.begin_placement(2);self.view.setFocus();QTest.keyClick(self.view,Qt.Key_Escape)
        self.assertIsNone(self.view.placement_kind);self.assertIsNone(self.view.placement_ghost)
        self.view.begin_placement(2);QTest.mouseClick(self.view.viewport(),Qt.RightButton,Qt.NoModifier,QPoint(400,260))
        self.assertIsNone(self.view.placement_kind);self.assertIsNone(self.view.placement_ghost)
        self.assertEqual(len(self.doc.data.components),count)

    def test_level_body_edges_sit_close_to_pins_in_both_orientations(self):
        level=self.doc.add(59,20,10);margin=CELL*.35
        for rotation in (0,1):
            level.rotation=rotation;self.view.rebuild()
            item=self.view.nodes[level.permanent_id]
            pins=self.doc.catalog.pins(level)
            xs=[(pin.x-level.x)*CELL for pin in pins];ys=[(pin.y-level.y)*CELL for pin in pins]
            if rotation==0:
                self.assertAlmostEqual(item.body.left(),min(xs)+margin)
                self.assertAlmostEqual(item.body.right(),max(xs)-margin)
            else:
                self.assertAlmostEqual(item.body.top(),min(ys)+margin)
                self.assertAlmostEqual(item.body.bottom(),max(ys)-margin)

    def test_native_pin_drag_connects_and_copy_paste_reassigns_identity(self):
        self.view.link_mode=True
        a=self.doc.pin(self.a.permanent_id,'out',0);b=self.doc.pin(self.b.permanent_id,'in',0)
        start=self.view.mapFromScene(a.x*CELL,a.y*CELL);end=self.view.mapFromScene(b.x*CELL,b.y*CELL)
        QTest.mousePress(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,start)
        QTest.mouseMove(self.view.viewport(),end,20);QTest.mouseRelease(self.view.viewport(),Qt.LeftButton,Qt.NoModifier,end)
        self.assertEqual(len(self.doc.data.wires),2)
        self.view.select_ids([self.a.permanent_id,self.b.permanent_id]);self.view.copy_selection();self.view.paste_selection()
        self.assertEqual(len(self.doc.data.components),4)
        self.assertEqual(len({c.permanent_id for c in self.doc.data.components}),4)
        self.assertEqual(len(self.doc.data.wires),4)


if __name__=='__main__':unittest.main()
