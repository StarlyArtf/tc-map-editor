"""Cached budget checks retain validation of changed and pending inputs."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tclevel import component_budget
from tclevel.circuit import CircuitDocument
from tclevel.codec import encode_circuit
from tclevel.exporting import apply_unlock_rule
from tclevel.metadata import MetaDocument,NativeMap,Symbol
from tclevel.project import Project

class ComponentBudgetCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.project=Project.create_blank(Path(self.tmp.name)/'project')
        self.project.create_level('lesson','Lesson')
        self.meta(components_available=NativeMap())
        self.checker=component_budget.ComponentBudgetChecker(self.project)
    def meta(self,**fields):
        meta=MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode('utf-8-sig'))
        for key,value in fields.items():
            if value is None:meta.remove(key)
            else:meta.set(key,value)
        raw=meta.render().encode('utf-8');self.project.write_file('lesson','meta.txt',raw);return raw
    def names(self,**kwargs):return [issue.level_id for issue in self.checker.check(**kwargs)]
    def test_unchanged_check_reuses_results_without_reading_campaign_contents(self):
        self.assertEqual(self.names(),['lesson'])
        with patch.object(self.project,'read_file',wraps=self.project.read_file) as read:
            self.assertEqual(self.names(),['lesson']);self.assertEqual(read.call_count,0)
    def test_unrelated_script_save_does_not_invalidate_budget_result(self):
        self.names();self.project.write_file('lesson','test.si',b'// script changed\n')
        with patch.object(self.project,'read_file',wraps=self.project.read_file) as read:
            self.assertEqual(self.names(),['lesson']);self.assertEqual(read.call_count,0)
    def test_dialogue_and_test_count_changes_do_not_repeat_route_analysis(self):
        self.names();self.meta(tests=29,dialogue=[])
        with patch.object(component_budget,'component_budget_issues',wraps=component_budget.component_budget_issues) as check:
            self.assertEqual(self.names(),['lesson']);self.assertEqual(check.call_count,0)
    def test_pending_metadata_is_used_and_does_not_poison_disk_result(self):
        self.names();meta=MetaDocument.parse(self.project.read_file('lesson','meta.txt').decode('utf-8-sig'))
        meta.set('no_controls',True);overrides={('lesson','meta.txt'):meta.render().encode('utf-8')}
        self.assertEqual(self.names(overrides=overrides),[])
        self.assertEqual(self.names(),['lesson'])
    def test_external_metadata_and_added_removed_levels_invalidate(self):
        self.names();self.meta(no_controls=True);self.assertEqual(self.names(),[])
        self.project.create_level('new','New')
        meta=MetaDocument.parse(self.project.read_file('new','meta.txt').decode('utf-8-sig'))
        meta.set('components_available',NativeMap());self.project.write_file('new','meta.txt',meta.render().encode('utf-8'))
        self.assertEqual(self.names(),['new'])
        (self.project.campaign/'new/meta.txt').unlink();self.assertEqual(self.names(),[])
    def test_map_route_changes_and_pending_map_overrides_invalidate(self):
        self.meta(components_available=None,modify_component_budget=NativeMap())
        intro=MetaDocument.parse(self.project.read_file('introduction','meta.txt').decode('utf-8-sig'))
        intro.set('unlocks_components',[Symbol('com_nand_bit')])
        self.project.write_file('introduction','meta.txt',intro.render().encode('utf-8'))
        self.assertIn('lesson',self.names())
        board=CircuitDocument();apply_unlock_rule(board,'introduction','always')
        apply_unlock_rule(board,'lesson','single',['introduction'])
        raw=encode_circuit(board.data)
        self.assertNotIn('lesson',self.names(overrides={('main','circuit.data'):raw}))
        self.assertIn('lesson',self.names())
        self.project.write_file('main','circuit.data',raw);self.assertNotIn('lesson',self.names())
    def test_compatibility_config_changes_and_forced_check_invalidate(self):
        self.meta(components_available=None,modify_component_budget=None);self.assertEqual(self.names(),[])
        self.project.config.pop('compatibility');self.assertIn('lesson',self.names())
        with patch.object(self.project,'read_file',wraps=self.project.read_file) as read:
            self.assertIn('lesson',self.names(force=True));self.assertGreater(read.call_count,0)
    def test_invalid_metadata_is_not_hidden_or_cached_as_success(self):
        self.names();self.project.write_file('lesson','meta.txt',b'kind = [')
        for _ in range(2):
            with self.assertRaises(ValueError):self.checker.check()
        self.project.write_file('lesson','meta.txt',b'kind = misc\nno_controls = true\n')
        self.assertEqual(self.names(),[])
