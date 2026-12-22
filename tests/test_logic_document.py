import tempfile
import unittest
from pathlib import Path

from tclevel.project import Project,ProjectError
from tclevel.workspace import Workspace


SOURCE='''// keep original bytes\r
var value = 1\r
\r
def get_input(cycle: Int) Input {\r
    return Input {}\r
}\r
\r
def check_output(cycle: Int, input: Input, output: Output) TestResult {\r
    return pass\r
}\r
'''


class LogicDocumentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.project=Project.create_blank(Path(self.tmp.name)/'project')
        self.project.write_file('main','test.si',SOURCE.encode('utf-8'))
        self.workspace=Workspace(self.project);self.level=self.workspace.document('main');self.logic=self.level.unified_logic

    def tearDown(self):self.tmp.cleanup()

    def test_parses_automatically_without_compiler(self):
        self.assertIsNotNone(self.logic.graph)
        self.assertEqual(self.logic.parse_status,'current')
        self.assertEqual(self.logic.compile_status,'unchecked')
        self.assertEqual([section.title for section in self.logic.graph.sections],['全局逻辑','get_input','check_output'])

    def test_saving_unmodified_graph_preserves_original_bytes(self):
        self.assertEqual(self.logic.serialize_source(),SOURCE.encode('utf-8'))
        self.assertFalse(self.level.text_document('test.si').dirty)

    def test_layout_only_change_keeps_original_source(self):
        node=next(iter(self.logic.graph.all_nodes().values()));node.x+=200;node.y+=100
        self.logic.mark_layout_changed()
        self.assertEqual(self.logic.serialize_source(),SOURCE.encode('utf-8'))

    def test_semantic_graph_edit_generates_text_once(self):
        node=next(node for node in self.logic.graph.all_nodes().values() if node.kind=='number')
        self.logic.apply_graph_edit('修改常量',lambda _graph:node.fields.__setitem__('value','2'))
        text=self.logic.source_text
        self.assertIn('value = 2',text)
        self.assertTrue(self.level.text_document('test.si').dirty)
        self.assertEqual(self.logic.refresh_from_text().diagnostics,[])

    def test_invalid_text_keeps_last_graph_but_marks_it_stale(self):
        before=set(self.logic.graph.node_ids())
        self.level.text_document('test.si').set_text('def broken( {')
        result=self.logic.refresh_from_text()
        self.assertTrue(result.diagnostics)
        self.assertEqual(self.logic.parse_status,'stale')
        self.assertEqual(set(self.logic.graph.node_ids()),before)
        self.assertFalse(self.logic.can_edit_graph)

    def test_external_change_blocks_graph_overwrite(self):
        self.project.write_file('main','test.si',b'// external\n')
        self.assertTrue(self.logic.check_external_conflict())
        with self.assertRaises(ProjectError):self.logic.apply_graph_edit('edit',lambda _graph:None)

    def test_level_documents_do_not_share_graph_state(self):
        other=self.workspace.document('introduction')
        self.assertIsNot(self.logic.graph,other.unified_logic.graph)
        self.assertNotEqual(self.logic.graph.node_ids(),other.unified_logic.graph.node_ids())

    def test_graph_edit_undo_and_redo_update_text_and_tree(self):
        node=next(node for node in self.logic.graph.all_nodes().values() if node.kind=='number')
        self.logic.apply_graph_edit('edit',lambda _graph:node.fields.__setitem__('value','3'))
        self.assertIn('value = 3',self.logic.source_text)
        self.assertTrue(self.logic.undo());self.assertIn('value = 1',self.logic.source_text)
        self.assertTrue(self.logic.redo());self.assertIn('value = 3',self.logic.source_text)

    def test_saved_graph_layout_and_source_reopen(self):
        node=next(iter(self.logic.graph.all_nodes().values()));node.x=321
        self.logic.mark_layout_changed();self.level.save()
        reopened=Workspace(Project.open(self.project.manifest)).document('main').unified_logic
        self.assertEqual(reopened.graph.all_nodes()[node.id].x,321)
        self.assertEqual(reopened.serialize_source(),self.level.text_document('test.si').bytes())

    def test_invalid_graph_edit_rolls_back_without_touching_source(self):
        node=next(node for node in self.logic.graph.all_nodes().values() if node.kind=='test_result')
        with self.assertRaises(ProjectError):self.logic.apply_graph_edit('bad',lambda _graph:node.fields.__setitem__('value','bad {'))
        self.assertEqual(self.logic.serialize_source(),SOURCE.encode('utf-8'))
        self.assertTrue(any(node.kind=='test_result' for node in self.logic.graph.all_nodes().values()))

    def test_reopen_with_invalid_source_restores_last_valid_graph(self):
        self.logic.mark_layout_changed();self.level.save()
        self.project.write_file('main','test.si',b'def broken( {')
        reopened=Workspace(Project.open(self.project.manifest)).document('main').unified_logic
        self.assertIsNotNone(reopened.graph)
        self.assertEqual(reopened.parse_status,'stale')


if __name__=='__main__':
    unittest.main()
