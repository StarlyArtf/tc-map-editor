from pathlib import Path
import tempfile
import unittest

from tclevel.exporting import export_campaign
from tclevel.metadata import MetaDocument,NativeMap,Symbol,ParseError
from tclevel.project import Project


class MinimalComponentMenuTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.project=Project.create_blank(self.root/'project')

    def metadata(self,identifier):
        return MetaDocument.parse(self.project.read_file(identifier,'meta.txt').decode('utf-8-sig'))

    def write_metadata(self,identifier,metadata):
        self.project.write_file(identifier,'meta.txt',metadata.render().encode('utf-8'))

    def assert_basic_budget(self,metadata):
        self.assertEqual(metadata.get('modify_component_budget'),{'com_off':-1,'com_on':-1})

    def legacy_template(self):
        self.project.config['compatibility']['template']='vanilla-2.1.334-minimal-v2'
        for name in ('nand_gate','not_gate'):
            meta=self.metadata(name);meta.remove('modify_component_budget');meta.set('no_controls',False)
            if name=='not_gate':meta.set('complete_on_load',True)
            self.write_metadata(name,meta)

    def test_empty_bootstrap_levels_keep_a_regular_category_beside_custom_components(self):
        self.assertEqual(self.metadata('nand_gate').get('unlocks_components'),['com_nand_bit'])
        for name in ('nand_gate','not_gate'):
            with self.subTest(level=name):self.assertIsNone(self.metadata(name).get('modify_component_budget'))

    def test_new_playable_levels_do_not_receive_on_off_even_in_legacy_exports(self):
        from tclevel.compatibility import compatibility_export_overrides
        for kind in ('combinational','sequential','architecture','misc'):
            self.project.create_level(kind,kind,kind)
            with self.subTest(kind=kind):
                self.assertFalse(self.metadata(kind).get('modify_component_budget'))
                self.assertIsNone(self.metadata(kind).get('components_available'))
                self.assertNotIn('com_on',self.metadata(kind).render())
                self.assertNotIn('com_off',self.metadata(kind).render())
                self.project.config['compatibility']['template']='vanilla-2.1.334-minimal-v2'
                self.assertNotIn((kind,'meta.txt'),compatibility_export_overrides(self.project,{}))

    def test_legacy_export_fills_missing_defaults_without_changing_project_files(self):
        self.legacy_template()
        before={str(file.relative_to(self.project.campaign)):file.read_bytes() for file in self.project.campaign.rglob('*') if file.is_file()}
        exported=export_campaign(self.project,self.root/'export')
        for name in ('nand_gate','not_gate'):
            self.assert_basic_budget(MetaDocument.parse((exported/name/'meta.txt').read_text(encoding='utf-8')))
        after={str(file.relative_to(self.project.campaign)):file.read_bytes() for file in self.project.campaign.rglob('*') if file.is_file()}
        self.assertEqual(before,after)

    def test_new_level_can_inherit_nand_and_export_without_on_off(self):
        from tclevel.circuit import CircuitDocument
        from tclevel.codec import decode_circuit,encode_circuit
        from tclevel.exporting import apply_unlock_rule
        from tclevel.component_budget import component_budget_issues
        self.project.create_level('lesson','Lesson')
        self.assertIn('lesson',[issue.level_id for issue in component_budget_issues(self.project)])
        board=CircuitDocument(decode_circuit(self.project.read_file('main','circuit.data')))
        apply_unlock_rule(board,'lesson','single',['not_gate'])
        self.project.write_file('main','circuit.data',encode_circuit(board.data))
        self.assertEqual(component_budget_issues(self.project),[])
        exported=export_campaign(self.project,self.root/'inherited')
        source=(exported/'lesson/meta.txt').read_text(encoding='utf-8')
        self.assertNotIn('com_on',source);self.assertNotIn('com_off',source)

    def test_explicit_available_and_adjustment_budgets_are_preserved(self):
        for name,field in (('nand_gate','components_available'),('not_gate','modify_component_budget')):
            meta=self.metadata(name);meta.remove('modify_component_budget')
            meta.set(field,NativeMap({Symbol('com_nand_bit'):3,Symbol('com_on'):0}));self.write_metadata(name,meta)
        exported=export_campaign(self.project,self.root/'export')
        for name in ('nand_gate','not_gate'):
            self.assertEqual((exported/name/'meta.txt').read_bytes(),self.project.read_file(name,'meta.txt'))

    def test_unsaved_export_metadata_is_the_basis_for_legacy_repair(self):
        self.legacy_template();meta=self.metadata('nand_gate');meta.set('size',80)
        overrides={('nand_gate','meta.txt'):meta.render().encode('utf-8')};before=overrides.copy()
        exported=export_campaign(self.project,self.root/'export',overrides=overrides)
        output=MetaDocument.parse((exported/'nand_gate/meta.txt').read_text(encoding='utf-8'))
        self.assertEqual(output.get('size'),80);self.assert_basic_budget(output)
        self.assertEqual(overrides,before);self.assertEqual(self.metadata('nand_gate').get('size'),30)

    def test_imported_projects_are_exported_without_default_injection(self):
        self.legacy_template();self.project.config.pop('compatibility')
        intro=self.metadata('introduction');intro.set('unlocks_components',[Symbol('com_nand_bit')]);self.write_metadata('introduction',intro)
        exported=export_campaign(self.project,self.root/'export')
        for name in ('nand_gate','not_gate'):
            self.assertEqual((exported/name/'meta.txt').read_bytes(),self.project.read_file(name,'meta.txt'))

    def test_malformed_budget_is_reported_instead_of_replaced(self):
        meta=self.metadata('nand_gate');meta.set('modify_component_budget',1);self.write_metadata('nand_gate',meta)
        with self.assertRaisesRegex(ParseError,'modify_component_budget'):
            export_campaign(self.project,self.root/'export')
