import copy
import unittest
from tclevel.circuit import CircuitDocument,CircuitError
from tclevel.exporting import apply_unlock_rule


def cells(points):
    for a,b in zip(points,points[1:]):
        steps=max(abs(b[0]-a[0]),abs(b[1]-a[1]))
        dx=(b[0]>a[0])-(b[0]<a[0]);dy=(b[1]>a[1])-(b[1]<a[1])
        for step in range(steps+1):yield a[0]+step*dx,a[1]+step*dy


def body(document,component):
    if component.kind not in (41,59):return component.x-1.3,component.y-.8,component.x+1.3,component.y+.8
    pins=document.catalog.pins(component);xs=[component.x]+[p.x for p in pins];ys=[component.y]+[p.y for p in pins]
    left,right=min(xs)+.35,max(xs)-.35;top,bottom=min(ys)+.35,max(ys)-.35
    width,height=max(4.2,right-left),max(4.2,bottom-top)
    return (left+right-width)/2,(top+bottom-height)/2,(left+right+width)/2,(top+bottom+height)/2


class UnlockRoutingTests(unittest.TestCase):
    def map(self):
        document=CircuitDocument()
        document.add(59,0,0,user_label='a')
        document.add(59,20,0,user_label='target')
        return document

    def assert_clear(self,document,bounds=None):
        for wire in document.data.wires:
            for component in document.data.components:
                pins={(p.x,p.y) for p in document.catalog.pins(component)}
                if wire.points[0] in pins or wire.points[-1] in pins:continue
                left,top,right,bottom=bounds(component) if bounds else body(document,component)
                self.assertFalse(any(left<=x<=right and top<=y<=bottom for x,y in cells(wire.points)),
                                 (component.kind,component.user_label,wire.points))

    def test_single_parent_detours_around_component_and_undo_restores_map(self):
        document=self.map();document.add(59,10,0,user_label='obstacle')
        before=copy.deepcopy(document.data.signature());history=len(document.history)
        positions=[(c.permanent_id,c.x,c.y,c.rotation) for c in document.data.components]
        apply_unlock_rule(document,'target','single',['a'])
        self.assert_clear(document)
        self.assertEqual([(c.permanent_id,c.x,c.y,c.rotation) for c in document.data.components],positions)
        self.assertEqual(len(document.history),history+1)
        document.undo();self.assertEqual(document.data.signature(),before)
        document.redo();self.assert_clear(document)

    def test_all_and_any_avoid_gates_placed_later_in_the_chain(self):
        for rule in ('all','any'):
            document=CircuitDocument();document.add(59,40,0,user_label='target',rotation=3)
            for name,x,y in [('a',16,50),('b',70,50),('c',-20,50),('d',-50,50)]:
                document.add(59,x,y,user_label=name,rotation=3)
            apply_unlock_rule(document,'target',rule,['a','b','c','d'])
            self.assert_clear(document)
            self.assertEqual([(c.x,c.y) for c in document.data.components if c.kind in (4,7)],[(32,14),(24,22),(16,30)])

    def test_blocked_terminal_fails_without_partial_nodes_wires_or_history(self):
        document=self.map();document.add(59,4,0,user_label='overlapping obstacle')
        before=copy.deepcopy(document.data.signature());history=len(document.history)
        with self.assertRaises(CircuitError):apply_unlock_rule(document,'target','single',['a'])
        self.assertEqual(document.data.signature(),before);self.assertEqual(len(document.history),history)

    def test_large_visible_body_uses_rendered_bounds_and_expands_search(self):
        document=CircuitDocument();document.add(59,0,0,user_label='a');document.add(59,60,0,user_label='target')
        obstacle=document.add(59,30,0,user_label='large artwork')
        def bounds(component):
            return (10,-80,50,80) if component.permanent_id==obstacle.permanent_id else body(document,component)
        apply_unlock_rule(document,'target','single',['a'],body_bounds=bounds)
        self.assert_clear(document,bounds)
        self.assertGreater(max(abs(y) for wire in document.data.wires for x,y in wire.points),80)

    def test_real_sized_level_artwork_leaves_a_routable_gap_between_nodes(self):
        document=self.map();document.add(59,10,0,user_label='obstacle')
        def bounds(component):return component.x-3.95,component.y-3.95,component.x+3.95,component.y+3.95
        apply_unlock_rule(document,'target','single',['a'],body_bounds=bounds)
        self.assert_clear(document,bounds)

    def test_new_nodes_keep_existing_grid_and_relative_placement_rules(self):
        document=CircuitDocument();apply_unlock_rule(document,'target','always')
        target=next(c for c in document.data.components if c.kind==59)
        source=next(c for c in document.data.components if c.kind==2)
        self.assertEqual((target.x,target.y,target.rotation),(160,180,3))
        self.assertEqual((source.x,source.y),(148,192))

    def test_reusing_an_already_connected_parent_preserves_its_old_wire(self):
        document=self.map();document.add(59,20,20,user_label='second')
        apply_unlock_rule(document,'target','single',['a'])
        original=copy.deepcopy(document.data.wires[0].points)
        apply_unlock_rule(document,'second','single',['a'])
        self.assertEqual(document.data.wires[0].points,original)
        self.assertEqual(len(document.data.wires),2);self.assert_clear(document)

    def test_other_wire_can_be_crossed_without_a_junction_or_turn(self):
        document=CircuitDocument();document.add(59,0,20,user_label='a',rotation=3)
        document.add(59,0,-20,user_label='target',rotation=3)
        document.add_wire([(-5,0),(5,0)])
        apply_unlock_rule(document,'target','single',['a'])
        wire=document.data.wires[-1]
        self.assertIn((0,0),set(cells(wire.points)));self.assertNotIn((0,0),wire.points)

    def test_existing_parent_t_branch_is_reused_as_the_same_signal(self):
        document=self.map();document.add_wire([(4,0),(10,0)]);document.add_wire([(5,0),(5,10)])
        def bounds(component):return component.x-3.95,component.y-3.95,component.x+3.95,component.y+3.95
        apply_unlock_rule(document,'target','single',['a'],body_bounds=bounds)
        self.assertEqual(len(document.data.wires),3)

    def test_other_wire_diagonal_corner_is_not_used_as_a_crossing(self):
        document=CircuitDocument();document.add(59,0,20,user_label='a',rotation=3)
        document.add(59,0,-20,user_label='target',rotation=3)
        document.add_wire([(-2,-2),(0,0),(2,0)])
        apply_unlock_rule(document,'target','single',['a'])
        self.assertNotIn((0,0),set(cells(document.data.wires[-1].points)))

    def test_detour_stays_inside_native_coordinate_limits(self):
        for offset in (32720,-32760):
            document=CircuitDocument()
            document.add(59,offset,0,user_label='a');document.add(59,offset+40,0,user_label='target')
            document.add(59,offset+20,0,user_label='obstacle')
            apply_unlock_rule(document,'target','single',['a']);self.assert_clear(document)
            self.assertTrue(all(-32768<=v<=32767 for wire in document.data.wires for point in wire.points for v in point))
