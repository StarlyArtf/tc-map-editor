import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication,QDialog

from tclevel.project import Project
from tclevel.ui.workbench import MainWindow


class StartPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.windows=[]

    def tearDown(self):
        for window in self.windows:
            window.discard_on_close=True;window.close();window.deleteLater()
        self.app.processEvents();self.temp.cleanup()

    def window(self,settings_name='session.json'):
        window=MainWindow(settings_path=self.root/settings_name);self.windows.append(window)
        window.show();self.app.processEvents();return window

    def test_main_window_opens_on_an_embedded_start_page(self):
        window=self.window()
        self.assertTrue(hasattr(window,'start_page'))
        self.assertIs(window.main_stack.currentWidget(),window.start_page)
        self.assertTrue(window.start_page.isVisible())
        self.assertTrue(window.start_page.new_button.isVisible())
        self.assertTrue(window.start_page.open_button.isVisible())
        self.assertEqual(window.project_title.text(),'未打开工程')
        for action in (window.compile_action,window.save_action,window.save_all_action,window.export_action,window.undo_action,window.redo_action):
            self.assertFalse(action.isEnabled())
        self.assertNotIn('窗口较窄',window.statusBar().currentMessage())

    def test_start_page_new_button_enters_the_creation_dialog_flow(self):
        window=self.window();parents=[]
        class Dialog:
            def __init__(self,parent=None):parents.append(parent)
            def exec(self):return QDialog.Rejected
        with patch('tclevel.ui.workbench.ProjectWizard',Dialog):
            window.start_page.new_button.click();self.app.processEvents()
        self.assertEqual(parents,[window])

    def test_start_page_open_button_loads_project_and_leaves_the_start_page(self):
        project=Project.create_blank(self.root/'existing')
        window=self.window()
        with patch('tclevel.ui.workbench.QFileDialog.getOpenFileName',return_value=(str(project.manifest),'')):
            window.start_page.open_button.click();self.app.processEvents()
        self.assertIsNotNone(window.project)
        self.assertEqual(Path(window.project.manifest),project.manifest.resolve())
        self.assertIs(window.main_stack.currentWidget(),window.splitter)
        self.assertFalse(window.start_page.isVisible())

    def test_opened_project_is_remembered_and_can_be_reopened_from_a_fresh_start_page(self):
        project=Project.create_blank(self.root/'remembered')
        first=self.window('first-session.json');first.load_project(project);self.app.processEvents()
        self.assertTrue(hasattr(first,'recent_projects_file'))
        self.assertTrue(first.recent_projects_file.is_file())
        second=self.window('second-session.json')
        self.assertEqual(len(second.start_page.recent_buttons),1)
        button=second.start_page.recent_buttons[0]
        self.assertTrue(button.isEnabled())
        button.click();self.app.processEvents()
        self.assertIsNotNone(second.project)
        self.assertEqual(Path(second.project.manifest),project.manifest.resolve())
        self.assertIs(second.main_stack.currentWidget(),second.splitter)


if __name__=='__main__':
    unittest.main()
