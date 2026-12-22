"""Whole initial circuits can move between levels without losing edit history."""
import copy
import tempfile
import unittest
from pathlib import Path

from tclevel.codec import Component,Wire,encode_circuit,decode_circuit
from tclevel.project import Project
from tclevel.workspace import Workspace


class CircuitTransferTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.project=Project.create_blank(Path(self.tmp.name)/'project')
        self.project.create_level('source','Source');self.project.create_level('target','Target')
        self.workspace=Workspace(self.project)
        self.source=self.workspace.document('source');self.target=self.workspace.document('target')
        self.source.circuit.data.components=[
            Component(kind=30,permanent_id=11,user_label='input',word_size=32,is_immutable=True),
            Component(kind=118,permanent_id=12,x=8,settings=[1,2,3],buffer_size=256,selected_programs=[('program','main.asm')]),
            Component(kind=2,permanent_id=13,x=20),
        ]
        self.source.circuit.data.wires=[Wire(color=2,comment='bus',points=[(1,0),(8,0)])]
        self.target.circuit.add(2,50,50)

    def plan(self,source='source',target='target'):
        import importlib.util
        self.assertIsNotNone(importlib.util.find_spec('tclevel.circuit_transfer'),'关卡之间需要完整电路复制入口')
        from tclevel.circuit_transfer import CircuitTransferPlan
        return CircuitTransferPlan(self.workspace,source,target)

    def test_copy_uses_unsaved_full_circuit_and_is_one_undoable_edit(self):
        source_before=copy.deepcopy(self.source.circuit.data.signature())
        target_before=copy.deepcopy(self.target.circuit.data.signature())
        metadata=self.target.text_document('meta.txt').bytes()
        disk=self.project.read_file('target','circuit.data')
        history=len(self.target.circuit.history)
        plan=self.plan();self.assertEqual(plan.source_counts,(3,1));plan.apply()
        self.assertEqual(self.target.circuit.data.signature(),source_before)
        self.assertEqual(len(self.target.circuit.history),history+1)
        self.assertEqual(self.project.read_file('target','circuit.data'),disk)
        self.assertEqual(self.target.text_document('meta.txt').bytes(),metadata)
        self.assertTrue(self.target.dirty)
        self.target.circuit.undo();self.assertEqual(self.target.circuit.data.signature(),target_before)
        self.target.circuit.redo();self.assertEqual(self.target.circuit.data.signature(),source_before)
        self.target.circuit.data.components[1].settings.append(4)
        self.assertEqual(self.source.circuit.data.signature(),source_before)

    def test_save_roundtrip_retains_fixed_and_editable_devices_and_wires(self):
        self.plan().apply();self.workspace.save_all()
        restored=decode_circuit(self.project.read_file('target','circuit.data'))
        self.assertEqual(restored.components,self.source.circuit.data.components)
        self.assertEqual(restored.wires,self.source.circuit.data.wires)
        self.assertFalse(self.target.dirty)

    def test_preview_cancel_leaves_both_levels_and_history_unchanged(self):
        before=copy.deepcopy(self.target.circuit.data.signature());history=len(self.target.circuit.history)
        self.plan()
        self.assertEqual(self.target.circuit.data.signature(),before)
        self.assertEqual(len(self.target.circuit.history),history)

    def test_stale_source_or_target_cannot_replace_newer_edits(self):
        for changed in (self.source,self.target):
            with self.subTest(level=changed.id):
                plan=self.plan();changed.circuit.add(2,60,60)
                before=copy.deepcopy(self.target.circuit.data.signature())
                with self.assertRaisesRegex(ValueError,'变化|修改'):plan.apply()
                self.assertEqual(self.target.circuit.data.signature(),before)

    def test_external_target_changes_are_preserved(self):
        plan=self.plan();path=self.project.file_path('target','circuit.data');path.write_bytes(b'external')
        before=copy.deepcopy(self.target.circuit.data.signature())
        with self.assertRaisesRegex(ValueError,'外部'):plan.apply()
        self.assertEqual(path.read_bytes(),b'external');self.assertEqual(self.target.circuit.data.signature(),before)

    def test_same_level_and_unreadable_circuits_are_rejected(self):
        with self.assertRaisesRegex(ValueError,'同一'):self.plan('source','source')
        self.target.circuit=None;self.target.circuit_error='unknown format'
        with self.assertRaisesRegex(ValueError,'unknown format'):self.plan()

    def test_import_empty_board_can_be_undone(self):
        self.source.circuit.data.components=[];self.source.circuit.data.wires=[]
        plan=self.plan();plan.apply();self.assertEqual(self.target.circuit.data.components,[])
        self.target.circuit.undo();self.assertEqual(len(self.target.circuit.data.components),1)

    def test_identical_copy_does_not_create_a_history_entry(self):
        self.plan().apply();history=len(self.target.circuit.history)
        self.plan().apply();self.assertEqual(len(self.target.circuit.history),history)


if __name__=='__main__':unittest.main()
