"""Avoid expensive work that cannot affect the visible editor or saved data."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.logic_graph import load_graph_document
from tclevel.ui.workbench import MainWindow

SOURCE='var value = 1\ndef get_input(cycle: Int) Input { return Input {} }\ndef check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n'

class HiddenBlueprintPerformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.project=Project.create_blank(self.root/'project')
        self.project.write_file('introduction','test.si',SOURCE.encode())
        self.window=MainWindow(settings_path=self.root/'session.json')
        self.window.load_project(self.project);self.window.show();self.app.processEvents()
    def tearDown(self):
        self.window.discard_on_close=True;self.window.close();self.window.deleteLater()
        self.app.processEvents();self.tmp.cleanup()
    def test_hidden_blueprint_keeps_model_without_constructing_inline_widgets(self):
        self.window.open_level('introduction');page=self.window.blueprint
        self.assertIs(page.logic,self.window.current_document.unified_logic)
        self.assertTrue(page.canvas.node_items)
        self.assertFalse(any(item.inline_proxies for item in page.canvas.node_items.values()))
    def test_entering_blueprint_builds_controls_and_edits_the_current_level(self):
        self.window.open_level('introduction');self.window.pages.setCurrentIndex(4)
        self.app.processEvents();page=self.window.blueprint
        number=next(item for item in page.canvas.node_items.values() if item.node.kind=='number')
        editor=number.inline_editors['value'];editor.setText('7');editor.editingFinished.emit()
        self.app.processEvents()
        self.assertIn('= 7',page.logic.source_text)
        self.assertNotIn('= 7',self.window.model.document('main').text_document('test.si').text)
        self.window.pages.setCurrentIndex(1);self.window.open_level('main')
        self.assertFalse(any(item.inline_proxies for item in page.canvas.node_items.values()))

class LogicCachePerformanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.project=Project.create_blank(Path(self.tmp.name)/'project')
        self.project.write_file('main','test.si',SOURCE.encode())
        self.level=Workspace(self.project).document('main');self.logic=self.level.unified_logic
    def test_repeated_save_does_not_reserialize_unchanged_graph(self):
        self.level.save();path=self.logic.store.path('main');before=path.read_bytes()
        with patch.object(self.logic.graph,'dump_bytes',wraps=self.logic.graph.dump_bytes) as dump:
            self.level.save();self.assertEqual(dump.call_count,0)
        self.assertEqual(path.read_bytes(),before)
    def test_reopened_valid_cache_is_not_reserialized_on_save(self):
        self.level.save();reopened=Workspace(self.project).document('main');logic=reopened.unified_logic
        with patch.object(logic.graph,'dump_bytes',wraps=logic.graph.dump_bytes) as dump:
            reopened.save();self.assertEqual(dump.call_count,0)
    def test_layout_and_source_changes_still_save_after_a_cached_save(self):
        self.level.save();node=next(n for n in self.logic.graph.all_nodes().values() if n.kind=='number')
        node.x+=123;self.logic.mark_layout_changed();self.level.save()
        saved=load_graph_document(self.logic.store.path('main').read_bytes())
        self.assertEqual(saved.all_nodes()[node.id].x,node.x)
        self.level.text_document('test.si').set_text(SOURCE.replace('value = 1','value = 9'))
        self.level.save();reopened=Workspace(self.project).document('main').unified_logic
        self.assertIn('value = 9',reopened.source_text)
        self.assertTrue(any(n.kind=='number' and n.fields['value']=='9' for n in reopened.graph.all_nodes().values()))
    def test_failed_cache_write_is_retried(self):
        with patch.object(self.logic.store,'save',side_effect=OSError('disk unavailable')):
            with self.assertRaises(OSError):self.level.save()
        self.level.save();self.assertTrue(self.logic.store.path('main').is_file())
