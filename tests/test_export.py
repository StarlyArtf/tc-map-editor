from pathlib import Path
import tempfile
import unittest
from tclevel.codec import CircuitData,decode_circuit,encode_circuit
from tclevel.project import Project,ProjectError
from tclevel.circuit import CircuitDocument
from tclevel.exporting import export_campaign,apply_unlock_rule,reference_impact,rename_level,delete_level


def unlock_value(doc,completed):
    values={};links={}
    for wire in doc.data.wires:
        start,end=wire.points[0],wire.points[-1]
        links.setdefault(start,set()).add(end);links.setdefault(end,set()).add(start)
    def put(point,value):
        pending=[point];seen=set()
        while pending:
            p=pending.pop()
            if p in seen:continue
            seen.add(p);values[p]=value;pending.extend(links.get(p,()))
    for component in doc.data.components:
        if component.kind in {2,59}:
            p=doc.pin(component.permanent_id,'out',0)
            put((p.x,p.y),True if component.kind==2 else component.user_label in completed)
    for _ in range(len(doc.data.components)):
        for component in doc.data.components:
            if component.kind not in {4,7}:continue
            a=doc.pin(component.permanent_id,'in',0);b=doc.pin(component.permanent_id,'in',1);p=doc.pin(component.permanent_id,'out',0)
            if (a.x,a.y) in values and (b.x,b.y) in values:
                put((p.x,p.y),(values[(a.x,a.y)] and values[(b.x,b.y)]) if component.kind==4 else (values[(a.x,a.y)] or values[(b.x,b.y)]))
    target=next(c for c in doc.data.components if c.kind==59 and c.user_label=='target');p=doc.pin(target.permanent_id,'in',0)
    return values.get((p.x,p.y))


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);source=self.root/'source'
        for identifier in ['main','a','b','target']:
            folder=source/identifier;folder.mkdir(parents=True)
            (folder/'meta.txt').write_text('kind = misc\nsize = 700\nno_controls = true\n' if identifier=='main' else 'kind = combinational\nsize = 64\ncomponents_available = [com_on: -1]\n',encoding='utf-8')
            (folder/'circuit.data').write_bytes(encode_circuit(CircuitData()))
        (source/'shared.bin').write_bytes(b'shared-data')
        self.project=Project.create(source,self.root/'project')

    def tearDown(self):self.tmp.cleanup()

    def map(self):return CircuitDocument(decode_circuit(self.project.read_file('main','circuit.data')))
    def save_map(self,doc):self.project.write_file('main','circuit.data',encode_circuit(doc.data))

    def test_all_four_unlock_rules_generate_real_vanilla_logic(self):
        for rule,parents,expected in [('always',[],2),('single',['a'],None),('all',['a','b'],4),('any',['a','b'],7)]:
            with self.subTest(rule=rule):
                doc=self.map();apply_unlock_rule(doc,'target',rule,parents)
                kinds=[c.kind for c in doc.data.components]
                self.assertTrue(all(k in {2,4,7,59} for k in kinds))
                if expected:self.assertIn(expected,kinds)
                self.assertTrue(doc.data.wires)
                self.assertFalse(doc.validate())
                self.assertEqual(len(decode_circuit(encode_circuit(doc.data)).components),len(doc.data.components))
                for completed in [set(),{'a'},{'b'},{'a','b'}]:
                    expected_value=True if rule=='always' else ('a' in completed if rule=='single' else ({'a','b'}<=completed if rule=='all' else bool({'a','b'}&completed)))
                    self.assertEqual(unlock_value(doc,completed),expected_value,(rule,completed))

    def test_export_preserves_all_resources_and_refuses_source_and_project_targets(self):
        output=self.root/'export';export_campaign(self.project,output)
        self.assertEqual((output/'shared.bin').read_bytes(),b'shared-data')
        self.assertFalse((output/'project.tclevel.json').exists())
        for target in [self.root/'source',self.project.campaign,self.project.root/'nested']:
            with self.assertRaises(ProjectError):export_campaign(self.project,target)

    def test_export_can_use_existing_empty_folder(self):
        output=self.root/'empty-export';output.mkdir()
        export_campaign(self.project,output)
        self.assertTrue((output/'main/circuit.data').is_file())

    def test_rename_and_confirmed_delete_update_real_map_references(self):
        doc=self.map();apply_unlock_rule(doc,'target','single',['a']);self.save_map(doc)
        self.assertTrue(reference_impact(self.project,'a'))
        original=self.project.read_file('main','circuit.data')
        with self.assertRaises(ProjectError):rename_level(self.project,'a','renamed')
        self.assertEqual(self.project.read_file('main','circuit.data'),original)
        rename_level(self.project,'a','renamed',confirmed=True)
        self.assertTrue(any(c.user_label=='renamed' for c in self.map().data.components))
        with self.assertRaises(ProjectError):delete_level(self.project,'renamed')
        delete_level(self.project,'renamed',confirmed=True)
        self.assertFalse(any(c.user_label=='renamed' for c in self.map().data.components))
        self.assertFalse((self.project.campaign/'renamed').exists())

    def test_recovery_restores_removed_map_references(self):
        doc=self.map();apply_unlock_rule(doc,'target','single',['a']);self.save_map(doc)
        original=self.project.read_file('main','circuit.data')
        recovery,_=delete_level(self.project,'a',confirmed=True)
        self.project.restore_level(recovery.name)
        self.assertEqual(self.project.read_file('main','circuit.data'),original)


if __name__=='__main__':unittest.main()
