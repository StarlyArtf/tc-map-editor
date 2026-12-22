import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QCheckBox,QHBoxLayout,QScrollArea,QTabBar,QWidget

from tclevel.project import Project
from tclevel.ui.theme import STYLE,appearance_stylesheet,theme_color
from tclevel.ui.workbench import MainWindow


def luminance(color):
    channels=[color.redF(),color.greenF(),color.blueF()]
    linear=[value/12.92 if value<=0.04045 else ((value+0.055)/1.055)**2.4 for value in channels]
    return 0.2126*linear[0]+0.7152*linear[1]+0.0722*linear[2]


def contrast(first,second):
    high,low=sorted((luminance(first),luminance(second)),reverse=True)
    return (high+0.05)/(low+0.05)


class AuditPresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.window=MainWindow(settings_path=self.root/'session.json')
        self.window.load_project(Project.create_blank(self.root/'project'))
        self.window.show();self.app.processEvents()

    def tearDown(self):
        self.window.discard_on_close=True;self.window.close();self.window.deleteLater();self.app.processEvents()
        self.temp.cleanup()

    def test_light_theme_keeps_circuit_outlines_distinct_from_canvas(self):
        canvas=theme_color('#141d29',theme='light')
        outline=theme_color('#61758e',theme='light')
        frame=theme_color('#223447',theme='light')
        self.assertGreaterEqual(contrast(outline,canvas),3.0)
        self.assertGreaterEqual(contrast(frame,canvas),1.25)

    def test_blueprint_fit_all_keeps_nodes_readable_and_exposes_zoom_controls(self):
        self.window.resize(1530,950);self.window.open_level('nand_gate')
        self.window.pages.setCurrentWidget(self.window.blueprint);self.app.processEvents()
        canvas=self.window.blueprint.canvas
        canvas.fit_all();self.app.processEvents()
        self.assertGreaterEqual(canvas.transform().m11(),0.55)
        for name in ('zoom_out_button','zoom_in_button','zoom_label'):
            self.assertTrue(hasattr(self.window.blueprint,name),name)
        self.assertRegex(self.window.blueprint.zoom_label.text(),r'^\d+%$')

    def test_compact_window_hides_outer_panels_and_offers_an_explicit_restore(self):
        self.window.resize(860,560);self.app.processEvents()
        self.assertTrue(hasattr(self.window,'adaptive_panels_action'))
        self.assertFalse(self.window.tree_panel.isVisible())
        self.assertFalse(self.window.circuit_sidebar.isVisible())
        self.window.adaptive_panels_action.trigger();self.app.processEvents()
        self.assertTrue(self.window.tree_panel.isVisible())
        self.assertTrue(self.window.circuit_sidebar.isVisible())
        self.window.resize(1530,950);self.app.processEvents()
        self.assertTrue(self.window.tree_panel.isVisible())
        self.assertTrue(self.window.circuit_sidebar.isVisible())

    def test_pointer_targets_are_large_enough_for_precise_desktop_use(self):
        self.window.open_level('main');self.window.pages.setCurrentWidget(self.window.blueprint)
        self.app.processEvents()
        close=self.window.document_tabs.tabButton(0,QTabBar.RightSide)
        self.assertIsNotNone(close)
        self.assertGreaterEqual(close.width(),24)
        self.assertGreaterEqual(close.height(),24)
        scrollbar=self.window.blueprint.canvas.verticalScrollBar()
        self.assertGreaterEqual(scrollbar.width(),14)
        self.assertGreaterEqual(self.window.splitter.handleWidth(),8)

    def test_compact_pages_do_not_require_horizontal_scrolling(self):
        self.window.resize(860,560);self.window.open_level('nand_gate');self.app.processEvents()
        for page in (self.window.pages.widget(0),self.window.properties,self.window.designer,
                     self.window.file_editor,self.window.blueprint):
            self.window.pages.setCurrentWidget(page);self.app.processEvents()
            if page is self.window.blueprint:
                self.window.blueprint.canvas.fit_all();self.app.processEvents()
            overflowing=[area for area in self.window.findChildren(QScrollArea)
                         if area.isVisible() and area.widget() and area.horizontalScrollBar().maximum()>0]
            self.assertEqual(overflowing,[],self.window.pages.tabText(self.window.pages.currentIndex()))

    def test_checked_checkbox_has_a_bright_check_mark_not_only_a_color_fill(self):
        host=QWidget();layout=QHBoxLayout(host);box=QCheckBox();layout.addWidget(box)
        box.setStyleSheet(appearance_stylesheet(STYLE,'dark',1));box.setFixedSize(30,28)
        host.show();self.app.processEvents()
        box.setChecked(False);self.app.processEvents();unchecked=box.grab().toImage()
        box.setChecked(True);self.app.processEvents();checked=box.grab().toImage()
        def bright(image):
            return sum(1 for y in range(image.height()) for x in range(image.width())
                       if image.pixelColor(x,y).alpha()>0 and min(image.pixelColor(x,y).red(),
                          image.pixelColor(x,y).green(),image.pixelColor(x,y).blue())>=235)
        self.assertGreater(bright(checked)-bright(unchecked),6)
        host.close();host.deleteLater();self.app.processEvents()

    def test_successful_save_remains_visible_after_the_transient_status_clears(self):
        self.assertTrue(hasattr(self.window,'activity_label'))
        self.window.statusBar().showMessage('当前关卡已保存到工程。',5000)
        self.window.statusBar().clearMessage();self.app.processEvents()
        self.assertIn('已保存',self.window.activity_label.text())
        self.assertEqual(self.window.activity_label.property('activityState'),'success')

    def test_related_files_open_readable_level_source_before_binary_data(self):
        self.window.open_level('nand_gate');self.app.processEvents()
        self.assertIn(self.window.file_editor.current_relative,{'test.si','ui.txt','meta.txt','label.txt'})
        self.assertNotEqual(self.window.file_editor.current_relative,'circuit.data')

    def test_empty_ui_designer_explains_how_to_start(self):
        self.window.resize(1530,950);self.window.open_level('nand_gate');self.window.pages.setCurrentWidget(self.window.designer)
        self.app.processEvents()
        self.assertTrue(hasattr(self.window.designer,'selection_hint'))
        self.assertTrue(self.window.designer.selection_hint.isVisible())
        self.assertIn('选择',self.window.designer.selection_hint.text())
        self.assertIn('添加',self.window.designer.selection_hint.text())

    def test_title_bar_critical_actions_have_visible_text_labels(self):
        for button in (self.window.title_bar.compile_button,self.window.title_bar.save_all_button,
                       self.window.title_bar.export_button):
            self.assertEqual(button.toolButtonStyle(),Qt.ToolButtonTextBesideIcon)


if __name__=='__main__':
    unittest.main()
