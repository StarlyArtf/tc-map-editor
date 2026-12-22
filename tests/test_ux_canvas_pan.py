import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from PySide6.QtCore import Qt,QPoint,QPointF
from PySide6.QtGui import QTransform,QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tclevel.circuit import CircuitDocument
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.native_canvas import NativeCircuitView
from tclevel.ui.logic_canvas import LogicCanvas
from tclevel.ui.workbench import MainWindow


class CanvasPanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.windows=[]
        project=Project.create_blank(self.root/'project')
        project.write_file('main','test.si',b'def check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n')
        self.workspace=Workspace(project)

    def tearDown(self):
        for view in self.windows:
            if isinstance(view,MainWindow):view.discard_on_close=True
            view.close();view.deleteLater()
        self.app.processEvents();self.tmp.cleanup()

    def canvas(self,kind,scale=.35):
        if kind=='circuit':
            view=NativeCircuitView();document=CircuitDocument();document.add(2,0,0);document.add(4,10,0)
            view.load_document(document)
        else:
            view=LogicCanvas();view.load_logic(self.workspace.document('main').unified_logic)
        self.windows.append(view);view.resize(1100,700);view.show();self.app.processEvents()
        view.setTransform(QTransform.fromScale(scale,scale));view.centerOn(0,0);self.app.processEvents()
        return view

    def pan(self,view,delta,button=Qt.MiddleButton):
        start=view.viewport().rect().center();anchor=view.mapToScene(start)
        QTest.mousePress(view.viewport(),button,Qt.NoModifier,start)
        QTest.mouseMove(view.viewport(),start+delta,5)
        QTest.mouseRelease(view.viewport(),button,Qt.NoModifier,start+delta)
        self.app.processEvents();after=view.mapFromScene(anchor)
        self.assertAlmostEqual(after.x()-start.x(),delta.x(),delta=3)
        self.assertAlmostEqual(after.y()-start.y(),delta.y(),delta=3)

    def test_small_circuit_can_pan_at_35_and_10_percent(self):
        for scale in (.35,.10):
            with self.subTest(scale=scale):
                view=self.canvas('circuit',scale)
                before=[(c.permanent_id,c.x,c.y) for c in view.document.data.components]
                for delta in (QPoint(-300,0),QPoint(300,0),QPoint(0,180),QPoint(0,-180)):
                    self.pan(view,delta)
                self.assertEqual([(c.permanent_id,c.x,c.y) for c in view.document.data.components],before)

    def test_both_canvases_pan_past_each_existing_edge(self):
        for kind in ('circuit','blueprint'):
            for edge,delta in ((QPointF(1e6,0),QPoint(-300,0)),(QPointF(-1e6,0),QPoint(300,0)),
                               (QPointF(0,1e6),QPoint(0,-180)),(QPointF(0,-1e6),QPoint(0,180))):
                with self.subTest(kind=kind,edge=edge):
                    view=self.canvas(kind);view.centerOn(edge);self.app.processEvents()
                    for _ in range(3):self.pan(view,delta)

    def test_zoom_out_preserves_cursor_anchor_then_allows_panning(self):
        for kind in ('circuit','blueprint'):
            with self.subTest(kind=kind):
                view=self.canvas(kind);pos=QPoint(310,210);before=view.mapToScene(pos)
                event=QWheelEvent(QPointF(pos),QPointF(view.viewport().mapToGlobal(pos)),QPoint(),QPoint(0,-120),Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False)
                self.app.sendEvent(view.viewport(),event);self.app.processEvents()
                self.assertLess(view.transform().m11(),.35)
                self.assertLess((view.mapToScene(pos)-before).manhattanLength()*view.transform().m11(),3)
                self.pan(view,QPoint(-300,150))

    def test_rebuild_keeps_camera_after_panning_beyond_content(self):
        for kind in ('circuit','blueprint'):
            with self.subTest(kind=kind):
                view=self.canvas(kind);view.centerOn(1e6,0);self.app.processEvents()
                for _ in range(4):self.pan(view,QPoint(-300,0))
                center=view.mapToScene(view.viewport().rect().center());scale=view.transform().m11()
                view.rebuild();self.app.processEvents()
                after=view.mapToScene(view.viewport().rect().center())
                self.assertLess((after-center).manhattanLength()*scale,3)
                self.assertAlmostEqual(view.transform().m11(),scale)

    def test_large_viewport_at_low_zoom_remains_draggable(self):
        view=self.canvas('circuit',.10);view.resize(1800,900);self.app.processEvents()
        self.pan(view,QPoint(-300,150))

    def test_space_left_drag_still_pans_small_circuits(self):
        view=self.canvas('circuit')
        QTest.keyPress(view,Qt.Key_Space)
        self.pan(view,QPoint(-300,150),Qt.LeftButton)
        QTest.keyRelease(view,Qt.Key_Space)

    def test_component_placement_after_panning_uses_visible_grid(self):
        view=self.canvas('circuit')
        for _ in range(4):self.pan(view,QPoint(-300,0))
        view.begin_placement(4)
        position=view.viewport().rect().center()+QPoint(65,43)
        QTest.mouseMove(view.viewport(),position,5);self.app.processEvents()
        point=view.mapToScene(position);before={c.permanent_id for c in view.document.data.components}
        QTest.mouseClick(view.viewport(),Qt.LeftButton,Qt.NoModifier,position);self.app.processEvents()
        created=next(c for c in view.document.data.components if c.permanent_id not in before)
        self.assertEqual((created.x,created.y),(round(point.x()/18),round(point.y()/18)))

    def test_saved_far_circuit_view_can_be_restored(self):
        window=MainWindow(settings_path=self.root/'session.json');self.windows.append(window)
        window.load_project(self.workspace.project);window.show();self.app.processEvents()
        window.model.views.setdefault('circuits',{})['main']={'scale':.35,'center':[50000,-50000]}
        window.restore_view('main');self.app.processEvents()
        view=window.circuit_view;point=view.mapToScene(view.viewport().rect().center())
        self.assertAlmostEqual(view.transform().m11(),.35)
        self.assertAlmostEqual(point.x(),50000,delta=6)
        self.assertAlmostEqual(point.y(),-50000,delta=6)
