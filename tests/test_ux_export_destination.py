import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow,QMessageBox


class ExportDestinationUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.project=Project.create_blank(self.root/'project')
        self.window=MainWindow(settings_path=self.root/'session.json');self.window.load_project(self.project)
        self.destination=self.root/'chosen/campaign';self.destination.mkdir(parents=True)
        (self.destination/'keep.txt').write_bytes(b'keep this')
        self.window.export_serial=1
        self.token=(1,str(self.project.manifest),str(self.destination))
        self.plan=SimpleNamespace(overrides={},checked=True,assert_current=Mock())

    def tearDown(self):
        self.window.discard_on_close=True;self.window.close();self.window.deleteLater();self.app.processEvents();self.tmp.cleanup()

    def test_selecting_parent_adds_campaign_once(self):
        with patch('tclevel.ui.workbench.QFileDialog.getExistingDirectory',return_value=str(self.destination.parent)),patch.object(self.window,'start_blueprint_export') as start:
            self.window.export()
        self.assertEqual(Path(start.call_args.args[0]),self.destination)
        with patch('tclevel.ui.workbench.QFileDialog.getExistingDirectory',return_value=str(self.destination)),patch.object(self.window,'start_blueprint_export') as start:
            self.window.export()
        self.assertEqual(Path(start.call_args.args[0]),self.destination)

    def test_yes_clears_only_campaign_and_exports(self):
        outside=self.destination.parent/'outside.txt';outside.write_bytes(b'outside')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes) as question:
            self.window.export_prepared(self.token,self.plan,None)
        self.assertFalse((self.destination/'keep.txt').exists())
        self.assertTrue((self.destination/'main/meta.txt').is_file())
        self.assertEqual(outside.read_bytes(),b'outside')
        self.assertIn(str(self.destination),question.call_args.args[2])
        self.assertEqual(question.call_args.args[-1],QMessageBox.No)

    def test_parent_selection_exports_under_campaign_without_touching_siblings(self):
        selected=self.root/'fresh';selected.mkdir();(selected/'parent.txt').write_bytes(b'parent')
        def finish(path):
            self.window.export_prepared((1,str(self.project.manifest),str(path)),self.plan,None)
        with patch('tclevel.ui.workbench.QFileDialog.getExistingDirectory',return_value=str(selected)),patch.object(self.window,'start_blueprint_export',side_effect=finish),patch.object(QMessageBox,'question') as question:
            self.window.export()
        question.assert_not_called();self.assertEqual((selected/'parent.txt').read_bytes(),b'parent')
        self.assertTrue((selected/'campaign/main/meta.txt').is_file())
        self.assertFalse((selected/'main').exists())

    def test_no_keeps_existing_content_and_continues_export(self):
        with patch.object(QMessageBox,'question',return_value=QMessageBox.No):self.window.export_prepared(self.token,self.plan,None)
        self.assertEqual((self.destination/'keep.txt').read_bytes(),b'keep this')
        self.assertTrue((self.destination/'sandbox/test.si').is_file())
        self.assertIn('已导出',self.window.statusBar().currentMessage())

    def test_cancel_leaves_target_unchanged(self):
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Cancel):self.window.export_prepared(self.token,self.plan,None)
        self.assertEqual([path.name for path in self.destination.iterdir()],['keep.txt'])
        self.assertIn('取消',self.window.statusBar().currentMessage())

    def test_project_change_during_confirmation_prevents_publishing(self):
        other=Project.create_blank(self.root/'other')
        def switch(*args):self.window.load_project(other);return QMessageBox.Yes
        with patch.object(QMessageBox,'question',side_effect=switch):self.window.export_prepared(self.token,self.plan,None)
        self.assertEqual([path.name for path in self.destination.iterdir()],['keep.txt'])
        self.assertIn('切换',self.window.statusBar().currentMessage())

    def test_project_switch_during_staging_does_not_even_ask_to_clear(self):
        import shutil
        other=Project.create_blank(self.root/'other');original=shutil.copytree
        def switch_after_copy(source,destination,*args,**kwargs):
            result=original(source,destination,*args,**kwargs)
            if Path(source)==self.project.campaign:self.window.load_project(other)
            return result
        with patch('tclevel.exporting.shutil.copytree',side_effect=switch_after_copy),patch.object(QMessageBox,'question',return_value=QMessageBox.Yes) as question:
            self.window.export_prepared(self.token,self.plan,None)
        question.assert_not_called();self.assertEqual([path.name for path in self.destination.iterdir()],['keep.txt'])

    def test_edits_after_confirmation_invalidate_the_real_export_snapshot(self):
        from tclevel.blueprint.export import capture_export_snapshot,BlueprintExportPlan
        snapshot=capture_export_snapshot(self.window.model)
        plan=BlueprintExportPlan(snapshot.files,[],True,snapshot.fingerprint)
        def edit(*args):
            self.window.current_document.text_document('late.txt').set_text('late source edit')
            return QMessageBox.Yes
        with patch.object(QMessageBox,'question',side_effect=edit):self.window.export_prepared(self.token,plan,None)
        self.assertEqual([path.name for path in self.destination.iterdir()],['keep.txt'])
        self.assertIn('变化',self.window.statusBar().currentMessage())

    def test_caption_close_cancels_with_shared_dialog(self):
        self.window.show();self.app.processEvents();captured=[]
        def close():
            dialog=self.app.activeModalWidget();captured.append(hasattr(dialog,'title_bar'))
            dialog.title_bar.close_button.click()
        QTimer.singleShot(50,close)
        self.window.export_prepared(self.token,self.plan,None)
        self.assertEqual(captured,[True]);self.assertEqual([path.name for path in self.destination.iterdir()],['keep.txt'])
