import copy,os,tempfile,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from tclevel.circuit import CircuitDocument
from tclevel.codec import decode_circuit,encode_circuit
from tclevel.metadata import MetaDocument
from tclevel.project import Project,ProjectError
from tclevel.workspace import Workspace
from tclevel.exporting import export_campaign
from tclevel.blueprint.export import prepare_blueprint_export


class AutomaticFoundryPortTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.project=Project.create_blank(self.root/'project')
        self.project.create_level('lesson','Lesson')
        meta=MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode());meta.set('no_controls',True)
        self.project.write_file('lesson','meta.txt',meta.render().encode())
        board=CircuitDocument();a=board.add(61,0,0,word_size=1,user_label='step',is_immutable=True)
        b=board.add(69,20,0,word_size=2,user_label='state',is_immutable=True)
        # A real board need not connect these different-width ports to one another.
        board.add_wire([(3,0),(7,0)]);board.add_wire([(13,0),(17,0)])
        self.initial=encode_circuit(board.data);self.project.write_file('lesson','circuit.data',self.initial)
        self.workspace=Workspace(self.project);self.doc=self.workspace.document('lesson')

    def assert_converted(self,board):
        self.assertEqual([(c.kind,c.user_label,c.word_size) for c in board.components],[(106,'step',1),(58,'state',2)])
        original=decode_circuit(self.initial);self.assertEqual(board.wires,original.wires)
        for old,new in zip(original.components,board.components):
            a=self.doc.circuit.catalog.pins(old)[0];b=self.doc.circuit.catalog.pins(new)[0]
            self.assertEqual((a.x,a.y),(b.x,b.y));self.assertEqual(old.permanent_id,new.permanent_id)

    def test_save_automatically_configures_existing_ports(self):
        self.doc.set_metadata('copy_solution_to_foundry','FSM/Cycle');self.doc.save()
        self.assert_converted(decode_circuit(self.project.read_file('lesson','circuit.data')))
        self.assertFalse(self.doc.dirty)

    def test_new_ports_follow_foundry_metadata_without_per_port_configuration(self):
        self.doc.set_metadata('copy_solution_to_foundry','FSM/Cycle')
        new=[self.doc.circuit.add(kind,30,30) for kind in (60,61,68,69)]
        self.assertEqual([(c.kind,c.word_size) for c in new],[(106,1),(106,8),(58,1),(58,8)])

    def test_raw_metadata_edit_is_honored_on_save(self):
        meta=MetaDocument.parse(self.doc.text_document('meta.txt').text);meta.set('copy_solution_to_foundry','FSM/Cycle')
        self.doc.text_document('meta.txt').set_text(meta.render());self.doc.save()
        self.assert_converted(decode_circuit(self.project.read_file('lesson','circuit.data')))

    def test_opening_legacy_configured_level_does_not_write_or_dirty_it(self):
        meta=MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode());meta.set('copy_solution_to_foundry','FSM/Cycle')
        self.project.write_file('lesson','meta.txt',meta.render().encode())
        doc=Workspace(self.project).document('lesson')
        self.assertFalse(doc.dirty);self.assertEqual(self.project.read_file('lesson','circuit.data'),self.initial)
        doc.save();self.assert_converted(decode_circuit(self.project.read_file('lesson','circuit.data')))

    def test_ordinary_levels_remain_byte_identical(self):
        self.doc.save();self.assertEqual(self.project.read_file('lesson','circuit.data'),self.initial)
        self.assertEqual(self.doc.circuit.add(61,40,40).kind,61)

    def test_invalid_port_cannot_leave_a_partial_automatic_conversion(self):
        self.doc.circuit.data.components[-1].word_size=0
        before=copy.deepcopy(self.doc.circuit.data)
        self.doc.set_metadata('copy_solution_to_foundry','FSM/Cycle')
        with self.assertRaises(ValueError):self.doc.save()
        self.assertEqual(self.doc.circuit.data.signature(),before.signature())
        self.assertEqual(self.project.read_file('lesson','circuit.data'),self.initial)

    def test_clearing_foundry_name_restores_ordinary_ports_and_wire_anchors(self):
        self.doc.set_metadata('copy_solution_to_foundry','FSM/Cycle');self.doc.save()
        before=copy.deepcopy(self.doc.circuit.data)
        self.doc.set_metadata('copy_solution_to_foundry','');self.doc.save()
        restored=decode_circuit(self.project.read_file('lesson','circuit.data'))
        self.assertEqual([(c.kind,c.word_size,c.user_label) for c in restored.components],[(60,1,'step'),(69,2,'state')])
        self.assertEqual(restored.wires,before.wires)
        for old,new in zip(before.components,restored.components):
            a=self.doc.circuit.catalog.pins(old)[0];b=self.doc.circuit.catalog.pins(new)[0]
            self.assertEqual((a.x,a.y,a.direction),(b.x,b.y,b.direction))
            for name in ('permanent_id','rotation','settings','is_immutable'):
                self.assertEqual(getattr(old,name),getattr(new,name))
        self.assertEqual(self.doc.circuit.add(61,40,40).kind,61)

    def test_reopened_level_restores_ports_when_foundry_name_is_removed_in_source(self):
        self.doc.set_metadata('copy_solution_to_foundry','FSM/Cycle');self.doc.save()
        meta=MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode());meta.set('copy_solution_to_foundry','')
        self.project.write_file('lesson','meta.txt',meta.render().encode())
        doc=Workspace(self.project).document('lesson')
        self.assertFalse(doc.dirty)
        doc.save()
        self.assertEqual([c.kind for c in doc.circuit.data.components],[60,69])

    def test_export_with_pending_cleared_name_restores_ports_without_mutating_source(self):
        self.doc.set_metadata('copy_solution_to_foundry','FSM/Cycle');self.doc.save()
        source=self.project.read_file('lesson','circuit.data')
        meta=MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode());meta.set('copy_solution_to_foundry','')
        target=export_campaign(self.project,self.root/'ordinary',overrides={('lesson','meta.txt'):meta.render().encode()})
        exported=decode_circuit((target/'lesson/circuit.data').read_bytes())
        self.assertEqual([c.kind for c in exported.components],[60,69])
        self.assertEqual(exported.wires,self.doc.circuit.data.wires)
        self.assertEqual(self.project.read_file('lesson','circuit.data'),source)

    def test_blueprint_export_with_cleared_name_contains_ordinary_ports(self):
        self.doc.set_metadata('copy_solution_to_foundry','FSM/Cycle');self.doc.save()
        before=encode_circuit(self.doc.circuit.data)
        self.doc.set_metadata('copy_solution_to_foundry','')
        plan=prepare_blueprint_export(self.workspace,None,allow_unchecked=True)
        self.assertEqual([c.kind for c in decode_circuit(plan.overrides['lesson','circuit.data']).components],[60,69])
        plan.assert_current(self.workspace)
        self.assertEqual(encode_circuit(self.doc.circuit.data),before)

    def test_restoration_cannot_overwrite_an_external_circuit_edit(self):
        self.doc.set_metadata('copy_solution_to_foundry','FSM/Cycle');self.doc.save()
        external=CircuitDocument(decode_circuit(self.project.read_file('lesson','circuit.data')));external.add(4,40,40)
        changed=encode_circuit(external.data);self.project.write_file('lesson','circuit.data',changed)
        self.doc.set_metadata('copy_solution_to_foundry','')
        with self.assertRaises(ProjectError):self.doc.save()
        self.assertEqual(self.project.read_file('lesson','circuit.data'),changed)
        self.assertEqual(MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode()).get('copy_solution_to_foundry'),'FSM/Cycle')

    def test_repeated_toggles_preserve_ordinary_board_at_every_rotation(self):
        board=CircuitDocument()
        for rotation in range(4):
            for index,kind in enumerate((60,61,68,69)):
                c=board.add(kind,index*20,rotation*20,rotation=rotation,
                    word_size=1 if kind in {60,68} else 32,user_label=str(kind),settings=[7],is_immutable=True)
                p=board.catalog.pins(c)[0];board.add_wire([(p.x,p.y),(p.x+5,p.y)])
        initial=copy.deepcopy(board.data.signature())
        for _ in range(3):
            board.port_conversion_enabled=True;self.assertTrue(board.normalize_foundry_ports())
            board.port_conversion_enabled=False;self.assertTrue(board.normalize_foundry_ports())
            self.assertEqual(board.data.signature(),initial)
            history=len(board.history);self.assertFalse(board.normalize_foundry_ports())
            self.assertEqual(len(board.history),history)

    def test_invalid_restoration_cannot_leave_a_partial_edit(self):
        self.doc.set_metadata('copy_solution_to_foundry','FSM/Cycle');self.doc.save()
        self.doc.circuit.data.components[-1].word_size=0
        before=copy.deepcopy(self.doc.circuit.data.signature())
        self.doc.set_metadata('copy_solution_to_foundry','')
        with self.assertRaises(ValueError):self.doc.save()
        self.assertEqual(self.doc.circuit.data.signature(),before)

    def test_automatic_conversion_cannot_overwrite_an_external_circuit_edit(self):
        external=CircuitDocument(decode_circuit(self.initial));external.add(4,40,40)
        changed=encode_circuit(external.data);self.project.write_file('lesson','circuit.data',changed)
        self.doc.set_metadata('copy_solution_to_foundry','FSM/Cycle')
        with self.assertRaises(ProjectError):self.doc.save()
        self.assertEqual(self.project.read_file('lesson','circuit.data'),changed)
        self.assertIsNone(MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode()).get('copy_solution_to_foundry'))

    def test_save_all_preflights_new_conversion_writes_before_saving_any_level(self):
        self.project.create_level('second','Second');self.project.write_file('second','circuit.data',self.initial)
        second=self.workspace.document('second')
        for doc in (self.doc,second):doc.set_metadata('copy_solution_to_foundry','FSM/'+doc.id)
        external=CircuitDocument(decode_circuit(self.initial));external.add(4,40,40)
        self.project.write_file('second','circuit.data',encode_circuit(external.data))
        with self.assertRaises(ProjectError):self.workspace.save_all()
        self.assertEqual(self.project.read_file('lesson','circuit.data'),self.initial)

    def test_export_uses_pending_metadata_and_preserves_source_project(self):
        meta=MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode());meta.set('copy_solution_to_foundry','FSM/Cycle')
        target=export_campaign(self.project,self.root/'out',overrides={('lesson','meta.txt'):meta.render().encode()})
        self.assert_converted(decode_circuit((target/'lesson/circuit.data').read_bytes()))
        self.assertEqual(self.project.read_file('lesson','circuit.data'),self.initial)

    def test_blueprint_export_plan_contains_automatically_converted_ports_without_dirtying_source(self):
        self.doc.set_metadata('copy_solution_to_foundry','FSM/Cycle')
        plan=prepare_blueprint_export(self.workspace,None,allow_unchecked=True)
        self.assert_converted(decode_circuit(plan.overrides['lesson','circuit.data']))
        plan.assert_current(self.workspace)
        self.assertEqual(encode_circuit(self.doc.circuit.data),self.initial)

    def test_multi_pin_ports_get_actionable_error_instead_of_silent_rewiring(self):
        board=CircuitDocument();board.add(63,0,0,user_label='multi_input')
        self.project.write_file('lesson','circuit.data',encode_circuit(board.data))
        meta=MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode());meta.set('copy_solution_to_foundry','FSM/Cycle')
        with self.assertRaisesRegex(ProjectError,'multi_input'):
            export_campaign(self.project,self.root/'out',overrides={('lesson','meta.txt'):meta.render().encode()})


if __name__=='__main__':unittest.main()
