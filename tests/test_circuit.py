import unittest
import tempfile
from pathlib import Path
from tclevel.catalog import ComponentCatalog,discover_component_sprites
from tclevel.circuit import CircuitDocument,CircuitError
from tclevel.codec import CircuitData,Component,Wire,decode_circuit,encode_circuit


class CircuitTests(unittest.TestCase):
    def setUp(self):self.catalog=ComponentCatalog();self.doc=CircuitDocument(CircuitData(),self.catalog)

    def test_catalog_contains_vanilla_developer_pins_and_rotation(self):
        self.assertGreaterEqual(len(self.catalog.all()),100)
        node=Component(kind=59,x=20,y=30,rotation=3,permanent_id=4)
        pins=self.catalog.pins(node)
        self.assertEqual([(p.direction,p.x,p.y) for p in pins],[('in',20,34),('out',20,26)])
        self.assertTrue(self.catalog.get(59).developer)
        self.assertTrue(self.catalog.get(60).developer)
        self.assertIsNone(self.catalog.get(60000))

    def test_component_sprite_directory_is_discovered_from_game_asset_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'game/campaign';source.mkdir(parents=True)
            sprites=root/'game/asset/component_sprites';sprites.mkdir(parents=True)
            (sprites/'com_and_bit.png').write_bytes(b'png')
            self.assertEqual(discover_component_sprites(source,root/'game'),sprites.resolve())

    def test_vanilla_pin_offsets_remain_exact_after_quarter_turns(self):
        cases=[
            (4,0,[('in',9,19),('in',9,21),('out',12,20)]),
            (4,1,[('in',11,19),('in',9,19),('out',10,22)]),
            (30,0,[('in',9,19),('in',9,21),('in',10,18),('out',12,20),('out',11,22)]),
        ]
        for kind,rotation,expected in cases:
            node=Component(kind=kind,x=10,y=20,rotation=rotation,permanent_id=7)
            actual=[(pin.direction,pin.x,pin.y) for pin in self.catalog.pins(node)]
            self.assertEqual(actual,expected)

    def test_add_move_rotate_preserves_identity_and_wire_connection_and_undo(self):
        a=self.doc.add(2,0,0);b=self.doc.add(4,10,0)
        self.assertNotEqual(a.permanent_id,b.permanent_id)
        self.doc.connect((a.permanent_id,'out',0),(b.permanent_id,'in',0))
        self.doc.move([b.permanent_id],2,3)
        pin=self.doc.pin(b.permanent_id,'in',0)
        self.assertEqual(self.doc.data.wires[0].points[-1],(pin.x,pin.y))
        self.doc.rotate([b.permanent_id])
        pin=self.doc.pin(b.permanent_id,'in',0)
        self.assertEqual(self.doc.data.wires[0].points[-1],(pin.x,pin.y))
        self.doc.undo();self.assertEqual(self.doc.component(b.permanent_id).rotation,0)
        self.doc.undo();self.assertEqual(self.doc.component(b.permanent_id).x,10)
        self.doc.redo();self.assertEqual(self.doc.component(b.permanent_id).x,12)
        decode_circuit(encode_circuit(self.doc.data))

    def test_copy_delete_unknown_data_and_bounds(self):
        c=self.doc.add(60000,0,0,allow_unknown=True);c.settings=[9,10]
        copies=self.doc.duplicate([c.permanent_id],5,5)
        self.assertEqual(self.doc.component(copies[0]).settings,[9,10])
        self.assertNotEqual(copies[0],c.permanent_id)
        self.doc.delete(copies);self.assertEqual(len(self.doc.data.components),1)
        with self.assertRaises(CircuitError):self.doc.move([c.permanent_id],40000,0)
        self.assertEqual(self.doc.component(c.permanent_id).x,0)

    def test_move_pin_in_wire_interior_keeps_old_network_with_bridge(self):
        a=self.doc.add(2,0,0)
        self.doc.data.wires=[Wire(points=[(-5,0),(5,0)])]
        self.doc.move([a.permanent_id],0,4)
        self.assertIn([(-5,0),(5,0)],[w.points for w in self.doc.data.wires])
        self.assertTrue(any((1,4) in w.points for w in self.doc.data.wires))

    def test_insert_wire_vertex_preserves_its_grid_position_and_is_undoable(self):
        self.doc.add_wire([(0,0),(0,10)])
        position=self.doc.insert_wire_vertex(0,(3,5))
        self.assertEqual(position,(0,5))
        self.assertEqual(self.doc.data.wires[0].points,[(0,0),(0,5),(0,10)])
        decode_circuit(encode_circuit(self.doc.data))
        self.doc.undo();self.assertEqual(self.doc.data.wires[0].points,[(0,0),(0,10)])

    def test_pin_connection_can_use_octilinear_drag_preview_points(self):
        a=self.doc.add(2,0,0);b=self.doc.add(4,10,0)
        wire=self.doc.connect((a.permanent_id,'out',0),(b.permanent_id,'in',0),
                              points=[(1,0),(2,0),(3,-1),(9,-1)])
        self.assertEqual(wire.points,[(1,0),(2,0),(3,-1),(9,-1)])
        reverse=self.doc.connect((b.permanent_id,'in',0),(a.permanent_id,'out',0),
                                 points=[(9,-1),(8,-1),(7,0),(1,0)])
        self.assertEqual(reverse.points,[(1,0),(7,0),(8,-1),(9,-1)])

    def test_same_direction_connections_roundtrip_and_undo(self):
        for direction in ('in','out'):
            for manual in (False,True):
                with self.subTest(direction=direction,manual=manual):
                    doc=CircuitDocument();a=doc.add(4,0,0);b=doc.add(4,10,0)
                    first=(a.permanent_id,direction,0);second=(b.permanent_id,direction,0)
                    endpoints=[(-1,-1),(9,-1)] if direction=='in' else [(2,0),(12,0)]
                    before=encode_circuit(doc.data)
                    wire=doc.connect(first,second,color=3,points=endpoints if manual else None)
                    self.assertEqual(wire.points,endpoints)
                    saved=encode_circuit(doc.data)
                    self.assertEqual(decode_circuit(saved).wires[0].points,endpoints)
                    self.assertEqual(decode_circuit(saved).wires[0].color,3)
                    doc.undo();self.assertEqual(encode_circuit(doc.data),before)
                    doc.redo();self.assertEqual(encode_circuit(doc.data),saved)

    def test_same_component_inputs_can_share_a_wire(self):
        a=self.doc.add(4,0,0)
        wire=self.doc.connect((a.permanent_id,'in',0),(a.permanent_id,'in',1),
                              points=[(-1,-1),(-2,-1),(-2,1),(-1,1)])
        self.assertEqual(wire.points,[(-1,-1),(-2,-1),(-2,1),(-1,1)])

    def test_same_direction_draw_preserves_shared_branch_and_history(self):
        for direction,endpoints in (('in',[(-1,-1),(9,-1)]),('out',[(2,0),(12,0)])):
            with self.subTest(direction=direction):
                doc=CircuitDocument();a=doc.add(4,0,0);b=doc.add(4,10,0)
                y=endpoints[0][1];doc.add_wire([(5,y),(5,5)],comment='branch')
                before=encode_circuit(doc.data)
                doc.draw_wire(list(reversed(endpoints)),connection=((b.permanent_id,direction,0),(a.permanent_id,direction,0)))
                self.assertEqual([w.points for w in doc.data.wires],
                                 [[(5,y),(5,5)],[endpoints[1],(5,y)],[(5,y),endpoints[0]]])
                saved=encode_circuit(doc.data)
                self.assertEqual(decode_circuit(saved).wires,doc.data.wires)
                doc.undo();self.assertEqual(encode_circuit(doc.data),before)
                doc.redo();self.assertEqual(encode_circuit(doc.data),saved)

    def test_connect_rejects_known_width_mismatch(self):
        maker=self.doc.add(16,20,0)
        with self.assertRaises(CircuitError):self.doc.connect((maker.permanent_id,'out',0),(self.doc.add(4,30,0).permanent_id,'in',0))
        gate=self.doc.add(4,40,0);count=len(self.doc.history)
        with self.assertRaises(CircuitError):self.doc.connect((maker.permanent_id,'out',0),(gate.permanent_id,'out',0))
        self.assertEqual(len(self.doc.history),count)
        self.assertEqual(self.doc.data.wires,[])

    def test_connect_rejects_identical_pin_without_adding_wire(self):
        a=self.doc.add(4,0,0);count=len(self.doc.history)
        with self.assertRaises(CircuitError):self.doc.connect((a.permanent_id,'in',0),(a.permanent_id,'in',0))
        self.assertEqual(len(self.doc.history),count)
        self.assertEqual(self.doc.data.wires,[])

    def test_draw_splits_bends_and_branches_in_one_undo_step(self):
        self.doc.add_wire([(0,0),(10,0)],color=3,comment='original')
        before=len(self.doc.history)
        self.doc.draw_wire([(4,0),(4,3),(6,5)],color=2,comment='branch')
        self.assertEqual([w.points for w in self.doc.data.wires],[[(0,0),(4,0)],[(4,0),(10,0)],[(4,0),(4,3)],[(4,3),(6,5)]])
        self.assertEqual([(w.color,w.comment) for w in self.doc.data.wires],[(3,'original')]*2+[(2,'branch')]*2)
        self.assertEqual(len(self.doc.history),before+1)
        saved=encode_circuit(self.doc.data);self.assertEqual(decode_circuit(saved).wires,self.doc.data.wires)
        self.doc.undo();self.assertEqual([w.points for w in self.doc.data.wires],[[(0,0),(10,0)]])
        self.doc.redo();self.assertEqual(len(self.doc.data.wires),4)

    def test_draw_splits_at_existing_branch_endpoints_but_not_plain_crossings(self):
        self.doc.add_wire([(3,0),(3,3)])
        self.doc.draw_wire([(0,0),(6,0)])
        self.assertEqual([w.points for w in self.doc.data.wires],[[(3,0),(3,3)],[(0,0),(3,0)],[(3,0),(6,0)]])
        other=CircuitDocument();other.add_wire([(0,2),(6,2)]);other.draw_wire([(3,0),(3,4)])
        self.assertEqual([w.points for w in other.data.wires],[[(0,2),(6,2)],[(3,0),(3,4)]])

    def test_draw_connection_validates_pin_width_and_endpoint_direction(self):
        a=self.doc.add(2,0,0);b=self.doc.add(4,10,0)
        self.doc.draw_wire([(9,-1),(3,-1),(2,0),(1,0)],connection=((b.permanent_id,'in',0),(a.permanent_id,'out',0)))
        self.assertEqual([w.points for w in self.doc.data.wires],[[(1,0),(2,0)],[(2,0),(3,-1)],[(3,-1),(9,-1)]])
        count=len(self.doc.history)
        with self.assertRaises(CircuitError):self.doc.draw_wire([(0,0),(1,0)],connection=((a.permanent_id,'out',0),(b.permanent_id,'in',0)))
        self.assertEqual(len(self.doc.history),count)

    def test_split_imported_polyline_preserves_metadata_and_undo(self):
        self.doc.data.wires=[Wire(color=4,comment='keep',points=[(0,0),(4,0),(4,6)])]
        self.doc.split_wire(0,(4,3))
        self.assertEqual([w.points for w in self.doc.data.wires],[[(0,0),(4,0)],[(4,0),(4,3)],[(4,3),(4,6)]])
        self.assertTrue(all(w.comment=='keep' and w.color==4 for w in self.doc.data.wires))
        self.doc.undo();self.assertEqual(len(self.doc.data.wires),1)

    def test_copy_keeps_segment_chains_between_selected_components_and_prunes_other_branches(self):
        a=self.doc.add(2,0,0);b=self.doc.add(4,10,0);self.doc.add(4,10,10)
        self.doc.draw_wire([(1,0),(5,0),(8,0),(9,-1)])
        self.doc.draw_wire([(5,0),(5,5),(9,9)])
        before=len(self.doc.data.wires)
        self.doc.duplicate([a.permanent_id,b.permanent_id],20,20)
        copied=self.doc.data.wires[before:]
        self.assertEqual([w.points for w in copied],[[(21,20),(25,20)],[(25,20),(28,20)],[(28,20),(29,19)]])

    def test_grouped_erases_preserve_metadata_and_make_one_history_step(self):
        a=self.doc.add(2,0,0);b=self.doc.add(4,10,0)
        self.doc.add_wire([(0,10),(10,10)],color=3,comment='keep');before=len(self.doc.history)
        self.doc.begin_edit_group();self.doc.erase([a.permanent_id]);self.doc.erase([b.permanent_id],[0]);self.doc.end_edit_group()
        self.assertEqual(len(self.doc.history),before+1);self.assertEqual(self.doc.data.components,[]);self.assertEqual(self.doc.data.wires,[])
        self.doc.undo();self.assertEqual(len(self.doc.data.components),2);self.assertEqual(self.doc.data.wires[0].comment,'keep');self.assertEqual(self.doc.data.wires[0].color,3)
        self.doc.redo();self.assertEqual(self.doc.data.wires,[])

    def test_empty_edit_group_does_not_discard_redo_or_add_history(self):
        self.doc.add(2,0,0);self.doc.undo();before=len(self.doc.history)
        self.doc.begin_edit_group();self.doc.end_edit_group()
        self.assertEqual(len(self.doc.history),before);self.doc.redo();self.assertEqual(len(self.doc.data.components),1)


if __name__=='__main__':unittest.main()
