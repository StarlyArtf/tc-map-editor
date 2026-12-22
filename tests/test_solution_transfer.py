import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.properties import LevelProperties
from tclevel.metadata import MetaDocument,ParseError
from tclevel.exporting import export_campaign,rename_level,delete_level,reference_impact

class SolutionTransferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.project=Project.create_blank(self.root/'project')
        self.project.create_level('lesson','Lesson');self.project.create_level('later','Later')
        for name in ('lesson','later'):
            meta=MetaDocument.parse(self.project.read_file(name,'meta.txt').decode());meta.set('no_controls',True)
            self.project.write_file(name,'meta.txt',meta.render().encode())
        self.workspace=Workspace(self.project);self.doc=self.workspace.document('lesson')
        self.panel=LevelProperties();self.panel.load_document(self.doc,self.workspace);self.addCleanup(self.panel.close)
    def test_form_sets_multiple_targets_and_foundry_name_and_exports(self):
        tools=self.panel.solution_transfer
        for i in range(tools.targets.count()):
            row=tools.targets.item(i)
            if row.data(Qt.UserRole) in {'later','not_gate'}:row.setCheckState(Qt.Checked)
        tools.foundry.setFocus();QTest.keyClicks(tools.foundry,'MyCPU/ALU')
        self.assertEqual(set(self.doc.metadata.get('copy_solution_to_level')),{'later','not_gate'})
        self.assertEqual(self.doc.metadata.get('copy_solution_to_foundry'),'MyCPU/ALU')
        self.doc.save();target=export_campaign(self.project,self.root/'export')
        meta=MetaDocument.parse((target/'lesson/meta.txt').read_text())
        self.assertEqual(meta.get('copy_solution_to_foundry'),'MyCPU/ALU')
    def test_missing_targets_preserved_and_opening_is_not_an_edit(self):
        self.doc.set_metadata('copy_solution_to_level',['missing','later']);self.doc.save()
        self.panel.load_document(self.doc,self.workspace)
        self.assertFalse(self.doc.dirty)
        targets=self.panel.solution_transfer.targets
        self.assertTrue(any(targets.item(i).data(Qt.UserRole)=='missing' and targets.item(i).checkState()==Qt.Checked for i in range(targets.count())))
    def test_rename_and_delete_update_copy_targets_only(self):
        self.doc.set_metadata('copy_solution_to_level',['later','not_gate'])
        self.doc.set_metadata('copy_solution_to_foundry','later/ALU');self.doc.save()
        self.assertTrue(any(item.get('field')=='copy_solution_to_level' for item in reference_impact(self.project,'later')))
        rename_level(self.project,'later','renamed',confirmed=True)
        meta=MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode())
        self.assertEqual(meta.get('copy_solution_to_level'),['renamed','not_gate'])
        self.assertEqual(meta.get('copy_solution_to_foundry'),'later/ALU')
        delete_level(self.project,'renamed',confirmed=True)
        self.assertEqual(MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode()).get('copy_solution_to_level'),['not_gate'])
    def test_invalid_transfer_types_rejected(self):
        for text in ('copy_solution_to_level = "later"','copy_solution_to_level = [1]','copy_solution_to_foundry = ["x"]'):
            with self.assertRaises(ParseError):MetaDocument.parse(text).validate_fields()
    def test_clear_foundry_name_removes_setting_and_undo_restores_it(self):
        self.doc.set_metadata('copy_solution_to_foundry','CPU/ALU');self.panel.refresh_form()
        self.panel.solution_transfer.foundry.selectAll();QTest.keyClick(self.panel.solution_transfer.foundry,Qt.Key_Backspace)
        self.assertIsNone(self.doc.metadata.get('copy_solution_to_foundry'))
        self.panel.undo();self.assertEqual(self.panel.solution_transfer.foundry.text(),'CPU/ALU')
    def test_switch_document_does_not_copy_settings_to_other_level(self):
        self.doc.set_metadata('copy_solution_to_level',['later']);self.doc.set_metadata('copy_solution_to_foundry','CPU/ALU');self.doc.save()
        other=self.workspace.document('later');self.panel.load_document(other,self.workspace)
        self.assertFalse(other.dirty);self.assertEqual(self.panel.solution_transfer.foundry.text(),'')
        self.panel.load_document(None);self.assertEqual(self.panel.solution_transfer.targets.count(),0)
