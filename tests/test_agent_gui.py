import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
import unittest
from pathlib import Path
from PySide6.QtWidgets import QApplication
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow
from tclevel.agent.gui import install

class AgentGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_gui_and_agent_share_state_and_undo(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);source=root/'source';(source/'main').mkdir(parents=True)
            (source/'main/meta.txt').write_text('kind = misc\ntitle = "Original"\n',encoding='utf-8')
            project=Project.create(source,root/'project');window=MainWindow();window.load_project(project)
            bridge=install(window,root/'session.json')
            try:
                result=bridge.call('level.read',{'level_id':'main'})
                bridge.call('level.update',{'level_id':'main','patch':{'title':'From agent'},'expected_revision':result['revision']})
                self.assertEqual(window.current_document.title,'From agent')
                self.assertIn('From agent',window.properties.source_editor.toPlainText())
                result=bridge.call('level.read',{'level_id':'main'})
                bridge.call('level.undo',{'level_id':'main','expected_revision':result['revision']})
                self.assertEqual(window.current_document.title,'Original')
            finally:
                window.problem_update_timer.stop();window.model.documents.clear();bridge.close();window.deleteLater();self.app.processEvents()
