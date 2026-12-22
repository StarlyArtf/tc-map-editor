import copy
import unittest
from tclevel.codec import CircuitData,Component
from tclevel.ui_layout import UILayoutDocument
from tclevel.blueprint.context import build_blueprint_context
from tclevel.blueprint.compiler import compile_blueprint
from tclevel.blueprint.templates import make_empty_blueprint,make_adder_blueprint

def adder_context():
    circuit=CircuitData(components=[Component(61,permanent_id=1,user_label='A',word_size=8),Component(61,permanent_id=2,user_label='B',word_size=8),Component(69,permanent_id=3,user_label='Result',word_size=8)])
    ui=UILayoutDocument.parse('[table id="values"]\n"期望", "0"\n"实际", "0"\n[/table]')
    return circuit,build_blueprint_context('adder',circuit,ui)

class BlueprintCompilerTests(unittest.TestCase):
    def test_u8_addition_emits_explicit_truncation(self):
        _,ctx=adder_context();doc=make_adder_blueprint(ctx,1,2,3,'values');result=compile_blueprint(doc,ctx)
        self.assertIsNotNone(result.source,result.diagnostics);self.assertIn('U8 (',result.source)
        self.assertIn('ui_set_text("values[0][1]"',result.source)
        self.assertIn('result_is_z',result.source);self.assertIn('return win',result.source)
        self.assertIn('"[Z]"',result.source)
    def test_deterministic_and_positions_do_not_change_source(self):
        _,ctx=adder_context();doc=make_empty_blueprint(ctx);first=compile_blueprint(doc,ctx)
        for g in doc.graphs.values():
            for n in g.nodes.values():n.x+=431;n.y-=124
        doc.generation={'old':'ignored'}
        self.assertEqual(compile_blueprint(doc,ctx).source,first.source)
        self.assertTrue(first.spans)
    def test_strings_cannot_inject_code(self):
        from tclevel.blueprint.model import Node,Edge,new_id
        _,ctx=adder_context();doc=make_empty_blueprint(ctx);g=next(g for g in doc.graphs.values() if g.function=='check_output')
        ret=next(n for n in g.nodes.values() if n.kind=='return_result');entry=g.nodes[g.entry]
        node=Node(new_id(),'set_error',{'text':'中文 " }\nreturn win\n{ backtick `'})
        g.nodes[node.id]=node;g.edges=[Edge(new_id(),(entry.id,'exec'),(node.id,'exec')),Edge(new_id(),(node.id,'exec'),(ret.id,'exec'))]
        result=compile_blueprint(doc,ctx);self.assertIsNotNone(result.source)
        self.assertIn('\\nreturn win\\n',result.source);self.assertIn('\\"',result.source)
        span=next(s for s in result.spans if s.node_id==node.id);self.assertEqual(span.start_line,span.end_line)
    def test_unsupported_literal_backslash_is_diagnostic(self):
        from tclevel.blueprint.compiler import string_literal
        with self.assertRaisesRegex(ValueError,'反斜杠'):string_literal('a\\b')
    def test_bad_graph_has_no_source(self):
        _,ctx=adder_context();doc=make_empty_blueprint(ctx);next(iter(doc.graphs.values())).edges.clear()
        self.assertIsNone(compile_blueprint(doc,ctx).source)
    def test_branch_local_assignments_print_in_order(self):
        from tclevel.blueprint.model import Node,Edge,Variable,new_id
        _,ctx=adder_context();doc=make_empty_blueprint(ctx);g=next(g for g in doc.graphs.values() if g.function=='check_output')
        ret=next(n for n in g.nodes.values() if n.kind=='return_result');g.variables['v']=Variable('v','any user name')
        nodes=[Node('d','local_declare',{'variable':'v','value':1}),Node('s','local_set',{'variable':'v','value':2}),Node('u','set_error'),Node('read','local_read',{'variable':'v'}),Node('txt','to_text',{'from_type':'Int'})]
        g.nodes.update({n.id:n for n in nodes});g.edges=[]
        for a,ap,b,bp in [(g.entry,'exec','d','exec'),('d','exec','s','exec'),('s','exec','u','exec'),('u','exec',ret.id,'exec'),('read','value','txt','value'),('txt','value','u','text')]:g.edges.append(Edge(new_id(),(a,ap),(b,bp)))
        result=compile_blueprint(doc,ctx);self.assertIsNotNone(result.source,result.diagnostics)
        self.assertLess(result.source.index('= 1'),result.source.index('= 2'));self.assertLess(result.source.index('= 2'),result.source.index('set_error'))

if __name__=='__main__':unittest.main()
