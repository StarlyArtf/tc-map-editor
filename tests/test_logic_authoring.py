import tempfile
import unittest
from pathlib import Path
from tclevel.project import Project,ProjectError
from tclevel.workspace import Workspace
from tclevel.logic_authoring import add_node,connect_data,connect_exec,delete_nodes,disconnect_connection,library_templates,ConnectionRef

SOURCE='def get_input(cycle: Int) Input { return Input {} }\ndef check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n'

class LogicAuthoringTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.project=Project.create_blank(Path(self.tmp.name)/'p');self.project.write_file('main','test.si',SOURCE.encode())
        self.ws=Workspace(self.project);self.level=self.ws.document('main');self.logic=self.level.unified_logic
        self.section=next(s for s in self.logic.graph.sections if s.function=='check_output')
    def tearDown(self):self.tmp.cleanup()
    def add(self,key,**kwargs):
        result=[];self.logic.apply_graph_edit('add',lambda g:result.append(add_node(g,self.section.id,key,0,0,**kwargs)));return result[0]
    def test_library_contains_real_simplex_statements_and_expressions(self):
        keys={t.key for t in library_templates()};self.assertTrue({'number','binary','var','assign','if','while','call','function','return','ui_text'}<=keys)
    def test_place_variable_and_connect_operation_regenerates_code(self):
        var=self.add('var');operation=self.add('binary');number=self.add('number')
        self.logic.graph.all_nodes()[number].fields['value']='42'
        self.logic.apply_graph_edit('connect',lambda g:connect_data(g,number,operation,'left',0))
        self.logic.apply_graph_edit('connect',lambda g:connect_data(g,operation,var,'value',0))
        self.assertIn('var value = 42 + 0',self.logic.source_text)
        self.logic.refresh_from_text();self.assertIn(var,self.logic.graph.all_nodes());self.assertIn(number,self.logic.graph.all_nodes())
    def test_unconnected_draft_survives_save_reopen_and_undo(self):
        before=self.logic.source_text;node=self.add('number');self.assertEqual(self.logic.source_text,before)
        self.level.save();other=Workspace(self.project).document('main').unified_logic
        self.assertIn(node,other.graph.all_nodes());self.assertTrue(self.logic.undo());self.assertNotIn(node,self.logic.graph.all_nodes())
    def test_exec_moves_statement_into_branch_then_body(self):
        branch=self.add('if');statement=self.add('var')
        self.logic.apply_graph_edit('connect',lambda g:connect_exec(g,branch,'then',statement))
        self.assertIn('if true {\n        var value = 0',self.logic.source_text)
        self.assertEqual(self.logic.source_text.count('var value'),1)
    def test_cycle_is_rejected_and_original_program_preserved(self):
        first=self.add('binary');second=self.add('binary');self.logic.apply_graph_edit('connect',lambda g:connect_data(g,first,second,'left',0))
        before=self.logic.graph.dump_bytes()
        with self.assertRaises(ProjectError):self.logic.apply_graph_edit('cycle',lambda g:connect_data(g,second,first,'right',1))
        self.assertEqual(self.logic.graph.dump_bytes(),before)
    def test_add_loop_function_and_ui_call(self):
        self.add('while');self.add('ui_text');self.add('function')
        self.assertIn('while false',self.logic.source_text);self.assertIn('ui_set_text(',self.logic.source_text);self.assertIn('def custom_function',self.logic.source_text)
    def test_delete_expression_keeps_valid_program_and_synchronizes(self):
        var=self.add('var');operation=self.add('binary');self.logic.apply_graph_edit('connect',lambda g:connect_data(g,operation,var,'value',0))
        self.logic.apply_graph_edit('delete',lambda g:delete_nodes(g,[operation]))
        self.assertIn('var value = 0',self.logic.source_text);self.assertEqual(self.logic.refresh_from_text().diagnostics,[])
    def test_source_edit_rebuilds_into_same_node_vocabulary(self):
        self.level.text_document('test.si').set_text(SOURCE.replace('return pass','var n = 3 + 4\nreturn pass'))
        self.logic.refresh_from_text();kinds={n.kind for n in self.logic.graph.all_nodes().values()}
        self.assertTrue({'var','binary','number'}<=kinds)

    def test_existing_legacy_blueprint_cannot_overwrite_source_edit(self):
        from tclevel.blueprint.templates import make_empty_blueprint
        old=self.level.logic;old.enable_blueprint(make_empty_blueprint(old.context()),confirmed=True);self.level.save()
        self.level.text_document('test.si').set_text(SOURCE+'// mine\n');self.level.save()
        self.assertEqual(self.project.read_file('main','test.si'),(SOURCE+'// mine\n').encode())
        self.assertEqual(old.mode,'handwritten')
    def test_external_save_conflict_preserves_buffer_and_disk(self):
        self.level.text_document('test.si').set_text(SOURCE+'// mine\n');self.project.write_file('main','test.si',b'// external')
        with self.assertRaises(ProjectError):self.level.save()
        self.assertEqual(self.project.read_file('main','test.si'),b'// external')
    def test_parser_printer_preserves_while_and_trailing_comment(self):
        from tclevel.simplex_syntax import parse_simplex
        from tclevel.simplex_printer import print_simplex
        source='def f() None {\nwhile false {\n}\n}\n// tail\n'
        parsed=parse_simplex(source);rendered=print_simplex(parsed.program)
        self.assertIn('while false',rendered);self.assertIn('// tail',rendered)

    def test_text_refresh_keeps_unconnected_drafts(self):
        draft=self.add('number');self.level.text_document('test.si').set_text(self.logic.source_text+'\n');self.logic.refresh_from_text();self.assertIn(draft,self.logic.graph.all_nodes())
        self.level.text_document('test.si').set_text(self.logic.source_text.replace('return pass','return win'));self.logic.refresh_from_text();self.assertIn(draft,self.logic.graph.all_nodes())
    def test_visual_undo_first_reverts_latest_text_edit(self):
        self.add('var');self.level.text_document('test.si').set_text(self.logic.source_text.replace('return pass','return win'));self.logic.refresh_from_text();self.logic.undo()
        self.assertIn('return pass',self.logic.source_text);self.assertIn('var value = 0',self.logic.source_text)
        self.logic.undo();self.assertNotIn('var value',self.logic.source_text)
    def test_ternary_condition_is_parenthesized(self):
        from tclevel.simplex_printer import print_simplex
        from tclevel.simplex_syntax import parse_simplex
        source='var x = (true ? true : false) ? 1 : 2\n'
        rendered=print_simplex(parse_simplex(source).program);self.assertIn('(true ? true : false) ? 1 : 2',rendered)
    def test_incomplete_generic_type_terminates(self):
        import subprocess,sys,os
        result=subprocess.run([sys.executable,'-c',"from tclevel.simplex_syntax import parse_simplex; assert parse_simplex('def f(x: Vec<Int').diagnostics"],timeout=3,env=os.environ,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_unified_export_blocks_invalid_source(self):
        from tclevel.blueprint.export import prepare_blueprint_export
        self.level.text_document('test.si').set_text('def broken(')
        with self.assertRaises(ProjectError):prepare_blueprint_export(self.ws,None,allow_unchecked=True)
    def test_unified_export_requires_explicit_missing_compiler_choice(self):
        from tclevel.blueprint.export import prepare_blueprint_export
        with self.assertRaises(ProjectError):prepare_blueprint_export(self.ws,None,allow_unchecked=False)
        self.assertFalse(prepare_blueprint_export(self.ws,None,allow_unchecked=True).checked)
    def test_unified_layout_follows_level_lifecycle(self):
        self.level.save();self.project.copy_level('main','copied')
        from tclevel.logic_storage import LogicGraphStore
        store=LogicGraphStore(self.project);self.assertTrue(store.path('copied').is_file())
        self.project.rename_level('copied','renamed');self.assertTrue(store.path('renamed').is_file());self.assertFalse(store.path('copied').exists())
        recovery=self.project.delete_level('renamed',confirmed=True);self.assertFalse(store.path('renamed').exists());self.project.restore_level(recovery.name);self.assertTrue(store.path('renamed').is_file())

    def test_save_before_debounce_cannot_stamp_old_graph_as_new_source(self):
        source=SOURCE.replace('return pass','var NEW = 42\nreturn pass');self.level.text_document('test.si').set_text(source);self.level.save()
        other=Workspace(self.project).document('main').unified_logic
        self.assertTrue(any(n.fields.get('name')=='NEW' for n in other.graph.all_nodes().values()))
    def test_execution_reorder_uses_sequence_after_detach(self):
        a=self.add('var');b=self.add('var');c=self.add('var')
        self.logic.apply_graph_edit('reorder',lambda g:connect_exec(g,b,'next',a))
        text=self.logic.source_text;self.assertLess(text.index('var value2'),text.index('var value ='));self.assertLess(text.index('var value ='),text.index('var value3'))

    def test_unified_ui_rename_updates_call_and_undo_preserves_other_logic(self):
        self.level.apply_ui_text('[text id="old" text="Hello"]')
        self.level.text_document('test.si').set_text(SOURCE.replace('return pass','ui_set_text("old", "old")\nreturn pass'));self.logic.refresh_from_text()
        self.level.apply_ui_text('[text id="new" text="Hello"]',{'operation':'rename','export_id':'old','new_id':'new'})
        self.assertIn('ui_set_text("new", "old")',self.logic.source_text)
        self.add('var');self.level.text_document('ui.txt').undo()
        self.assertIn('ui_set_text("old", "old")',self.logic.source_text);self.assertIn('var value',self.logic.source_text)
    def test_raw_table_structure_change_marks_unified_cell_unresolved(self):
        self.level.apply_ui_text('[table id="t"]\n"a"\n"b"\n[/table]')
        self.level.text_document('test.si').set_text(SOURCE.replace('return pass','ui_set_text("t[0][0]", "x")\nreturn pass'));self.logic.refresh_from_text()
        self.level.apply_ui_text('[table id="t"]\n"b"\n[/table]')
        from tclevel.blueprint.export import prepare_blueprint_export
        with self.assertRaisesRegex(ProjectError,'UI'):prepare_blueprint_export(self.ws,None,allow_unchecked=True)
    def test_switch_case_can_be_added_and_receive_execution(self):
        from tclevel.logic_authoring import add_case
        switch=self.add('switch');case=[];self.logic.apply_graph_edit('case',lambda g:case.append(add_case(g,switch)))
        statement=self.add('var');self.logic.apply_graph_edit('case body',lambda g:connect_exec(g,case[0],'body',statement))
        self.assertIn('case 1 {\n            var value = 0',self.logic.source_text)

    def test_disconnecting_switch_case_removes_branch_and_keeps_valid_program(self):
        from tclevel.logic_authoring import add_case
        switch=self.add('switch');case=[];self.logic.apply_graph_edit('case',lambda g:case.append(add_case(g,switch)))
        self.logic.apply_graph_edit('remove case',lambda g:disconnect_connection(g,ConnectionRef('case',self.section.id,switch,case[0])))
        self.assertNotIn(case[0],self.logic.graph.all_nodes());self.assertEqual(self.logic.refresh_from_text().diagnostics,[])

    def test_disconnecting_elif_removes_branch_without_invalidating_if(self):
        from tclevel.logic_authoring import add_elif
        branch=self.add('if');extra=[];self.logic.apply_graph_edit('elif',lambda g:extra.append(add_elif(g,branch)))
        self.logic.apply_graph_edit('remove elif',lambda g:disconnect_connection(g,ConnectionRef('elif',self.section.id,branch,extra[0])))
        self.assertNotIn(extra[0],self.logic.graph.all_nodes());self.assertEqual(self.logic.refresh_from_text().diagnostics,[])
    def test_postfix_expression_preserves_condition_grouping(self):
        from tclevel.simplex_printer import print_simplex
        from tclevel.simplex_syntax import parse_simplex
        from tclevel.logic_graph import graph_to_program
        var=self.add('var');ternary=self.add('ternary');index=self.add('index')
        self.logic.apply_graph_edit('index base',lambda g:connect_data(g,ternary,index,'target',0));self.logic.apply_graph_edit('var',lambda g:connect_data(g,index,var,'value',0))
        self.assertIn('(true ? 0 : 0)[0]',self.logic.source_text)

    def test_overloaded_function_sections_have_unique_node_ids(self):
        from tclevel.simplex_syntax import parse_simplex
        from tclevel.logic_graph import program_to_graph,graph_to_program
        from tclevel.simplex_printer import print_simplex
        source='def add(x: Int) Int { return x + 1 }\ndef add(x: Str) Str { return x + "!" }\n'
        graph=program_to_graph(parse_simplex(source).program)
        self.assertEqual(len({section.id for section in graph.sections}),2)
        self.assertEqual(len(graph.all_nodes()),sum(len(section.nodes) for section in graph.sections))
    def test_dot_reference_and_generic_parameters_round_trip(self):
        from tclevel.simplex_syntax import parse_simplex
        from tclevel.simplex_printer import print_simplex
        from tclevel.logic_graph import program_to_graph,graph_to_program
        source='dot tick($value: Int) None { value += 1 }\ndef identity(value: @T) @T { return value }\n'
        parsed=parse_simplex(source);self.assertEqual(parsed.diagnostics,[])
        printed=print_simplex(graph_to_program(program_to_graph(parsed.program)))
        self.assertIn('dot tick($value: Int)',printed);self.assertIn('identity(value: @T) @T',printed)

    def test_blueprint_undo_reverts_ui_rename_as_one_gesture(self):
        self.level.apply_ui_text('[text id="old" text="Hello"]')
        self.level.text_document('test.si').set_text(SOURCE.replace('return pass','ui_set_text("old", "x")\nreturn pass'));self.logic.refresh_from_text()
        self.level.apply_ui_text('[text id="new" text="Hello"]',{'operation':'rename','export_id':'old','new_id':'new'})
        self.logic.undo();self.assertIn('id="old"',self.level.text_document('ui.txt').text);self.assertIn('ui_set_text("old"',self.logic.source_text)
        self.logic.redo();self.assertIn('id="new"',self.level.text_document('ui.txt').text);self.assertIn('ui_set_text("new"',self.logic.source_text)

    def test_every_visible_node_template_can_be_authored(self):
        for template in library_templates():
            with self.subTest(template=template.key):self.add(template.key,attach=template.form in {'global','function'})
    def test_elif_branch_can_be_authored(self):
        from tclevel.logic_authoring import add_elif
        branch=self.add('if');new=[];self.logic.apply_graph_edit('elif',lambda g:new.append(add_elif(g,branch)))
        statement=self.add('var');self.logic.apply_graph_edit('elif body',lambda g:connect_exec(g,new[0],'body',statement))
        self.assertIn('} elif false {',self.logic.source_text);self.assertIn('var value = 0',self.logic.source_text)
    def test_negative_scalar_can_be_entered_as_a_value(self):
        from tclevel.logic_authoring import set_scalar_field
        var=self.add('var');value=self.add('number');self.logic.apply_graph_edit('negative',lambda g:set_scalar_field(g,value,'text','-42'));self.logic.apply_graph_edit('wire',lambda g:connect_data(g,value,var,'value',0))
        self.assertIn('var value = -42',self.logic.source_text)

    def test_outdated_parser_cache_cannot_override_current_source_meaning(self):
        self.level.save();store=self.logic.store;graph=store.load('main');graph.parser_version=1
        node=next(n for n in graph.all_nodes().values() if n.kind=='test_result' and n.fields.get('value')=='pass');node.fields['value']='win';store.save('main',graph)
        reopened=Workspace(self.project).document('main').unified_logic
        from tclevel.logic_graph import graph_to_program
        from tclevel.simplex_printer import print_simplex
        self.assertIn('return pass',print_simplex(graph_to_program(reopened.graph)))
    def test_unresolved_ui_reference_survives_unrelated_code_edit_and_closed_level_export(self):
        self.level.apply_ui_text('[table id="t"]\n"a"\n"b"\n[/table]')
        self.level.text_document('test.si').set_text(SOURCE.replace('return pass','ui_set_text("t[0][0]", "x")\nreturn pass'));self.logic.refresh_from_text()
        self.level.apply_ui_text('[table id="t"]\n"b"\n[/table]');self.level.text_document('test.si').set_text(self.logic.source_text.replace('return pass','return win'));self.logic.refresh_from_text();self.level.save()
        from tclevel.blueprint.export import prepare_blueprint_export
        with self.assertRaisesRegex(ProjectError,'UI'):prepare_blueprint_export(Workspace(self.project),None,allow_unchecked=True)

    def test_undo_before_text_parse_delay_preserves_previous_visual_edit(self):
        self.add('var');self.level.text_document('test.si').set_text(self.logic.source_text.replace('return pass','return win'));self.logic.undo()
        self.assertIn('var value = 0',self.logic.source_text);self.assertIn('return pass',self.logic.source_text)
    def test_first_invalid_document_can_save_and_undo_without_a_graph(self):
        self.project.create_level('broken','Broken');self.project.write_file('broken','test.si',b'def broken(')
        level=self.ws.document('broken');logic=level.unified_logic;self.assertIsNone(logic.graph)
        level.text_document('test.si').set_text('def still_broken(');level.save();self.assertFalse(logic.check_external_conflict())
        level.text_document('test.si').set_text(SOURCE);logic.refresh_from_text();self.assertTrue(logic.undo());self.assertEqual(logic.parse_status,'stale');self.assertTrue(logic.redo())

if __name__=='__main__':unittest.main()
