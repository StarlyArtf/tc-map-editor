import json
import unittest
from pathlib import Path

from tclevel.logic_graph import graph_to_program,load_graph_document,program_to_graph
from tclevel.simplex_printer import print_simplex
from tclevel.simplex_syntax import parse_simplex


FIXTURE=Path(__file__).parent/'simplex_fixtures'/'complex_logic.si'


def semantic(node):
    if node is None:return None
    if hasattr(node,'statements'):
        return ('program',tuple(semantic(child) for child in node.statements),node.trailing_comments)
    return (node.kind,node.fields,tuple(semantic(child) for child in node.children),tuple(node.roles))


class LogicGraphTests(unittest.TestCase):
    def setUp(self):
        self.program=parse_simplex(FIXTURE.read_text(encoding='utf-8')).program
        self.graph=program_to_graph(self.program)

    def test_sections_cover_globals_and_every_function(self):
        labels=[section.title for section in self.graph.sections]
        self.assertEqual(labels,['全局逻辑','bits','get_input','check_output'])
        self.assertTrue(all(section.nodes for section in self.graph.sections))

    def test_graph_round_trip_preserves_program(self):
        rebuilt=graph_to_program(self.graph)
        self.assertEqual(semantic(rebuilt),semantic(self.program))

    def test_projection_ids_are_stable(self):
        again=program_to_graph(parse_simplex(FIXTURE.read_text(encoding='utf-8')).program)
        self.assertEqual(set(self.graph.node_ids()),set(again.node_ids()))

    def test_layout_changes_do_not_change_program(self):
        before=semantic(graph_to_program(self.graph))
        for node in self.graph.all_nodes().values():node.x+=100;node.y+=50
        self.assertEqual(semantic(graph_to_program(self.graph)),before)

    def test_graph_json_round_trip_preserves_nodes_and_layout(self):
        first=next(iter(self.graph.all_nodes().values()));first.x=123
        data=self.graph.dump_bytes();loaded=load_graph_document(data)
        self.assertEqual(loaded.all_nodes()[first.id].x,123)
        self.assertEqual(semantic(graph_to_program(loaded)),semantic(self.program))

    def test_nodes_never_store_the_whole_script_as_one_property(self):
        source=FIXTURE.read_text(encoding='utf-8')
        for node in self.graph.all_nodes().values():
            self.assertNotEqual(node.fields.get('text'),source)

    def test_large_literal_array_stays_a_single_compact_node(self):
        source='var data = ['+', '.join(str(index) for index in range(5000))+']\n'
        program=parse_simplex(source).program
        graph=program_to_graph(program)
        self.assertLess(len(graph.all_nodes()),20)
        self.assertEqual(semantic(graph_to_program(graph)),semantic(program))

    def test_number_and_text_literals_use_value_fields(self):
        source='var number = 12\nvar text = "alpha\\\\beta\\n\\\"quoted\\\""\n'
        program=parse_simplex(source).program;graph=program_to_graph(program)
        number=next(node for node in graph.all_nodes().values() if node.kind=='number')
        string=next(node for node in graph.all_nodes().values() if node.kind=='string')
        self.assertEqual(number.fields['value'],'12');self.assertNotIn('text',number.fields)
        self.assertEqual(string.fields['value'],'alpha\\beta\n"quoted"');self.assertNotIn('text',string.fields)
        rendered=print_simplex(graph_to_program(graph))
        self.assertIn('"alpha\\\\beta\\n\\"quoted\\""',rendered)

    def test_input_and_output_members_project_to_dedicated_read_nodes(self):
        source='def check_output(cycle: Int, input: Input, output: Output) TestResult {\nif input.a != output.result { return fail }\nreturn pass\n}\n'
        program=parse_simplex(source).program;graph=program_to_graph(program)
        kinds={node.kind for node in graph.all_nodes().values()}
        self.assertIn('input_read',kinds)
        self.assertIn('output_read',kinds)
        self.assertEqual(semantic(graph_to_program(graph)),semantic(program))

    def test_conversion_cycle_and_high_z_source_use_dedicated_nodes(self):
        source='def check_output(cycle: Int, input: Input, output: Output) TestResult {\nlet text = str(cycle)\nif output.result_is_z { return fail }\nreturn pass\n}\n'
        program=parse_simplex(source).program;graph=program_to_graph(program)
        kinds={node.kind for node in graph.all_nodes().values()}
        self.assertTrue({'to_text','cycle','output_is_z'}<=kinds)
        self.assertEqual(semantic(graph_to_program(graph)),semantic(program))

    def test_version_one_cache_migrates_literals_and_variable_symbols(self):
        raw=json.loads(self.graph.dump_bytes())
        raw['format_version']=1;raw.pop('variables',None)
        for section in raw['sections']:
            for node in section['nodes'].values():
                node['fields'].pop('variable_id',None);node['fields'].pop('variable_scope',None);node['fields'].pop('declared_type',None)
                if node['kind']=='number' and 'value' in node['fields']:
                    node['fields']['text']=node['fields'].pop('value')
                if node['kind']=='string' and 'value' in node['fields']:
                    node['fields']['text']=json.dumps(node['fields'].pop('value'),ensure_ascii=False)
        migrated=load_graph_document(json.dumps(raw).encode())
        self.assertEqual(migrated.format_version,2)
        self.assertTrue(migrated.variables)
        self.assertTrue(all('text' not in node.fields for node in migrated.all_nodes().values() if node.kind in {'number','string'}))


if __name__=='__main__':
    unittest.main()
