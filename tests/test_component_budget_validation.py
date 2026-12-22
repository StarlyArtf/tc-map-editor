from pathlib import Path
import tempfile
import unittest

from tclevel.codec import CircuitData, encode_circuit
from tclevel.circuit import CircuitDocument
from tclevel.metadata import MetaDocument, NativeMap, Symbol
from tclevel.project import Project, ProjectError
from tclevel.exporting import export_campaign, apply_unlock_rule


class ComponentBudgetValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name);self.project = Project.create_blank(self.root / 'project')
        # Isolate route-validation fixtures from the template's starter reward.
        self.meta('introduction',unlocks_components=[])
        for identifier in ('nand_gate','not_gate','foundry','sandbox'):
            self.meta(identifier,modify_component_budget=NativeMap({Symbol('com_off'):-1,Symbol('com_on'):-1}))
        self.project.create_level('lesson', 'Lesson')

    def meta(self, identifier, **fields):
        metadata = MetaDocument.parse(self.project.read_file(identifier, 'meta.txt').decode('utf-8'))
        for key, value in fields.items():
            if value is None:metadata.remove(key)
            else:metadata.set(key, value)
        self.project.write_file(identifier, 'meta.txt', metadata.render().encode('utf-8'))

    def budget(self, identifier='lesson', values=None, field='components_available'):
        self.meta(identifier, components_available=None, modify_component_budget=None)
        self.meta(identifier, **{field: NativeMap({Symbol(k): v for k, v in (values or {}).items()})})

    def issues(self, **kwargs):
        from tclevel.component_budget import component_budget_issues
        return component_budget_issues(self.project, **kwargs)

    def test_explicit_empty_zero_custom_and_unknown_budgets_are_reported(self):
        for values in ({}, {'com_on': 0}, {'com_custom': -1}, {'unknown_future': -1}, {'com_none': -1}):
            with self.subTest(values=values):
                self.budget(values=values)
                self.assertEqual([issue.level_id for issue in self.issues()], ['lesson'])

    def test_positive_and_unlimited_regular_components_are_accepted(self):
        for values in ({'com_on': -1}, {'com_nand_bit': 1}, {'com_and_bit': 3}):
            with self.subTest(values=values):
                self.budget(values=values);self.assertEqual(self.issues(), [])

    def test_all_levels_are_checked_and_hidden_controls_are_exempt(self):
        self.budget('lesson');self.budget('nand_gate');self.budget('not_gate')
        self.meta('nand_gate', no_controls=True)
        self.assertEqual({issue.level_id for issue in self.issues()}, {'lesson', 'not_gate'})
        self.meta('lesson', no_panel=True)
        self.assertIn('lesson', [issue.level_id for issue in self.issues()])

    def test_next_level_inherits_predecessors_unlocks_but_not_own_reward(self):
        self.meta('lesson', components_available=None, modify_component_budget=NativeMap(), unlocks_components=[Symbol('com_on')])
        self.assertIn('lesson', [issue.level_id for issue in self.issues()])
        self.meta('nand_gate', unlocks_components=[Symbol('com_nand_bit')], next_level='lesson')
        self.assertNotIn('lesson', [issue.level_id for issue in self.issues()])

    def test_future_reward_does_not_satisfy_an_earlier_level(self):
        self.meta('lesson', components_available=None, modify_component_budget=NativeMap(), next_level='later')
        self.project.create_level('later', 'Later')
        self.meta('later', unlocks_components=[Symbol('com_on')])
        self.assertIn('lesson', [issue.level_id for issue in self.issues()])

    def test_explicit_budget_replaces_inheritance_and_adjustment_can_remove_it(self):
        self.meta('nand_gate', unlocks_components=[Symbol('com_on')], next_level='lesson')
        self.budget();self.assertIn('lesson', [issue.level_id for issue in self.issues()])
        self.budget(values={'com_on': 0}, field='modify_component_budget')
        self.assertIn('lesson', [issue.level_id for issue in self.issues()])
        self.meta('lesson', modify_component_budget=NativeMap())
        self.assertNotIn('lesson', [issue.level_id for issue in self.issues()])

    def test_vanilla_sandbox_entry_inherits_only_after_foundry(self):
        self.meta('foundry',unlocks_components=[])
        self.meta('sandbox', modify_component_budget=NativeMap())
        self.assertNotIn('sandbox', [issue.level_id for issue in self.issues()])
        self.meta('foundry', no_controls=True, unlocks_components=[Symbol('com_nand_bit')])
        self.assertNotIn('sandbox', [issue.level_id for issue in self.issues()])

    def test_tool_levels_are_exempt_even_with_explicit_empty_budget_and_no_unlocks(self):
        self.meta('introduction',unlocks_components=[])
        self.meta('nand_gate',unlocks_components=[])
        for identifier in ('foundry','sandbox'):
            self.meta(identifier,components_available=NativeMap(),modify_component_budget=NativeMap(),unlocks_components=[])
        self.assertFalse({'foundry','sandbox'}.intersection(issue.level_id for issue in self.issues()))
        self.project.create_level('my_workshop','Workshop','foundry')
        self.meta('my_workshop',components_available=NativeMap(),modify_component_budget=NativeMap())
        self.assertNotIn('my_workshop',[issue.level_id for issue in self.issues()])

    def test_map_prerequisites_supply_inherited_components(self):
        self.meta('lesson', components_available=None, modify_component_budget=NativeMap())
        self.meta('nand_gate', unlocks_components=[Symbol('com_nand_bit')])
        board = CircuitDocument()
        apply_unlock_rule(board, 'nand_gate', 'always')
        apply_unlock_rule(board, 'lesson', 'single', ['nand_gate'])
        self.project.write_file('main', 'circuit.data', encode_circuit(board.data))
        self.assertNotIn('lesson', [issue.level_id for issue in self.issues()])

    def test_any_prerequisite_must_supply_a_component_on_each_entry_path(self):
        self.project.create_level('other', 'Other')
        self.meta('lesson', components_available=None, modify_component_budget=NativeMap())
        self.meta('nand_gate', unlocks_components=[Symbol('com_nand_bit')])
        board = CircuitDocument()
        apply_unlock_rule(board, 'lesson', 'any', ['nand_gate', 'other'])
        self.project.write_file('main', 'circuit.data', encode_circuit(board.data))
        self.assertIn('lesson', [issue.level_id for issue in self.issues()])
        self.meta('other', unlocks_components=[Symbol('com_not_bit')])
        self.assertNotIn('lesson', [issue.level_id for issue in self.issues()])

    def test_all_prerequisites_can_share_a_single_component_provider(self):
        self.project.create_level('other', 'Other')
        self.meta('lesson', components_available=None, modify_component_budget=NativeMap())
        self.meta('nand_gate', unlocks_components=[Symbol('com_nand_bit')])
        board = CircuitDocument();apply_unlock_rule(board, 'lesson', 'all', ['nand_gate', 'other'])
        self.project.write_file('main', 'circuit.data', encode_circuit(board.data))
        self.assertNotIn('lesson', [issue.level_id for issue in self.issues()])

    def test_unsaved_metadata_overrides_and_legacy_export_defaults_are_used(self):
        self.budget();metadata = MetaDocument.parse(self.project.read_file('lesson', 'meta.txt').decode('utf-8'))
        metadata.set('components_available', NativeMap({Symbol('com_off'): -1}))
        overrides = {('lesson', 'meta.txt'): metadata.render().encode('utf-8')};before = dict(overrides)
        self.assertEqual(self.issues(overrides=overrides), []);self.assertEqual(overrides, before)
        self.meta('lesson', components_available=None, modify_component_budget=None)
        self.assertEqual(self.issues(), [])

    def test_export_rejects_invalid_budget_before_touching_destination(self):
        self.budget();target = self.root / 'empty';target.mkdir()
        with self.assertRaisesRegex(ProjectError, 'lesson.*基础元件'):export_campaign(self.project, target)
        self.assertTrue(target.is_dir());self.assertEqual(list(target.iterdir()), [])

    def test_export_checks_metadata_even_when_circuit_file_is_missing(self):
        self.budget();self.project.file_path('lesson', 'circuit.data').unlink()
        with self.assertRaisesRegex(ProjectError, 'lesson.*基础元件'):export_campaign(self.project, self.root / 'out')
        self.assertFalse((self.root / 'out').exists())

    def test_export_uses_latest_overrides_instead_of_saved_budget(self):
        metadata = MetaDocument.parse(self.project.read_file('lesson', 'meta.txt').decode('utf-8'))
        metadata.set('modify_component_budget', NativeMap())
        with self.assertRaisesRegex(ProjectError, 'lesson.*基础元件'):
            export_campaign(self.project, self.root / 'out', overrides={('lesson', 'meta.txt'): metadata.render().encode('utf-8')})
