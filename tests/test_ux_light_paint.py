"""Check actual backing-store updates as well as complete-widget renders."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
import unittest
from pathlib import Path
from PySide6.QtCore import Qt,QPoint
from PySide6.QtGui import QPalette,QPixmap,QPainter,QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QWidget,QScrollArea
from tclevel.circuit import CircuitDocument
from tclevel.ui.native_canvas import NativeCircuitView
from tclevel.ui.workbench import MainWindow
from tclevel.ui.window_chrome import DocumentTabBar
from tclevel.ui.theme import STYLE,appearance_stylesheet,application_palette


class LightPaintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.original_palette=QPalette(cls.app.palette());cls.app.setPalette(application_palette('dark'))

    @classmethod
    def tearDownClass(cls):cls.app.setPalette(cls.original_palette)

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.windows=[]

    def tearDown(self):
        for window in self.windows:
            if isinstance(window,MainWindow):window.discard_on_close=True
            window.close();window.deleteLater()
        self.app.processEvents();self.tmp.cleanup()

    def workbench(self):
        window=MainWindow(settings_path=self.root/'session.json');self.windows.append(window)
        window.show();self.app.processEvents();return window

    def test_theme_reaches_scroll_contents_and_toolbars(self):
        window=self.workbench()
        for theme,light in [('light',True),('dark',False),('light',True)]:
            window.appearance.change(theme,125);self.app.processEvents()
            bodies=[window.properties.form_body,window.file_editor.path_label.parentWidget()]
            bodies.extend(area.widget() for area in window.findChildren(QScrollArea) if area.widget())
            for body in bodies:
                with self.subTest(theme=theme,body=body.metaObject().className()):
                    color=QWidget.palette(body).color(QPalette.Window)
                    self.assertEqual(color.lightness()>180,light,color.name())

    def test_new_scroll_contents_use_active_light_palette(self):
        window=self.workbench();window.appearance.change('light',100)
        scroll=QScrollArea(window);body=QWidget();scroll.setWidget(body);scroll.show()
        self.app.processEvents();self.app.processEvents()
        self.assertGreater(body.palette().color(QPalette.Window).lightness(),180)

    def test_theme_switch_keeps_input_placeholders_readable(self):
        window=self.workbench();field=window.properties.numbers['tests']
        for theme in ('light','dark','light'):
            window.appearance.change(theme,100);self.app.processEvents()
            palette=field.palette()
            background=palette.color(QPalette.Base).lightness()
            placeholder=palette.color(QPalette.PlaceholderText).lightness()
            self.assertGreater(abs(placeholder-background),70,theme)

    def test_tree_focus_does_not_resize_or_shift_its_viewport(self):
        window=self.workbench();window.appearance.change('light',125)
        window.title_bar.settings_button.setFocus();self.app.processEvents()
        before=window.tree.viewport().geometry()
        window.tree.setFocus();self.app.processEvents()
        self.assertEqual(window.tree.viewport().geometry(),before)

    def test_document_tab_gap_has_no_native_baseline(self):
        tabs=DocumentTabBar();self.windows.append(tabs)
        tabs.setStyleSheet(appearance_stylesheet(STYLE,'light'));tabs.addTab('main');tabs.resize(600,40);tabs.show()
        self.app.processEvents();image=tabs.grab().toImage()
        x=500;background=image.pixelColor(x,0)
        self.assertTrue(all(image.pixelColor(x,y)==background for y in range(image.height())),
                        'Empty space under the tabs must not contain native bevel lines')

    def test_fractional_zoom_placement_does_not_leave_partial_repaint_trails(self):
        view=NativeCircuitView();self.windows.append(view)
        view.setProperty('editorTheme','light');view.setPalette(application_palette('dark'))
        view.setStyleSheet(appearance_stylesheet(STYLE,'light'));view.resize(800,600)
        document=CircuitDocument();sprite=QPixmap(140,100);sprite.fill(Qt.transparent)
        painter=QPainter(sprite);painter.setBrush(QColor('#61758e'));painter.drawEllipse(40,20,60,60);painter.end()
        sprite.save(str(self.root/(document.catalog.get(4).symbol+'.png')))
        view.load_document(document);view.set_sprite_directory(self.root)
        view.show();view.winId();self.app.processEvents()
        for scale in (.4,.625,1.25):
            view.cancel_placement();view.resetTransform();view.scale(scale,scale);view.centerOn(0,0)
            view.begin_placement(4);self.app.processEvents();QTest.qWait(10)
            self.assert_clean_updates(view)

    def assert_clean_updates(self,view):
        for position in [QPoint(100,100),QPoint(130,125),QPoint(180,180),QPoint(240,240),QPoint(300,280)]:
            QTest.mouseMove(view.viewport(),position,5);self.app.processEvents();QTest.qWait(5)
            partial=view.screen().grabWindow(view.winId()).toImage()
            if partial.isNull():self.skipTest('Backing-store capture is unavailable')
            view.viewport().update();self.app.processEvents();QTest.qWait(5)
            clean=view.screen().grabWindow(view.winId()).toImage()
            self.assertTrue(partial==clean,f'Partial repaint left a trail after moving to {position}')

    def test_blueprint_placement_does_not_leave_partial_repaint_trails(self):
        from tclevel.project import Project
        from tclevel.workspace import Workspace
        from tclevel.ui.logic_canvas import LogicCanvas
        project=Project.create_blank(self.root/'blueprint')
        project.write_file('main','test.si',b'def check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n')
        workspace=Workspace(project);view=LogicCanvas();self.windows.append(view)
        view.setProperty('editorTheme','light');view.setPalette(application_palette('dark'))
        view.setStyleSheet(appearance_stylesheet(STYLE,'light'));view.resize(800,600)
        view.load_logic(workspace.document('main').unified_logic)
        view.resetTransform();view.scale(.625,.625);view.show();view.centerOn(0,0);view.winId()
        self.app.processEvents();view.begin_place('number');self.app.processEvents();QTest.qWait(10)
        self.assertIsNotNone(view.ghost);self.assert_clean_updates(view)

    def test_ui_designer_placement_does_not_leave_partial_repaint_trails(self):
        from tclevel.project import Project
        from tclevel.workspace import Workspace
        from tclevel.ui.native_designer import NativeUIDesigner
        project=Project.create_blank(self.root/'ui-project');workspace=Workspace(project)
        designer=NativeUIDesigner();self.windows.append(designer)
        designer.load_document(workspace.document('main'),workspace)
        view=designer.view;view.setParent(None);self.windows.append(view)
        view.setProperty('editorTheme','light');view.setPalette(application_palette('dark'))
        view.setStyleSheet(appearance_stylesheet(STYLE,'light'));view.resize(800,600)
        view.resetTransform();view.scale(.625,.625);view.show();view.centerOn(0,0);view.winId()
        self.app.processEvents();designer.begin_placement('text');self.app.processEvents();QTest.qWait(10)
        self.assertIsNotNone(designer.placement_ghost);self.assert_clean_updates(view)
