import unittest
from tclevel.routing import octilinear_route,nearest_wire_point,route


class RoutingTests(unittest.TestCase):
    def test_edges_cannot_cross_thin_bodies_between_integer_grid_points(self):
        path=route((0,0),(2,0),rectangles=[(.4,-.1,.6,.1)])
        self.assertTrue(any(y for x,y in path))

    def test_existing_straight_wire_can_be_crossed_perpendicularly(self):
        crossings={(x,0):1 for x in range(-2,3)}
        self.assertEqual(route((0,-3),(0,3),crossings=crossings),[(0,-3),(0,3)])

    def test_route_does_not_overlap_or_turn_on_another_signal(self):
        crossings={(x,0):1 for x in range(-2,3)}
        path=route((-4,0),(4,0),crossings=crossings)
        self.assertTrue(any(y for x,y in path))
        self.assertFalse(any(point in crossings for point in path[1:-1]))
        path=route((0,-3),(3,0),crossings=crossings)
        self.assertFalse(any(point in crossings for point in path[1:-1]))

    def test_general_path_uses_one_axis_segment_and_one_45_degree_segment(self):
        self.assertEqual(octilinear_route((0,0),(5,3)),[(0,0),(2,0),(5,3)])
        self.assertEqual(octilinear_route((5,3),(0,0)),[(5,3),(3,3),(0,0)])
        self.assertEqual(octilinear_route((0,0),(-3,5)),[(0,0),(0,2),(-3,5)])

    def test_aligned_and_exact_diagonal_paths_use_no_extra_nodes(self):
        self.assertEqual(octilinear_route((0,0),(8,0)),[(0,0),(8,0)])
        self.assertEqual(octilinear_route((0,0),(4,4)),[(0,0),(4,4)])

    def test_nearest_wire_point_projects_onto_axial_and_diagonal_segments(self):
        points=[(0,0),(0,10),(20,10)]
        self.assertEqual(nearest_wire_point(points,(2,5)),(1,(0,5)))
        self.assertEqual(nearest_wire_point(points,(10,12)),(2,(10,10)))
        self.assertEqual(nearest_wire_point([(0,0),(6,6)],(4,4)),(1,(4,4)))
        self.assertIsNone(nearest_wire_point(points,(0,0)))

    def test_diagonal_snap_rounds_a_single_grid_step_to_stay_on_the_wire(self):
        self.assertEqual(nearest_wire_point([(0,1),(5,6)],(2.5,3.5)),(1,(2,3)))
        self.assertEqual(nearest_wire_point([(0,1),(5,6)],(5,6),include_endpoints=True),(1,(5,6)))


if __name__=='__main__':unittest.main()
