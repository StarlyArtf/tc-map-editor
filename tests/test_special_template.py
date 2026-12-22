from pathlib import Path
import hashlib
import json
import tempfile
import unittest

from tclevel.codec import decode_circuit
from tclevel.compatibility import compatibility_export_overrides, compatibility_issues
from tclevel.component_budget import component_budget_issues
from tclevel.metadata import MetaDocument,NativeMap
from tclevel.project import Project, ProjectError
from tclevel.exporting import export_campaign


class SpecialTemplateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name);self.project = Project.create_blank(self.root / 'project')

    def meta(self, identifier):return MetaDocument.parse(self.project.read_file(identifier, 'meta.txt').decode('utf-8'))

    def test_blank_template_contains_native_foundry_and_sandbox(self):
        self.assertEqual({level.id for level in self.project.levels()}, {'main', 'introduction', 'nand_gate', 'not_gate', 'foundry', 'sandbox'})
        for identifier, kind, title in [('foundry', 'foundry', 'The Foundry'), ('sandbox', 'architecture', 'The Sandbox')]:
            with self.subTest(identifier=identifier):
                meta = self.meta(identifier)
                self.assertEqual(meta.get('kind'), kind);self.assertEqual(meta.get('title'), title)
                self.assertFalse(meta.get('no_controls', False))
                board=self.project.file_path(identifier,'circuit.data')
                if board.exists():self.assertEqual(decode_circuit(board.read_bytes()).components, [])
        self.assertTrue(self.meta('foundry').get('complete_on_load'))

    def test_original_tool_files_are_preserved_except_blank_template_defaults(self):
        resources=Path(__file__).resolve().parents[1]/'src/tclevel/data/templates/native_tools'
        manifest=json.loads((resources/'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['game_version'],'2.1.344')
        expected={'foundry/meta.txt','foundry/test.si','foundry/circuit.data','sandbox/meta.txt','sandbox/test.si'}
        self.assertEqual(set(manifest['sha256']),expected)
        from tclevel.game_assets import campaign_source
        if not (resources/next(iter(manifest['sha256']))).is_file():resources=campaign_source()
        for relative,digest in manifest['sha256'].items():
            with self.subTest(relative=relative):
                original=(resources/relative).read_bytes()
                self.assertEqual(hashlib.sha256(original).hexdigest(),digest)
                raw=(self.project.campaign/relative).read_bytes()
                if relative in {'foundry/meta.txt','sandbox/meta.txt'}:
                    original_meta=MetaDocument.parse(original.decode('utf-8'))
                    if relative=='foundry/meta.txt':
                        self.assertTrue(original_meta.get('unlocks_components'))
                        original_meta.set('unlocks_components',[])
                    original_meta.set('modify_component_budget',NativeMap())
                    self.assertEqual(raw,original_meta.render().encode('utf-8'))
                else:self.assertEqual(raw,original)
        self.assertFalse(self.project.file_path('sandbox','circuit.data').exists())

    def test_foundry_unlocks_no_components_after_create_save_reopen_and_export(self):
        from tclevel.workspace import Workspace
        self.assertEqual(self.meta('foundry').get('unlocks_components'),[])
        workspace=Workspace(self.project)
        level=workspace.document('foundry')
        level.set_metadata('title','My Foundry')
        level.save()
        reopened=Project.open(self.project.manifest)
        self.assertEqual(MetaDocument.parse(reopened.read_file('foundry','meta.txt').decode('utf-8')).get('unlocks_components'),[])
        exported=export_campaign(reopened,self.root/'no-rewards')
        meta=MetaDocument.parse((exported/'foundry/meta.txt').read_text(encoding='utf-8'))
        self.assertEqual(meta.get('unlocks_components'),[])
        self.assertTrue(meta.get('complete_on_load'))
        self.assertEqual(meta.get('kind'),'foundry')

    def test_original_tutorial_unlocks_nand_then_not_without_on_off_defaults(self):
        self.assertIsNone(self.meta('introduction').get('unlocks_components'))
        self.assertEqual(self.meta('nand_gate').get('unlocks_components'),['com_nand_bit'])
        self.assertEqual(self.meta('not_gate').get('unlocks_components'),['com_not_bit'])
        self.assertEqual(component_budget_issues(self.project),[])
        exported=export_campaign(self.project,self.root/'inherited-nand')
        for identifier in ('nand_gate','not_gate','foundry','sandbox'):
            with self.subTest(identifier=identifier):
                meta=MetaDocument.parse((exported/identifier/'meta.txt').read_text(encoding='utf-8'))
                self.assertIsNone(meta.get('components_available'))
                self.assertFalse(meta.get('modify_component_budget'))
                self.assertNotIn('com_off',meta.render())
                self.assertNotIn('com_on',meta.render())
        second=self.meta('nand_gate');second.set('unlocks_components',[])
        self.project.write_file('nand_gate','meta.txt',second.render().encode('utf-8'))
        self.assertEqual({issue.level_id for issue in component_budget_issues(self.project)},
                         {'not_gate'})

    def test_tools_inherit_rewards_without_export_budget_injection(self):
        defaults=compatibility_export_overrides(self.project,{})
        for identifier in ('foundry', 'sandbox'):
            with self.subTest(identifier=identifier):
                meta = self.meta(identifier)
                self.assertIn('modify_component_budget',meta.entries)
                self.assertFalse(meta.get('modify_component_budget'))
                self.assertNotIn('components_available', meta.entries)
                self.assertNotIn((identifier,'meta.txt'),defaults)
        self.assertEqual(component_budget_issues(self.project), [])

    def test_main_omits_tool_nodes_but_export_keeps_their_files(self):
        board = decode_circuit(self.project.read_file('main', 'circuit.data'))
        self.assertEqual({component.user_label for component in board.components if component.kind == 59}, {'introduction', 'nand_gate', 'not_gate'})
        self.assertEqual(len(board.wires),3)
        self.assertEqual(compatibility_issues(self.project), [])
        target = export_campaign(self.project, self.root / 'export')
        for identifier in ('foundry', 'sandbox'):self.assertTrue((target / identifier / 'meta.txt').is_file())
        self.assertEqual(len(Project.open(self.project.manifest).levels()), 6)

    def test_startup_initializes_native_tool_entries_without_map_nodes(self):
        self.assertEqual(self.meta('nand_gate').get('next_level'),'not_gate')
        self.assertEqual(self.meta('not_gate').get('next_level'),'foundry')
        self.assertTrue(self.meta('foundry').get('complete_on_load'))

    def test_default_map_entries_remain_near_origin_after_leaving_unmapped_tool(self):
        board=decode_circuit(self.project.read_file('main','circuit.data'))
        self.assertEqual([(component.user_label,component.y) for component in board.components if component.kind==59],
                         [('introduction',9),('nand_gate',0),('not_gate',-9)])
        self.assertEqual([wire.points for wire in board.wires],
                         [[(-1,13),(-1,14)],[(-1,4),(-1,5)],[(-1,-5),(-1,-4)]])

    def test_existing_templates_can_remove_tool_nodes_without_validation_errors(self):
        from tclevel.codec import encode_circuit
        board=decode_circuit(self.project.read_file('main','circuit.data'))
        board.components=[component for component in board.components if component.user_label not in {'foundry','sandbox'}]
        board.wires=board.wires[:3]
        self.project.write_file('main','circuit.data',encode_circuit(board))
        self.assertEqual(compatibility_issues(self.project),[])
        self.assertTrue(export_campaign(self.project,self.root/'without-tool-nodes').is_dir())

    def test_unmapped_foundry_needs_a_startup_route_to_activate_native_entries(self):
        meta=self.meta('not_gate');meta.remove('next_level')
        self.project.write_file('not_gate','meta.txt',meta.render().encode('utf-8'))
        self.assertTrue(any('foundry' in issue and 'next_level' in issue for issue in compatibility_issues(self.project)))
        with self.assertRaisesRegex(ProjectError,'foundry'):export_campaign(self.project,self.root/'unreachable-tools')

    def test_previous_v2_mapped_foundry_does_not_require_new_startup_route(self):
        from tclevel.codec import Component,encode_circuit
        meta=self.meta('not_gate');meta.remove('next_level')
        self.project.write_file('not_gate','meta.txt',meta.render().encode('utf-8'))
        board=decode_circuit(self.project.read_file('main','circuit.data'))
        board.components.append(Component(kind=59,x=-1,y=-18,permanent_id=5,user_label='foundry',settings=[1]))
        self.project.write_file('main','circuit.data',encode_circuit(board))
        self.assertEqual(compatibility_issues(self.project),[])

    def test_unmapped_foundry_can_be_reached_through_an_intermediate_level(self):
        self.project.create_level('lesson','Lesson')
        meta=self.meta('not_gate');meta.set('next_level','lesson')
        self.project.write_file('not_gate','meta.txt',meta.render().encode('utf-8'))
        meta=self.meta('lesson');meta.set('next_level','foundry')
        self.project.write_file('lesson','meta.txt',meta.render().encode('utf-8'))
        self.assertEqual(compatibility_issues(self.project),[])

    def test_cyclic_startup_does_not_count_as_a_foundry_route(self):
        meta=self.meta('not_gate');meta.set('next_level','nand_gate')
        self.project.write_file('not_gate','meta.txt',meta.render().encode('utf-8'))
        self.assertTrue(any('foundry' in issue for issue in compatibility_issues(self.project)))

    def test_special_ids_and_foundry_kind_are_protected(self):
        for identifier in ('foundry', 'sandbox'):
            with self.assertRaisesRegex(ProjectError, '兼容'):self.project.delete_level(identifier, confirmed=True)
        meta = self.meta('foundry');meta.set('kind', 'combinational')
        self.project.write_file('foundry', 'meta.txt', meta.render().encode('utf-8'))
        self.assertTrue(any('foundry' in issue and 'kind' in issue for issue in compatibility_issues(self.project)))

    def test_sandbox_blueprint_export_handles_original_missing_circuit_file(self):
        from tclevel.workspace import Workspace
        from tclevel.blueprint.export import prepare_blueprint_export
        from tclevel.blueprint.templates import make_empty_blueprint
        workspace=Workspace(self.project);level=workspace.document('sandbox')
        level.logic.enable_blueprint(make_empty_blueprint(level.logic.context()),confirmed=True)
        plan=prepare_blueprint_export(workspace,None,allow_unchecked=True)
        self.assertIn(('sandbox','test.si'),plan.overrides)
        self.assertNotIn(('sandbox','circuit.data'),plan.overrides)
        self.assertFalse(self.project.file_path('sandbox','circuit.data').exists())

    def test_legacy_four_level_projects_keep_their_original_contract(self):
        project = self.project
        project.config['compatibility'] = {'template': 'vanilla-2.1.334-minimal-v1', 'required_levels': ['main', 'introduction', 'nand_gate', 'not_gate']}
        meta=self.meta('not_gate');meta.set('complete_on_load',True)
        project.write_file('not_gate','meta.txt',meta.render().encode('utf-8'))
        meta=self.meta('nand_gate');meta.set('no_controls',False)
        project.write_file('nand_gate','meta.txt',meta.render().encode('utf-8'))
        for identifier in ('foundry', 'sandbox'):project.delete_level(identifier, confirmed=True)
        from tclevel.codec import encode_circuit
        board = decode_circuit(project.read_file('main', 'circuit.data'))
        board.components = [component for component in board.components if component.user_label not in ('foundry', 'sandbox')]
        board.wires = board.wires[:3]
        project.write_file('main', 'circuit.data', encode_circuit(board))
        self.assertEqual(compatibility_issues(project), [])
        for identifier in ('nand_gate', 'not_gate'):
            meta = self.meta(identifier);meta.remove('modify_component_budget')
            if identifier=='not_gate':meta.remove('next_level')
            project.write_file(identifier, 'meta.txt', meta.render().encode('utf-8'))
        before = {level.id: project.read_file(level.id, 'meta.txt') for level in project.levels()}
        defaults = compatibility_export_overrides(project, {})
        self.assertIn(('nand_gate', 'meta.txt'), defaults)
        self.assertEqual(before, {level.id: project.read_file(level.id, 'meta.txt') for level in project.levels()})
