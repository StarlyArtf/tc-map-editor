import tempfile,unittest
from pathlib import Path
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.logic_layout import (Geometry,SECTION_GAP,DEFAULT_WIDTH,DEFAULT_HEIGHT,resolve_layouts,move_section,resize_section,place_new_section,has_gap)
SOURCE='def get_input(cycle: Int) Input { return Input {} }\ndef check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n'
class LogicLayoutTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.project=Project.create_blank(Path(self.tmp.name)/'p');self.project.write_file('main','test.si',SOURCE.encode());self.level=Workspace(self.project).document('main');self.logic=self.level.unified_logic;self.ids=[s.id for s in self.logic.graph.sections]
 def tearDown(self):self.tmp.cleanup()
 def test_move_preserves_source_relative_nodes_and_other_sections(self):
  before=self.logic.source_text;old=resolve_layouts(self.logic.graph);nodes={n.id:(n.x,n.y) for n in self.logic.graph.all_nodes().values()}
  self.logic.apply_graph_edit('move',lambda g:move_section(g,self.ids[0],old[self.ids[0]].translated(-1500,100),old))
  after=resolve_layouts(self.logic.graph);self.assertEqual(after[self.ids[1]],old[self.ids[1]]);self.assertEqual(after[self.ids[0]].x,old[self.ids[0]].x-1500);self.assertEqual(self.logic.source_text,before);self.assertEqual(nodes,{n.id:(n.x,n.y) for n in self.logic.graph.all_nodes().values()})
  self.logic.undo();self.assertEqual(resolve_layouts(self.logic.graph),old)
 def test_move_cannot_cross_another_section_or_close_gap(self):
  old=resolve_layouts(self.logic.graph);a,b=(old[i] for i in self.ids)
  self.logic.apply_graph_edit('move',lambda g:move_section(g,self.ids[0],a.translated(0,b.y-a.y+100),old))
  new=resolve_layouts(self.logic.graph);self.assertTrue(has_gap(new[self.ids[0]],b));self.assertLessEqual(new[self.ids[0]].bottom+SECTION_GAP,b.y+1e-6)
 def test_resize_keeps_content_still_and_respects_other_frames(self):
  old=resolve_layouts(self.logic.graph);a,b=(old[i] for i in self.ids)
  desired=Geometry(a.x-200,a.y-100,a.width+500,b.bottom-a.y+500,a.origin_x+200,a.origin_y+100)
  self.logic.apply_graph_edit('resize',lambda g:resize_section(g,self.ids[0],desired,old))
  result=resolve_layouts(self.logic.graph)[self.ids[0]];self.assertTrue(has_gap(result,b));self.assertAlmostEqual(result.x+result.origin_x,a.x+a.origin_x);self.assertAlmostEqual(result.y+result.origin_y,a.y+a.origin_y)
 def test_frames_survive_save_and_source_edits(self):
  old=resolve_layouts(self.logic.graph);self.logic.apply_graph_edit('move',lambda g:move_section(g,self.ids[0],old[self.ids[0]].translated(1800,-200),old));expected=resolve_layouts(self.logic.graph)
  self.level.save();other=Workspace(self.project).document('main').unified_logic;self.assertEqual(resolve_layouts(other.graph),expected)
  other.source_document.set_text(other.source_text.replace('return pass','return win'));other.refresh_from_text();self.assertEqual(resolve_layouts(other.graph),expected)
 def test_new_function_is_near_drop_and_avoids_existing_frames(self):
  from tclevel.logic_authoring import add_node
  old=resolve_layouts(self.logic.graph);a=old[self.ids[0]];created=[]
  def edit(g):
   nid=add_node(g,self.ids[0],'function');place_new_section(g,nid,a.x+10,a.y+10,old);created.append(nid)
  self.logic.apply_graph_edit('new',edit);new=resolve_layouts(self.logic.graph)[created[0]]
  self.assertEqual((new.width,new.height),(DEFAULT_WIDTH,DEFAULT_HEIGHT));self.assertTrue(all(has_gap(new,r) for r in old.values()));self.assertLess(abs(new.x-a.x)+abs(new.y-a.y),3000)
 def test_unoccupied_drop_uses_exact_position(self):
  from tclevel.logic_authoring import add_node
  old=resolve_layouts(self.logic.graph);new=add_node(self.logic.graph,self.ids[0],'function');place_new_section(self.logic.graph,new,5000,-3000,old);r=resolve_layouts(self.logic.graph)[new];self.assertEqual((r.x,r.y),(5000,-3000))
 def test_resize_cannot_hide_existing_contents(self):
  from tclevel.logic_layout import required_bounds,MIN_WIDTH,MIN_HEIGHT
  old=resolve_layouts(self.logic.graph);sid=self.ids[0];g=old[sid];needed=required_bounds(self.logic.graph.sections[0],g)
  self.logic.apply_graph_edit('shrink',lambda graph:resize_section(graph,sid,Geometry(g.x,g.y,1,1),old));result=resolve_layouts(self.logic.graph)[sid]
  self.assertLessEqual(result.x,needed.x);self.assertLessEqual(result.y,needed.y);self.assertGreaterEqual(result.right,needed.right);self.assertGreaterEqual(result.bottom,needed.bottom);self.assertGreaterEqual(result.width,MIN_WIDTH);self.assertGreaterEqual(result.height,MIN_HEIGHT)

 def test_source_function_rename_preserves_moved_resized_partition(self):
  from tclevel.logic_authoring import add_node
  ids=[]
  def create(graph):
   old=resolve_layouts(graph);sid=add_node(graph,self.ids[0],'function');place_new_section(graph,sid,5000,-3000,old);ids.append(sid)
  self.logic.apply_graph_edit('create',create);sid=ids[0];old=resolve_layouts(self.logic.graph);g=old[sid]
  self.logic.apply_graph_edit('resize',lambda graph:resize_section(graph,sid,Geometry(g.x,g.y,g.width+300,g.height+100),old));expected=resolve_layouts(self.logic.graph)[sid]
  self.logic.source_document.set_text(self.logic.source_text.replace('custom_function','renamed'));self.logic.refresh_from_text();renamed=next(s for s in self.logic.graph.sections if s.function=='renamed')
  self.assertEqual(renamed.id,sid);self.assertEqual(resolve_layouts(self.logic.graph)[sid],expected)
  self.level.save();other=Workspace(self.project).document('main').unified_logic;self.assertEqual(resolve_layouts(other.graph)[sid],expected)

 def test_function_rename_keeps_new_source_comments_on_next_graph_edit(self):
  from tclevel.logic_authoring import add_node
  self.logic.apply_graph_edit('new',lambda g:add_node(g,self.ids[0],'function'))
  self.logic.source_document.set_text(self.logic.source_text.replace('def custom_function','// new note\ndef renamed'));self.logic.refresh_from_text();sid=next(s.id for s in self.logic.graph.sections if s.function=='renamed')
  self.logic.apply_graph_edit('var',lambda g:add_node(g,sid,'var'));self.assertIn('// new note',self.logic.source_text)
 def test_ambiguous_renames_do_not_reuse_the_same_partition_identity(self):
  from tclevel.logic_authoring import add_node
  self.logic.apply_graph_edit('new',lambda g:(add_node(g,self.ids[0],'function'),add_node(g,self.ids[0],'function')))
  self.logic.source_document.set_text(self.logic.source_text.replace('custom_function_2','second').replace('custom_function','first'));self.logic.refresh_from_text();ids=[s.id for s in self.logic.graph.sections]
  self.assertEqual(len(ids),len(set(ids)));self.assertIn('def first(',self.logic.source_text);self.assertIn('def second(',self.logic.source_text)

if __name__=='__main__':unittest.main()
