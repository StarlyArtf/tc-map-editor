import unittest

from tclevel.project import ProjectError
from tclevel.logic_authoring import add_node,add_variable,available_types,bind_variable_node,change_variable_type,child,connect_data,delete_nodes,delete_variable,rename_variable,validate_graph
from tclevel.logic_graph import VariableSymbol,graph_to_program,load_graph_document,program_to_graph
from tclevel.simplex_printer import print_simplex
from tclevel.simplex_syntax import parse_simplex


SOURCE='''var global_value = U8 3

def first() Int {
    var shared = U16 4
    shared = U16 (shared + 1)
    global_value = U8 (global_value + 1)
    return Int shared
}

def second() Int {
    var shared = Bool false
    return 0
}
'''


class VariableRegistryTests(unittest.TestCase):
    def setUp(self):
        self.program=parse_simplex(SOURCE).program
        self.graph=program_to_graph(self.program)

    def test_global_and_local_symbols_have_types_and_scopes(self):
        symbols={symbol.name:symbol for symbol in self.graph.variables.values()}
        self.assertEqual(symbols['global_value'].scope,'global')
        self.assertEqual(symbols['global_value'].type,'U8')
        self.assertEqual(symbols['global_value'].owner_function_id,None)
        first=next(section for section in self.graph.sections if section.function=='first')
        second=next(section for section in self.graph.sections if section.function=='second')
        locals_first=[s for s in self.graph.variables.values() if s.name=='shared' and s.owner_function_id==first.id]
        locals_second=[s for s in self.graph.variables.values() if s.name=='shared' and s.owner_function_id==second.id]
        self.assertEqual(len(locals_first),1)
        self.assertEqual(len(locals_second),1)
        self.assertNotEqual(locals_first[0].id,locals_second[0].id)
        self.assertEqual(locals_first[0].type,'U16')
        self.assertEqual(locals_second[0].type,'Bool')

    def test_reads_and_assignments_bind_to_the_correct_symbol(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        local=next(symbol for symbol in self.graph.variables.values() if symbol.name=='shared' and symbol.owner_function_id==first.id)
        global_symbol=next(symbol for symbol in self.graph.variables.values() if symbol.name=='global_value')
        reads=[node for node in first.nodes.values() if node.kind in {'global_var_read','local_var_read'}]
        shared_ids={node.fields.get('variable_id') for node in reads if node.fields.get('name')=='shared'}
        global_ids={node.fields.get('variable_id') for node in reads if node.fields.get('name')=='global_value'}
        self.assertEqual(shared_ids,{local.id})
        self.assertEqual(global_ids,{global_symbol.id})

    def test_variable_id_survives_source_rename_when_declaration_node_is_stable(self):
        original=next(symbol for symbol in self.graph.variables.values() if symbol.name=='global_value')
        program=graph_to_program(self.graph)
        program.statements[0].fields['name']='renamed_global'
        rebuilt=program_to_graph(program,previous=self.graph)
        renamed=next(symbol for symbol in rebuilt.variables.values() if symbol.name=='renamed_global')
        self.assertEqual(renamed.id,original.id)

    def test_graph_json_round_trip_keeps_variable_symbols(self):
        loaded=load_graph_document(self.graph.dump_bytes())
        self.assertEqual(set(loaded.variables),set(self.graph.variables))
        self.assertEqual({key:symbol.name for key,symbol in loaded.variables.items()},{key:symbol.name for key,symbol in self.graph.variables.items()})

    def test_graph_to_program_resolves_variable_names_from_symbols(self):
        program=graph_to_program(self.graph)
        source='\n'.join(statement.fields.get('name','') for statement in program.statements)
        self.assertIn('global_value',source)
        self.assertEqual(program.statements[1].kind,'function')

    def test_create_global_and_local_typed_variables(self):
        global_id=add_variable(self.graph,'counter','U8','var','global')
        first=next(section for section in self.graph.sections if section.function=='first')
        local_id=add_variable(self.graph,'enabled','Bool','let','local',first.id)
        source=print_simplex(graph_to_program(self.graph))
        self.assertIn('var counter = U8 0',source)
        self.assertIn('let enabled = false',source)
        self.assertEqual(self.graph.variables[global_id].scope,'global')
        self.assertEqual(self.graph.variables[local_id].owner_function_id,first.id)

    def test_available_types_include_template_parameters(self):
        generic=program_to_graph(parse_simplex('def identity(value: @T) @T { return value }\n').program)
        self.assertIn('T',available_types(generic))

    def test_rename_and_type_change_propagate_to_source(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        local=next(symbol for symbol in self.graph.variables.values() if symbol.name=='shared' and symbol.owner_function_id==first.id)
        rename_variable(self.graph,local.id,'renamed')
        change_variable_type(self.graph,local.id,'U32')
        source=print_simplex(graph_to_program(self.graph))
        self.assertIn('var renamed = U32 4',source)
        self.assertIn('renamed = U32 (renamed + 1)',source)
        first_source=source.split('def first()',1)[1].split('def second()',1)[0]
        self.assertNotIn('shared',first_source)

    def test_incompatible_type_change_replaces_initializer_with_a_valid_default(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        cases={'Bool':'false','Str':'""','Arr[U8]':'array(<U8>, 0)'}
        for index,(type_name,initializer) in enumerate(cases.items(),1):
            with self.subTest(type=type_name):
                variable_id=add_variable(self.graph,f'converted_{index}','U8','var','local',first.id)
                change_variable_type(self.graph,variable_id,type_name)
                rendered=print_simplex(graph_to_program(self.graph))
                self.assertIn(f'var converted_{index} = {initializer}',rendered)
                self.assertEqual(parse_simplex(rendered).diagnostics,[])

    def test_type_change_rewrites_incompatible_assignment_values(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        local=next(symbol for symbol in self.graph.variables.values() if symbol.name=='shared' and symbol.owner_function_id==first.id)
        change_variable_type(self.graph,local.id,'Bool')
        rendered=print_simplex(graph_to_program(self.graph))
        first_source=rendered.split('def first()',1)[1].split('def second()',1)[0]
        self.assertIn('var shared = false',first_source)
        self.assertIn('shared = false',first_source)
        self.assertNotIn('shared = Bool',first_source)
        self.assertEqual(parse_simplex(rendered).diagnostics,[])

    def test_type_change_preserves_expression_subtrees_used_by_other_nodes(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        local=next(symbol for symbol in self.graph.variables.values() if symbol.name=='shared' and symbol.owner_function_id==first.id)
        setter=next(node for node in first.nodes.values() if node.kind=='local_var_set' and node.fields.get('variable_id')==local.id)
        value_cast=child(first,setter.id,'value');binary=child(first,value_cast.id,'value')
        observer_id=add_variable(self.graph,'observer','Int','var','local',first.id)
        connect_data(self.graph,binary.id,self.graph.variables[observer_id].declaration_node_id,'value',0)
        change_variable_type(self.graph,local.id,'Bool')
        self.assertIn(binary.id,self.graph.all_nodes())
        self.assertEqual(child(first,self.graph.variables[observer_id].declaration_node_id,'value').id,binary.id)
        validate_graph(self.graph)

    def test_cross_function_local_binding_is_rejected(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        second=next(section for section in self.graph.sections if section.function=='second')
        local=next(symbol for symbol in self.graph.variables.values() if symbol.name=='shared' and symbol.owner_function_id==first.id)
        read=add_node(self.graph,second.id,'identifier',0,0,attach=False)
        with self.assertRaises(ProjectError):bind_variable_node(self.graph,read,local.id)

    def test_delete_referenced_variable_is_rejected_then_unreferenced_delete_works(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        local=next(symbol for symbol in self.graph.variables.values() if symbol.name=='shared' and symbol.owner_function_id==first.id)
        with self.assertRaises(ProjectError):delete_variable(self.graph,local.id)
        standalone=add_variable(self.graph,'temporary','Int','var','local',first.id)
        delete_variable(self.graph,standalone)
        self.assertNotIn(standalone,self.graph.variables)

    def test_deleting_referenced_declaration_node_is_rejected_without_partial_removal(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        local=next(symbol for symbol in self.graph.variables.values() if symbol.name=='shared' and symbol.owner_function_id==first.id)
        with self.assertRaises(ProjectError):
            delete_nodes(self.graph,[local.declaration_node_id])
        self.assertIn(local.id,self.graph.variables)
        self.assertIn(local.declaration_node_id,self.graph.all_nodes())
        validate_graph(self.graph)

    def test_deleting_unreferenced_declaration_node_removes_symbol(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        variable_id=add_variable(self.graph,'temporary_node_delete','Int','var','local',first.id)
        declaration=self.graph.variables[variable_id].declaration_node_id
        delete_nodes(self.graph,[declaration])
        self.assertNotIn(variable_id,self.graph.variables)
        self.assertNotIn(declaration,self.graph.all_nodes())

    def test_deleting_function_removes_its_local_symbols(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        local_ids={symbol.id for symbol in self.graph.variables.values() if symbol.owner_function_id==first.id}
        self.assertTrue(local_ids)
        delete_nodes(self.graph,[first.id])
        self.assertNotIn(first.id,{section.id for section in self.graph.sections})
        self.assertFalse(local_ids & set(self.graph.variables))

    def test_variable_library_nodes_bind_to_existing_symbols(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        global_symbol=next(symbol for symbol in self.graph.variables.values() if symbol.name=='global_value')
        local_symbol=next(symbol for symbol in self.graph.variables.values() if symbol.name=='shared' and symbol.owner_function_id==first.id)
        global_set=add_node(self.graph,first.id,'global_var_set',0,300)
        local_read=add_node(self.graph,first.id,'local_var_read',0,450,attach=False)
        bind_variable_node(self.graph,global_set,global_symbol.id)
        bind_variable_node(self.graph,local_read,local_symbol.id)
        source=print_simplex(graph_to_program(self.graph))
        self.assertIn('global_value = 0',source)
        self.assertIn('Int shared',source)

    def test_declaration_added_from_node_library_joins_registry(self):
        first=next(section for section in self.graph.sections if section.function=='first')
        declaration=add_node(self.graph,first.id,'local_variable',0,600)
        node=self.graph.all_nodes()[declaration]
        self.assertIn(node.fields['variable_id'],self.graph.variables)


if __name__=='__main__':
    unittest.main()
