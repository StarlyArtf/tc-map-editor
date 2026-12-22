import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import unittest
from pathlib import Path
import tempfile
from tclevel.logic_graph import program_to_graph
from tclevel.simplex_syntax import parse_simplex


class HostAPISurfaceTests(unittest.TestCase):
    def test_host_string_and_generic_ram_results_have_correct_variable_types(self):
        graph = program_to_graph(parse_simplex(
            'var screen = get_screen_connection("screen")\n'
            'var byte = get_ram_value("Program", 0, <U8>)\n').program)
        types = {v.name:v.type for v in graph.variables.values()}
        self.assertEqual(types['screen'], 'Str')
        self.assertEqual(types['byte'], 'U8')

    def test_host_function_counts_include_component_count_overload(self):
        from tclevel.logic_authoring import call_parameter_counts
        graph = program_to_graph(parse_simplex('').program)
        self.assertEqual(call_parameter_counts(graph, 'get_component_count'), [0, 1])
        self.assertEqual(call_parameter_counts(graph, 'set_ram_value'), [3])

    def test_old_graph_cache_reinfers_host_types_without_losing_layout(self):
        from tclevel.project import Project
        from tclevel.workspace import Workspace
        with tempfile.TemporaryDirectory() as folder:
            project=Project.create_blank(Path(folder)/'project')
            project.create_level('lesson','Lesson')
            project.write_file('lesson','test.si',b'var screen = get_screen_connection("screen")\n')
            level=Workspace(project).document('lesson');logic=level.unified_logic
            for symbol in logic.graph.variables.values():symbol.type='Int'
            logic.graph.parser_version=4
            import hashlib
            logic.graph.source_digest=hashlib.sha256(logic.serialize_source()).hexdigest()
            node=next(n for n in logic.graph.all_nodes().values() if n.kind=='global_var')
            node.x=123;node.y=456
            logic.store.save(level.id,logic.graph)
            reopened=Workspace(project).document('lesson').unified_logic
            self.assertEqual(next(iter(reopened.graph.variables.values())).type,'Str')
            self.assertEqual((reopened.graph.all_nodes()[node.id].x,reopened.graph.all_nodes()[node.id].y),(123,456))

    def test_instruction_ui_index_remains_numeric_and_all_host_names_are_selectable(self):
        from PySide6.QtWidgets import QApplication, QLabel
        from tclevel.project import Project
        from tclevel.workspace import Workspace
        from tclevel.ui.logic_page import LogicPage
        self.app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            project = Project.create_blank(Path(folder) / 'project')
            project.create_level('lesson', 'Lesson')
            workspace = Workspace(project)
            level = workspace.document('lesson')
            level.text_document('test.si').set_text(
                'def on_ui_update(input: Input, output: Output) None {\n'
                'ui_set_instruction(0, 0, 0)\n}\n')
            page = LogicPage()
            self.addCleanup(page.close)
            page.load_document(level, workspace)
            node = next(n for n in page.logic.graph.all_nodes().values() if n.kind == 'call')
            page.show_properties([node.id])
            labels = [label.text() for label in page.property_panel.findChildren(QLabel)]
            self.assertNotIn('UI 目标', labels)
            self.assertIn('index', labels)
            names = {page.call_function_combo.itemText(i) for i in range(page.call_function_combo.count())}
            self.assertIn('get_ram_value', names)
            self.assertIn('add_keyboard_value', names)
            self.assertIn('add_event', names)
            self.assertIn('get_event_settings', names)
