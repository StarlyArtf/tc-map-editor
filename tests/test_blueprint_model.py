import copy
import json
import unittest
from tclevel.blueprint.model import (BlueprintDocument,Graph,Node,Edge,Variable,
    UnsupportedBlueprint,load_blueprint,dump_blueprint,semantic_fingerprint)
from tclevel.blueprint.history import BlueprintHistory
from tclevel.blueprint.registry import node_definition


def sample():
    graph=Graph('g','get_input','e',nodes={'e':Node('e','entry_input'),
        'r':Node('r','return_input')},edges=[Edge('w',('e','exec'),('r','exec'))],
        variables={'v':Variable('v','值','U8')})
    return BlueprintDocument(graphs={'g':graph})


class BlueprintModelTests(unittest.TestCase):
    def test_roundtrip_stable_ids(self):
        doc=sample();restored=load_blueprint(dump_blueprint(doc))
        self.assertEqual(restored,doc)
        self.assertEqual(restored.graphs['g'].edges[0].source,('e','exec'))
        self.assertEqual(node_definition('return_input').title,'返回输入')
    def test_unknown_version_preserves_bytes(self):
        raw=dump_blueprint(sample()).replace(b'"format_version": 1',b'"format_version": 8')
        result=load_blueprint(raw)
        self.assertIsInstance(result,UnsupportedBlueprint);self.assertEqual(result.raw_bytes,raw)
        raw=json.loads(dump_blueprint(sample()));raw['graphs']['g']['nodes']['e']['kind']='future'
        data=json.dumps(raw).encode();self.assertEqual(load_blueprint(data).raw_bytes,data)
    def test_duplicate_ids_and_malformed_endpoints_rejected(self):
        doc=sample();doc.graphs['g'].nodes['r'].id='e'
        with self.assertRaises(ValueError):dump_blueprint(doc)
        doc=sample();doc.graphs['g'].edges[0].source=('missing','exec')
        with self.assertRaises(ValueError):load_blueprint(dump_blueprint(doc))
    def test_view_does_not_change_semantic_fingerprint(self):
        doc=sample();before=semantic_fingerprint(doc)
        doc.graphs['g'].nodes['e'].x=900;doc.graphs['g'].view={'zoom':2}
        doc.generation={'script_digest':'cached'}
        self.assertEqual(semantic_fingerprint(doc),before)
        doc.graphs['g'].nodes['e'].properties['changed']=True
        self.assertNotEqual(semantic_fingerprint(doc),before)
    def test_grouped_delete_one_undo(self):
        doc=sample();before=copy.deepcopy(doc);history=BlueprintHistory(doc)
        with history.transaction('删除'):
            doc.graphs['g'].nodes.clear();doc.graphs['g'].edges.clear();doc.graphs['g'].entry=None
        self.assertEqual(len(history.past),1);history.undo();self.assertEqual(doc,before)
        history.redo();self.assertFalse(doc.graphs['g'].nodes)
    def test_empty_edit_keeps_redo(self):
        doc=sample();h=BlueprintHistory(doc)
        h.apply('移动',lambda: setattr(doc.graphs['g'].nodes['e'],'x',3));h.undo()
        self.assertFalse(h.apply('无修改',lambda:None));self.assertEqual(len(h.future),1)
    def test_failed_edit_rolls_back(self):
        doc=sample();h=BlueprintHistory(doc);before=copy.deepcopy(doc)
        def invalid():doc.graphs.clear();raise ValueError('fail')
        with self.assertRaises(ValueError):h.apply('invalid',invalid)
        self.assertEqual(doc,before);self.assertEqual(h.past,[])


if __name__=='__main__':unittest.main()
