import copy
import importlib
import unittest
from tclevel.circuit import CircuitDocument
from tclevel.codec import Wire


class MapTraversalTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('tclevel.map_traversal'),'需要按实际地图逆时针遍历')
        return importlib.import_module('tclevel.map_traversal')

    def test_ring_starts_at_first_level_and_visits_counterclockwise(self):
        positions={'first':(0,30),'right':(30,0),'top':(0,-30),'left':(-30,0)}
        edges={'first':{'left','right'},'right':{'top'},'top':{'left'},'left':{'first'}}
        self.assertEqual(self.module().counterclockwise_order(positions,edges,'first'),['first','right','top','left'])

    def test_forks_are_depth_first_and_joined_levels_are_not_repeated(self):
        positions={'first':(0,30),'right':(30,0),'left':(-30,0),'join':(0,-30),'after':(0,-60)}
        edges={'first':{'left','right'},'right':{'join'},'left':{'join'},'join':{'after'}}
        self.assertEqual(self.module().counterclockwise_order(positions,edges,'first'),['first','right','join','after','left'])

    def test_rotation_translation_and_input_iteration_do_not_change_order(self):
        positions={'first':(0,30),'right':(30,0),'top':(0,-30),'left':(-30,0)}
        edges={'first':{'left','right'},'right':{'top'},'top':{'left'}}
        for rotation in range(4):
            moved={}
            for label,(x,y) in reversed(list(positions.items())):
                for _ in range(rotation):x,y=-y,x
                moved[label]=(x+140,y-230)
            self.assertEqual(self.module().counterclockwise_order(moved,edges,'first'),['first','right','top','left'])

    def test_large_cycle_and_disconnected_nodes_are_all_included_once(self):
        positions={f'n{i:04}':(i,-i) for i in range(1500)}
        edges={f'n{i:04}':{f'n{(i+1)%1400:04}'} for i in range(1400)}
        order=self.module().counterclockwise_order(positions,edges,'n0000')
        self.assertEqual(len(order),len(positions));self.assertEqual(set(order),set(positions))
        self.assertEqual(order[:3],['n0000','n0001','n0002'])

    def test_actual_map_follows_wires_through_a_logic_gate(self):
        board=CircuitDocument();a=board.add(59,0,30,user_label='entry')
        gate=board.add(4,30,30);b=board.add(59,60,30,user_label='next')
        on=board.add(2,-30,30)
        board.connect((on.permanent_id,'out',0),(a.permanent_id,'in',0))
        board.connect((a.permanent_id,'out',0),(gate.permanent_id,'in',0))
        board.connect((gate.permanent_id,'out',0),(b.permanent_id,'in',0))
        before=copy.deepcopy(board.data.signature())
        result=self.module().map_level_order(board.data,['main','entry','next','off_map'])
        self.assertEqual(result,['main','entry','next','off_map'])
        self.assertEqual(board.data.signature(),before)

    def test_pin_on_wire_interior_is_a_junction_but_crossing_interiors_are_not(self):
        board=CircuitDocument()
        a=board.add(59,0,0,user_label='first');b=board.add(59,30,0,user_label='branch')
        c=board.add(59,16,30,user_label='crossing');d=board.add(59,24,-30,user_label='separate')
        # The horizontal wire passes through branch's input pin at (26,0).
        board.data.wires=[Wire(points=[(4,0),(34,0)]),Wire(points=[(20,30),(20,-30)])]
        # Neither end of the vertical wire is on the horizontal wire.
        positions,edges,seeds=self.module().map_graph(board.data,{'first','branch','crossing','separate'})
        self.assertEqual(edges['first'],{'branch'})
        self.assertEqual(edges['crossing'],{'separate'})
        self.assertNotIn('separate',edges['first'])

    def test_explicit_first_overrides_vanilla_introduction_and_off_map_levels_follow(self):
        board=CircuitDocument();board.add(59,0,20,user_label='introduction');board.add(59,0,-20,user_label='custom_first')
        result=self.module().map_level_order(board.data,['custom_first','main','introduction','z','a'],first='custom_first')
        self.assertEqual(result,['main','custom_first','introduction','a','z'])

    def test_empty_map_falls_back_to_deterministic_id_order(self):
        self.assertEqual(self.module().map_level_order(CircuitDocument().data,['z','Beta','a','main']),['main','a','Beta','z'])

    def test_untyped_first_setting_does_not_break_traversal(self):
        board=CircuitDocument();board.add(59,0,10,user_label='entry')
        self.assertEqual(self.module().map_level_order(board.data,['main','entry'],first=['invalid']),['main','entry'])

    def test_always_on_entry_takes_priority_over_a_lower_disconnected_node(self):
        board=CircuitDocument();on=board.add(2,-20,-30)
        entry=board.add(59,0,-30,user_label='entry');board.add(59,0,100,user_label='disconnected')
        board.connect((on.permanent_id,'out',0),(entry.permanent_id,'in',0))
        self.assertEqual(self.module().map_level_order(board.data,['main','entry','disconnected']),['main','entry','disconnected'])


if __name__=='__main__':unittest.main()
