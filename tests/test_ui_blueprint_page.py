import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.blueprint_page import BlueprintPage
from tclevel.ui.file_editor import FileEditor

class BlueprintPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.project=Project.create_blank(Path(self.tmp.name)/'p');self.ws=Workspace(self.project);self.level=self.ws.document('main')
        self.page=BlueprintPage();self.page.resize(1280,850);self.page.load_document(self.level,self.ws);self.page.show();self.app.processEvents()
    def tearDown(self):self.page.close();self.tmp.cleanup()
    def test_defaults_to_combined_function_view(self):
        self.page.enable_blueprint(confirmed=True)
        self.assertEqual(self.page.functions.count(),3)
        self.assertEqual(self.page.functions.currentData(),'')
        kinds={item.kind for item in self.page.canvas.node_items.values()}
        self.assertIn('entry_input',kinds)
        self.assertIn('entry_check',kinds)
    def test_focusing_check_output_node_switches_active_graph(self):
        self.page.enable_blueprint(confirmed=True)
        check_id=next(g.id for g in self.page.logic.blueprint.graphs.values() if g.function=='check_output')
        node_id=self.page.logic.blueprint.graphs[check_id].entry
        self.page.canvas.focus_node(node_id);self.app.processEvents()
        self.assertEqual(self.page.canvas.graph.function,'check_output')
        self.assertEqual(self.page.functions.currentData(),check_id)
        self.assertIn('entry_input',{item.kind for item in self.page.canvas.node_items.values()})
    def test_function_focus_dims_other_section_without_hiding_it(self):
        self.page.enable_blueprint(confirmed=True)
        get_graph=next(g for g in self.page.logic.blueprint.graphs.values() if g.function=='get_input')
        check_graph=next(g for g in self.page.logic.blueprint.graphs.values() if g.function=='check_output')
        self.page.functions.setCurrentIndex(self.page.functions.findData(check_graph.id));self.app.processEvents()
        self.assertIn(get_graph.entry,self.page.canvas.node_items)
        self.assertLess(self.page.canvas.node_items[get_graph.entry].opacity(),self.page.canvas.node_items[check_graph.entry].opacity())
        self.page.functions.setCurrentIndex(self.page.functions.findData(''));self.app.processEvents()
        self.assertAlmostEqual(self.page.canvas.node_items[get_graph.entry].opacity(),1)
    def test_enable_edit_properties_and_preview(self):
        self.page.enable_blueprint(confirmed=True);self.assertEqual(self.page.functions.count(),3);self.assertFalse(self.page.library.isEnabled()==False)
        nid=self.page.canvas.add_node('const',(0,300));self.page.canvas.focus_node(nid);self.app.processEvents()
        self.page.set_property(nid,'value',42);self.assertEqual(self.page.canvas.graph.nodes[nid].properties['value'],42)
        self.page.update_preview();self.assertIn('def get_input',self.page.code.toPlainText())
        self.assertTrue(self.page.code.isReadOnly());self.page.canvas.undo();self.assertEqual(self.page.canvas.graph.nodes[nid].properties['value'],0)
    def test_generated_test_remains_editable_after_legacy_blueprint_enable(self):
        self.page.enable_blueprint(confirmed=True)
        editor=FileEditor();editor.load_document(self.level);editor.open_file('test.si');self.assertFalse(editor.editor.isReadOnly())
        self.assertFalse(self.level.text_document('test.si').readonly_check is not None and self.level.text_document('test.si').readonly_check())
        editor.close()
    def test_del_in_property_keeps_selected_node(self):
        self.page.enable_blueprint(confirmed=True);nid=self.page.canvas.add_node('const',(0,0));self.page.canvas.focus_node(nid);self.app.processEvents()
        field=self.page.property_fields['value'];field.setFocus();QTest.keyClick(field,Qt.Key_Delete)
        self.assertIn(nid,self.page.canvas.graph.nodes)
    def test_stale_check_result_does_not_replace_newer_diagnostics(self):
        from tclevel.simplex import CheckResult,Diagnostic
        self.page.enable_blueprint(confirmed=True);self.page.update_preview();old=self.page.check_identity()
        self.page.check_button.setEnabled(False);self.page.canvas.add_node('const',(300,300));self.page.update_preview();self.page.check_finished(old,CheckResult('compile_error',[Diagnostic('old error')]))
        self.assertNotIn('old error',self.page.status.text())
        self.assertTrue(self.page.check_button.isEnabled())
    def test_switch_level_cancels_placement_and_keeps_unsaved_graph(self):
        self.page.enable_blueprint(confirmed=True);nid=self.page.canvas.add_node('const',(0,300));self.page.canvas.begin_placement('const')
        self.project.create_level('other','other');self.page.load_document(self.ws.document('other'),self.ws)
        self.assertIsNone(self.page.canvas.ghost);self.page.load_document(self.level,self.ws)
        self.assertIn(nid,self.page.canvas.graph.nodes)
    def test_switch_level_restores_combined_function_view(self):
        self.page.enable_blueprint(confirmed=True);self.page.functions.setCurrentIndex(self.page.functions.findData(''));self.app.processEvents()
        self.project.create_level('other','other');self.page.load_document(self.ws.document('other'),self.ws);self.page.load_document(self.level,self.ws)
        self.assertEqual(self.page.functions.currentData(),'')
        self.assertIn('entry_input',{item.kind for item in self.page.canvas.node_items.values()})
        self.assertIn('entry_check',{item.kind for item in self.page.canvas.node_items.values()})
    def test_main_window_mounts_page_and_source_modes(self):
        from tclevel.ui.workbench import MainWindow
        from tclevel.ui.logic_page import LogicPage
        window=MainWindow(settings_path=Path(self.tmp.name)/'session.json');window.load_project(self.project)
        self.assertIsInstance(window.pages.widget(4),LogicPage)
        self.assertIsNotNone(window.blueprint.logic.graph)
        self.assertFalse(window.blueprint.code.isReadOnly())
        self.assertIn('def get_input',window.blueprint.code.toPlainText())
        window.discard_on_close=True;window.close()
    def test_ui_rename_undo_preserves_unrelated_blueprint_change(self):
        from tclevel.ui.native_designer import NativeUIDesigner
        from tclevel.blueprint.model import Node
        self.level.text_document('ui.txt').set_text('[text id="old" text="Hi"]')
        self.page.enable_blueprint(confirmed=True);g=self.page.canvas.graph
        g.nodes['binding']=Node('binding','ui_text',{'binding':{'export_id':'old','kind':'text'},'text':'test'})
        g.nodes['other']=Node('other','const',{'type':'Int','value':1})
        designer=NativeUIDesigner();designer.load_document(self.level,self.ws);designer.select_widget(designer.layout_document.widgets[0].uid)
        designer.update_property('id','new',accepted=True)
        self.level.logic.history.apply('other edit',lambda:setattr(g.nodes['other'],'x',222));designer.undo()
        self.assertEqual(g.nodes['binding'].properties['binding']['export_id'],'old');self.assertEqual(g.nodes['other'].x,222)
        self.assertIn('id="old"',self.level.text_document('ui.txt').text);designer.close()
    def test_context_menu_search_creates_placement_ghost(self):
        from PySide6.QtCore import QPointF
        self.page.enable_blueprint(confirmed=True);self.page.context_menu(QPointF(100,100),None);self.app.processEvents()
        self.page.node_menu_search.setText('算术');self.app.processEvents()
        actions=[a for a in self.page.node_menu.actions() if a.isVisible() and a.text()=='算术运算']
        self.assertEqual(len(actions),1);actions[0].trigger();self.page.node_menu.close();self.app.processEvents()
        self.assertIsNotNone(self.page.canvas.ghost)
    def test_background_export_writes_current_blueprint(self):
        from tclevel.ui.workbench import MainWindow
        window=MainWindow(settings_path=Path(self.tmp.name)/'export-session.json');window.load_project(self.project)
        target=Path(self.tmp.name)/'exported'
        window.start_blueprint_export(target,allow_unchecked=True)
        for _ in range(100):
            self.app.processEvents();QTest.qWait(20)
            if not window.export_jobs:break
        self.assertTrue((target/'main/test.si').is_file(),window.statusBar().currentMessage());window.discard_on_close=True;window.close()

if __name__=='__main__':unittest.main()
