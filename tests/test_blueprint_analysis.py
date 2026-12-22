import unittest
from tclevel.blueprint.model import BlueprintDocument,Graph,Node,Edge,Variable,new_id
from tclevel.blueprint.analysis import analyze
from tclevel.blueprint.context import build_blueprint_context
from tclevel.codec import CircuitData
from tclevel.ui_layout import UILayoutDocument

def graph_document(*nodes):
    entry=Node('entry','entry_check');ret=Node('ret','return_result',{'result':'pass'})
    g=Graph('check','check_output','entry',{n.id:n for n in (entry,ret)+nodes},[Edge('start',('entry','exec'),('ret','exec'))])
    return BlueprintDocument(graphs={'check':g})

def connect(g,source,source_port,target,target_port):
    g.edges.append(Edge(new_id(),(source,source_port),(target,target_port)))

class BlueprintAnalysisTests(unittest.TestCase):
    def setUp(self):self.context=build_blueprint_context('test',CircuitData(),UILayoutDocument.parse(''))
    def codes(self,doc):return [d.code for d in analyze(doc,self.context).diagnostics if d.severity=='error']
    def test_u8_to_u16_requires_convert(self):
        doc=graph_document(Node('a','const',{'type':'U8','value':1}),Node('b','arithmetic',{'type':'U16','op':'+'}))
        g=doc.graphs['check'];g.nodes['ret'].kind='set_error';connect(g,'b','value','ret','text');connect(g,'a','value','b','a')
        self.assertIn('TYPE_MISMATCH',self.codes(doc))
    def test_bool_is_not_integer(self):
        doc=graph_document(Node('a','const',{'type':'Bool','value':1}))
        g=doc.graphs['check'];g.nodes['ret'].kind='branch';connect(g,'a','value','ret','condition')
        self.assertIn('INVALID_CONSTANT',self.codes(doc))
    def test_reachable_return_required(self):
        doc=graph_document();doc.graphs['check'].edges.clear()
        self.assertIn('MISSING_RETURN',self.codes(doc))
    def test_data_cycle_rejected(self):
        doc=graph_document(Node('a','to_text'),Node('b','reroute',{'type':'Int'}));g=doc.graphs['check']
        g.nodes['ret'].kind='set_error';connect(g,'a','value','ret','text');connect(g,'b','value','a','value');connect(g,'b','value','b','value')
        self.assertIn('DATA_CYCLE',self.codes(doc))
    def test_execution_back_edge_rejected(self):
        doc=graph_document();g=doc.graphs['check'];g.nodes['ret'].kind='local_set'
        g.variables['v']=Variable('v','x');g.nodes['ret'].properties={'variable':'v'}
        connect(g,'ret','exec','ret','exec')
        self.assertIn('EXEC_CYCLE',self.codes(doc))
    def test_unpaired_merge_rejected(self):
        doc=graph_document();g=doc.graphs['check'];g.nodes['ret'].kind='merge';g.nodes['ret'].properties={'branch':'missing'}
        g.edges[0].target=('ret','true')
        self.assertIn('INVALID_MERGE',self.codes(doc))
    def test_cross_branch_jump_rejected(self):
        doc=self.branch_doc();g=doc.graphs['check'];connect(g,'left','exec','right','exec')
        self.assertIn('CROSS_BRANCH',self.codes(doc))
    def branch_doc(self):
        doc=graph_document(Node('branch','branch',{'merge':'join','condition':True}),Node('join','merge',{'branch':'branch'}),
            Node('left','local_set',{'variable':'v','value':1}),Node('right','local_set',{'variable':'v','value':2}))
        g=doc.graphs['check'];g.variables['v']=Variable('v','value');g.edges=[]
        connect(g,'entry','exec','branch','exec');connect(g,'branch','true','left','exec');connect(g,'branch','false','right','exec')
        connect(g,'left','exec','join','true');connect(g,'right','exec','join','false');connect(g,'join','exec','ret','exec')
        return doc
    def test_one_branch_assignment_not_definite(self):
        doc=self.branch_doc();g=doc.graphs['check']
        g.nodes['decl']=Node('decl','local_declare',{'variable':'v'});g.edges[0].target=('decl','exec');connect(g,'decl','exec','branch','exec')
        g.nodes['right'].kind='comment';g.edges=[e for e in g.edges if e.target[0]!='right' and e.source[0]!='right'];connect(g,'branch','false','join','false')
        g.nodes['ret'].kind='set_error';g.nodes['read']=Node('read','local_read',{'variable':'v'});g.nodes['text']=Node('text','to_text',{'from_type':'Int'})
        connect(g,'read','value','text','value');connect(g,'text','value','ret','text')
        self.assertIn('UNINITIALIZED_LOCAL',self.codes(doc))
    def test_read_after_set_uses_latest_value(self):
        doc=self.branch_doc();g=doc.graphs['check'];g.nodes['decl']=Node('decl','local_declare',{'variable':'v','value':0})
        g.edges[0].target=('decl','exec');connect(g,'decl','exec','branch','exec')
        self.assertIsNotNone(analyze(doc,self.context).program)
    def test_input_graph_rejects_ui_effect(self):
        doc=graph_document();g=doc.graphs['check'];g.function='get_input';g.nodes['entry'].kind='entry_input';g.nodes['ret'].kind='set_error';g.nodes['ret'].properties={'text':'error'}
        self.assertIn('ILLEGAL_EFFECT',self.codes(doc))
    def test_nested_branches_and_data_fanout(self):
        doc=graph_document(Node('outer','branch'),Node('inner','branch'),Node('condition','const',{'type':'Bool','value':True}),
            Node('win','return_result',{'result':'win'}),Node('fail','return_result',{'result':'fail'}))
        g=doc.graphs['check'];g.edges=[]
        for args in [('entry','exec','outer','exec'),('outer','true','inner','exec'),('outer','false','fail','exec'),
            ('inner','true','win','exec'),('inner','false','ret','exec'),('condition','value','outer','condition'),('condition','value','inner','condition')]:connect(g,*args)
        self.assertEqual(self.codes(doc),[]);self.assertIsNotNone(analyze(doc,self.context).program)

    def test_unused_disabled_missing_io_binding_does_not_block_program(self):
        node=Node('unused','input_field',{'binding':{'component_id':999,'direction':'in'}});node.disabled=True
        doc=graph_document(node);self.assertEqual(self.codes(doc),[])

if __name__=='__main__':unittest.main()
