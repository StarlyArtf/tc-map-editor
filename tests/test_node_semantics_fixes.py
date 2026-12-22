import copy
from game_fixture import GAME
import unittest
from tclevel.logic_graph import program_to_graph,graph_to_program,load_graph_document,_infer_graph_type
from tclevel.simplex_syntax import parse_simplex
from tclevel.simplex_printer import print_simplex
from tclevel.project import ProjectError
from tclevel.logic_authoring import (add_node,add_variable,bind_variable_node,child,children,connect_data,connect_exec,disconnect_data,duplicate_nodes,set_struct_fields,rename_variable,library_templates)

SOURCE='''type Packet Struct { count: Int, flag: Bool }
var counter = 0
def next_value() Int { counter += 1\nreturn counter }
def helper(text: Str, enabled: Bool) Str { return text }
def get_input(cycle: Int) Input { return Input {} }
def check_output(cycle: Int, input: Input, output: Output) TestResult {
 var value = 0
 var other = 0
 return pass
}
'''


class NodeModelFixTests(unittest.TestCase):
    def setUp(self):
        self.graph=program_to_graph(parse_simplex(SOURCE).program)
        self.section=next(s for s in self.graph.sections if s.function=='check_output')
    def source(self):return print_simplex(graph_to_program(self.graph))
    def test_result_type_generates_real_cast_and_survives_serialization(self):
        node=add_node(self.graph,self.section.id,'binary',attach=False)
        target=next(n for n in self.section.nodes.values() if n.kind=='var')
        edge=next(e for e in children(self.section,target.id) if e.role=='value')
        connect_data(self.graph,node,target.id,'value',edge.ordinal)
        self.section.nodes[node].fields['type']='U8'
        source=self.source();self.assertIn('U8 (0 + 0)',source)
        self.assertEqual(source,print_simplex(graph_to_program(load_graph_document(self.graph.dump_bytes()))))
    def test_source_edit_removing_cast_does_not_restore_old_binary_override(self):
        source='def run() Int {return 1 + 2}\n'
        graph=program_to_graph(parse_simplex(source).program);binary=next(n for n in graph.all_nodes().values() if n.kind=='binary');binary.fields['type']='U8'
        changed=program_to_graph(parse_simplex(source.replace('1 + 2','3 + 4')).program,previous=graph)
        self.assertNotIn('U8',print_simplex(graph_to_program(changed)))
    def test_bound_assignment_rejects_overriding_selector_target(self):
        target=add_node(self.graph,self.section.id,'global_var_set',attach=True)
        symbol=next(v for v in self.graph.variables.values() if v.name=='counter');bind_variable_node(self.graph,target,symbol.id)
        value=add_node(self.graph,self.section.id,'number',attach=False);before=self.source()
        edge=next(e for e in children(self.section,target) if e.role=='target')
        with self.assertRaises(ProjectError):connect_data(self.graph,value,target,'target',edge.ordinal)
        self.assertEqual(self.source(),before)
    def test_struct_field_connection_preserves_field_wrapper(self):
        struct=add_node(self.graph,self.section.id,'struct',attach=False)
        set_struct_fields(self.graph,struct,'Packet',[('Int','count','0'),('Bool','flag','false')])
        value=add_node(self.graph,self.section.id,'number',attach=False);self.section.nodes[value].fields['value']='42'
        field_edge=next(e for e in children(self.section,struct) if e.role=='field')
        connect_data(self.graph,value,struct,'field',field_edge.ordinal)
        self.assertEqual(self.section.nodes[field_edge.target].kind,'field')
        self.assertEqual(child(self.section,field_edge.target,'value').id,value)
    def test_struct_property_apply_preserves_existing_wire_and_shared_producer(self):
        struct=add_node(self.graph,self.section.id,'struct',attach=False)
        set_struct_fields(self.graph,struct,'Packet',[('Int','count','0'),('Bool','flag','false')])
        value=add_node(self.graph,self.section.id,'number',attach=False);self.section.nodes[value].fields['value']='42'
        connect_data(self.graph,value,struct,'field',0)
        target=next(n for n in self.section.nodes.values() if n.kind=='var');edge=next(e for e in children(self.section,target.id) if e.role=='value')
        connect_data(self.graph,value,target.id,'value',edge.ordinal)
        set_struct_fields(self.graph,struct,'Packet',[('Int','count','42'),('Bool','flag','true')])
        field=child(self.section,struct,'field');self.assertEqual(child(self.section,field.id,'value').id,value)
        self.assertEqual(child(self.section,target.id,'value').id,value)
    def test_delete_connected_value_restores_original_typed_default(self):
        from tclevel.logic_authoring import delete_nodes
        target=add_node(self.graph,self.section.id,'concat',attach=False);producer=add_node(self.graph,self.section.id,'string',attach=False)
        connect_data(self.graph,producer,target,'left',0);delete_nodes(self.graph,[producer])
        self.assertEqual(child(self.section,target,'left').kind,'string')
    def test_effectful_call_cannot_be_inserted_under_already_shared_expression(self):
        binary=add_node(self.graph,self.section.id,'binary',attach=False)
        for target in [n for n in self.section.nodes.values() if n.kind=='var']:
            edge=next(e for e in children(self.section,target.id) if e.role=='value');connect_data(self.graph,binary,target.id,'value',edge.ordinal)
        call=add_node(self.graph,self.section.id,'call',attach=False)
        child(self.section,call,'callee').fields['name']='next_value'
        with self.assertRaises(ProjectError):connect_data(self.graph,call,binary,'left',0)
    def test_array_embedded_call_cannot_fan_out(self):
        from tclevel.logic_authoring import set_array_values
        array=add_node(self.graph,self.section.id,'array',attach=False);set_array_values(self.graph,array,['next_value()'])
        targets=[n for n in self.section.nodes.values() if n.kind=='var']
        edge=next(e for e in children(self.section,targets[0].id) if e.role=='value');connect_data(self.graph,array,targets[0].id,'value',edge.ordinal)
        edge=next(e for e in children(self.section,targets[1].id) if e.role=='value')
        with self.assertRaises(ProjectError):connect_data(self.graph,array,targets[1].id,'value',edge.ordinal)
    def test_disconnect_restores_input_structure_after_save_and_reopen(self):
        section=next(s for s in self.graph.sections if s.function=='get_input');target=next(n for n in section.nodes.values() if n.kind=='return')
        producer=add_node(self.graph,section.id,'struct',attach=False);edge=next(e for e in children(section,target.id) if e.role=='value')
        connect_data(self.graph,producer,target.id,'value',edge.ordinal)
        self.graph=load_graph_document(self.graph.dump_bytes());section=self.graph.section_for_node(target.id)
        disconnect_data(self.graph,producer,target.id,'value',edge.ordinal)
        self.assertEqual(child(section,target.id,'value').kind,'struct_literal')
        self.assertIn('return Input {}',self.source())
    def test_disconnect_restores_string_default_instead_of_zero(self):
        target=add_node(self.graph,self.section.id,'concat',attach=False);producer=add_node(self.graph,self.section.id,'string',attach=False)
        connect_data(self.graph,producer,target,'left',0);disconnect_data(self.graph,producer,target,'left',0)
        self.assertEqual(child(self.section,target,'left').kind,'string')
    def test_copy_declaration_gets_new_name_and_symbol(self):
        node=next(n for n in self.section.nodes.values() if n.kind=='var');copy_id=duplicate_nodes(self.graph,[node.id])[0]
        original=self.section.nodes[node.id];duplicate=self.section.nodes[copy_id]
        self.assertNotEqual(original.fields['variable_id'],duplicate.fields['variable_id'])
        self.assertNotEqual(original.fields['name'],duplicate.fields['name'])
        rename_variable(self.graph,duplicate.fields['variable_id'],'copied_value')
        self.assertEqual(original.fields['name'],'value');self.assertIn('var copied_value = 0',self.source())
    def test_copy_group_preserves_shared_producers_and_remaps_copied_reads(self):
        value=next(n for n in self.section.nodes.values() if n.kind=='var' and n.fields['name']=='value')
        read=add_node(self.graph,self.section.id,'local_var_read',attach=False);bind_variable_node(self.graph,read,value.fields['variable_id'])
        copies=duplicate_nodes(self.graph,[value.id,read]);new_value=self.section.nodes[copies[0]];new_read=self.section.nodes[copies[1]]
        self.assertEqual(new_read.fields['variable_id'],new_value.fields['variable_id'])
        self.assertNotEqual(new_read.fields['variable_id'],value.fields['variable_id'])
    def test_global_let_stays_let_after_roundtrip(self):
        variable=add_variable(self.graph,'stable','Int','let','global')
        self.assertIn('let stable = Int 0',self.source())
        rebuilt=program_to_graph(graph_to_program(self.graph))
        self.assertEqual(next(v for v in rebuilt.variables.values() if v.name=='stable').storage,'let')
    def test_global_duplicate_name_is_rejected(self):
        with self.assertRaises(ProjectError):add_variable(self.graph,'counter','Int','var','global')
    def test_local_variable_template_uses_unique_default_name(self):
        first=add_node(self.graph,self.section.id,'local_variable',attach=False);second=add_node(self.graph,self.section.id,'local_variable',attach=False)
        names=[self.section.nodes[x].fields['name'] for x in [first,second]]
        self.assertEqual(len(set(names+['value','other'])),4)
    def test_self_execution_connection_is_rejected_without_reordering(self):
        node=next(n for n in self.section.nodes.values() if n.kind=='var');before=self.source()
        with self.assertRaises(ProjectError):connect_exec(self.graph,node.id,'next',node.id)
        self.assertEqual(self.source(),before)
    def test_effectful_call_fanout_requires_explicit_saved_result(self):
        call=add_node(self.graph,self.section.id,'call',attach=False);child(self.section,call,'callee').fields['name']='next_value'
        from tclevel.logic_authoring import set_call_argument_count
        set_call_argument_count(self.graph,call,0)
        targets=[n for n in self.section.nodes.values() if n.kind=='var']
        edge=next(e for e in children(self.section,targets[0].id) if e.role=='value');connect_data(self.graph,call,targets[0].id,'value',edge.ordinal)
        edge=next(e for e in children(self.section,targets[1].id) if e.role=='value')
        with self.assertRaisesRegex(ProjectError,'保存|缓存|执行'):connect_data(self.graph,call,targets[1].id,'value',edge.ordinal)
    def test_result_node_is_test_result_and_uses_dedicated_choices(self):
        node=add_node(self.graph,self.section.id,'result',attach=False)
        self.assertEqual(self.section.nodes[node].kind,'test_result')
        self.assertEqual(_infer_graph_type(self.graph,self.section,node,self.graph.variables),'TestResult')
    def test_enum_template_defaults_are_native_compatible(self):
        template=next(t for t in library_templates() if t.key=='enum_type')
        self.assertIn('Enum[first, second]',template.source)
    def test_enum_value_uses_native_unqualified_member_with_explicit_type(self):
        add_node(self.graph,self.section.id,'enum_type',attach=True)
        identity=add_node(self.graph,self.section.id,'enum_value',attach=False)
        node=self.section.nodes[identity]
        self.assertEqual(node.fields['type'],'CustomEnum');self.assertEqual(child(self.section,identity,'value').fields['name'],'first')
        from tclevel.logic_authoring import set_enum_value
        set_enum_value(self.graph,identity,'CustomEnum','second')
        self.assertEqual(child(self.section,identity,'value').fields['name'],'second')
        with self.assertRaises(ProjectError):set_enum_value(self.graph,identity,'CustomEnum','missing')
    def test_shadowed_locals_resolve_to_the_correct_block_symbol(self):
        source='def f() Int {\nvar value = 1\nif true {var value = 2\nvalue += 1}\nreturn value\n}\n'
        graph=program_to_graph(parse_simplex(source).program);section=graph.sections[0]
        outer=next(n for n in section.nodes.values() if n.kind=='var' and child(section,n.id,'value').fields.get('value')=='1')
        result=next(n for n in section.nodes.values() if n.kind=='return');read=child(section,result.id,'value')
        self.assertEqual(read.fields['variable_id'],outer.fields['variable_id'])
    def test_explicit_call_result_evaluates_once_and_fans_out_reads(self):
        call=add_node(self.graph,self.section.id,'call_result',attach=True)
        child(self.section,child(self.section,call,'value').id,'callee').fields['name']='next_value'
        connect_exec(self.graph,self.section.id,'next',call)
        for target in [n for n in self.section.nodes.values() if n.kind=='var' and n.fields.get('name') in {'value','other'}]:
            edge=next(e for e in children(self.section,target.id) if e.role=='value');connect_data(self.graph,call,target.id,'value',edge.ordinal)
        body=self.source().split('def check_output',1)[1]
        self.assertEqual(body.count('next_value()'),1);self.assertIn('var result = next_value()',body)
        self.assertIn('var value = result',body);self.assertIn('var other = result',body)
        from tclevel.logic_validation import validate_semantics
        validate_semantics(self.graph)
    def test_nested_function_parameter_shadows_captured_local(self):
        graph=program_to_graph(parse_simplex('def outer() Int {var value = 1\ndef inner(value: Int) Int {return value}\nreturn inner(2)}').program)
        section=graph.sections[0];nested=next(n for n in section.nodes.values() if n.kind=='function')
        block=child(section,nested.id,'body');result=next(section.nodes[e.target] for e in children(section,block.id) if section.nodes[e.target].kind=='return')
        read=child(section,result.id,'value');self.assertNotIn('variable_id',read.fields)
    def test_fixed_cast_enum_and_saved_result_compile_natively(self):
        from pathlib import Path
        if not (GAME/'compile.dll').is_file():self.skipTest('original compiler unavailable')
        from tclevel.simplex import check_source
        from tclevel.logic_authoring import synchronize_metadata
        from tclevel.logic_validation import validate_semantics
        source='var counter=0\ndef next_value() Int {counter += 1\nreturn counter}\ndef run() Int {var a=0\nvar b=0\nreturn a+b}\nvar answer=run()\n'
        graph=program_to_graph(parse_simplex(source).program);section=next(s for s in graph.sections if s.function=='run')
        call=add_node(graph,section.id,'call_result',attach=False);child(section,child(section,call,'value').id,'callee').fields['name']='next_value'
        connect_exec(graph,section.id,'next',call);synchronize_metadata(graph)
        for target in [n for n in section.nodes.values() if n.kind=='var' and n.fields['name'] in {'a','b'}]:connect_data(graph,call,target.id,'value',0)
        add_node(graph,section.id,'enum_type',attach=True);enum=add_node(graph,section.id,'enum_value',attach=False)
        target=add_node(graph,section.id,'var',attach=True);connect_data(graph,enum,target,'value',0)
        binary=next(n for n in section.nodes.values() if n.kind=='binary');binary.fields['type']='U8'
        validate_semantics(graph);source=print_simplex(graph_to_program(graph));self.assertEqual(source.count('next_value()'),2) # declaration and invocation
        checked=check_source(source,'',GAME,entry=False);self.assertEqual(checked.status,'ok',checked.diagnostics)
