import copy
import unittest
from tclevel.blueprint.model import BlueprintDocument,Graph,Node
from tclevel.blueprint.history import BlueprintHistory
from tclevel.blueprint.references import rewrite_ui_references,ui_reference_impact
from tclevel.project import ProjectError

class BlueprintReferenceTests(unittest.TestCase):
    def setUp(self):
        self.doc=BlueprintDocument(graphs={'g':Graph('g','check_output',nodes={'n':Node('n','ui_text',{'binding':{'export_id':'old','kind':'table','row':1,'column':1}}),'other':Node('other','const',{'type':'Int','value':1})})})
    def test_rename_patch_is_reversible_and_targeted(self):
        change={'operation':'rename','export_id':'old','new_id':'new'};self.assertEqual(len(ui_reference_impact(self.doc,change)),1)
        p=rewrite_ui_references(self.doc,change);p.apply();self.doc.graphs['g'].nodes['other'].properties['value']=3;p.undo()
        self.assertEqual(self.doc.graphs['g'].nodes['n'].properties['binding']['export_id'],'old')
        self.assertEqual(self.doc.graphs['g'].nodes['other'].properties['value'],3);p.redo()
        self.assertEqual(self.doc.graphs['g'].nodes['n'].properties['binding']['export_id'],'new')
    def test_conflicting_binding_not_overwritten(self):
        p=rewrite_ui_references(self.doc,{'operation':'rename','export_id':'old','new_id':'new'});p.apply()
        self.doc.graphs['g'].nodes['n'].properties['binding']['export_id']='user_changed'
        with self.assertRaises(ProjectError):p.undo()
    def test_rows_shift_and_deleted_cell_unresolved(self):
        p=rewrite_ui_references(self.doc,{'operation':'rows','export_id':'old','axis':'row','index':0,'delta':-1});p.apply()
        binding=self.doc.graphs['g'].nodes['n'].properties['binding'];self.assertEqual(binding['row'],0)
        p.undo();p=rewrite_ui_references(self.doc,{'operation':'rows','export_id':'old','axis':'column','index':1,'delta':-1});p.apply()
        self.assertTrue(self.doc.graphs['g'].nodes['n'].properties['binding']['unresolved'])
    def test_history_snapshots_keep_reference_change_when_undoing_other_edit(self):
        history=BlueprintHistory(self.doc);p=rewrite_ui_references(self.doc,{'operation':'rename','export_id':'old','new_id':'new'},history)
        p.apply();history.apply('value',lambda:setattr(self.doc.graphs['g'].nodes['other'],'x',100));p.undo();history.undo()
        self.assertEqual(self.doc.graphs['g'].nodes['n'].properties['binding']['export_id'],'old')

if __name__=='__main__':unittest.main()
