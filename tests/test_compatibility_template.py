from pathlib import Path
import tempfile
import unittest
from tclevel.project import Project,ProjectError
from tclevel.metadata import MetaDocument,ParseError
from tclevel.codec import decode_circuit,encode_circuit
from tclevel.exporting import export_campaign,rename_level,delete_level

class CompatibilityTemplateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.project=Project.create_blank(self.root/'project')
    def tearDown(self):self.tmp.cleanup()
    def test_blank_is_minimal_native_template_without_game_files(self):
        self.assertEqual({l.id for l in self.project.levels()},{'main','introduction','nand_gate','not_gate','foundry','sandbox'})
        self.assertFalse(self.project.source)
        self.assertEqual(len(list(self.project.campaign.rglob('*.*'))),26)
        meta=MetaDocument.parse(self.project.read_file('not_gate','meta.txt').decode('utf-8'))
        self.assertIn('level_map',meta.get('unlocks_special'))
        first=decode_circuit(self.project.read_file('not_gate','circuit.data'));self.assertTrue(first.components)
    def test_main_links_bootstrap_to_blank_start(self):
        main=decode_circuit(self.project.read_file('main','circuit.data'))
        self.assertEqual({c.user_label for c in main.components if c.kind==59},{'introduction','nand_gate','not_gate'})
        self.assertEqual(len(main.wires),3)
        intro=decode_circuit(self.project.read_file('introduction','circuit.data'))
        self.assertEqual({c.kind for c in intro.components},{60,68});self.assertEqual(len(intro.wires),1)
    def test_titles_use_native_localization_marker(self):
        for name in ['main','introduction','nand_gate','not_gate']:
            source=self.project.read_file(name,'meta.txt').decode('utf-8')
            self.assertRegex(source,r'title = \(31337_\d+,')
    def test_map_script_does_not_trigger_level_completion_popup(self):
        source=self.project.read_file('main','test.si').decode('utf-8')
        self.assertNotIn('return win',source);self.assertIn('return pass',source)
    def test_intro_defers_completion_to_native_input_tutorial(self):
        source=self.project.read_file('introduction','test.si').decode('utf-8')
        self.assertNotIn('return win',source)
        self.assertIn('TestResult { }',source)
    def test_native_bootstrap_keeps_original_completion_and_legacy_contract(self):
        meta=MetaDocument.parse(self.project.read_file('not_gate','meta.txt').decode('utf-8'))
        self.assertFalse(meta.get('complete_on_load',False))
        self.assertIn('return win',self.project.read_file('not_gate','test.si').decode('utf-8'))
        self.assertTrue(export_campaign(self.project,self.root/'native-guide').is_dir())
        self.project.config['compatibility']['template']='vanilla-2.1.334-minimal-v2'
        with self.assertRaisesRegex(ProjectError,'complete_on_load'):export_campaign(self.project,self.root/'bad-guide')
    def test_required_directory_ids_are_protected_but_content_can_be_edited(self):
        for name in ['introduction','nand_gate','not_gate']:
            with self.assertRaisesRegex(ProjectError,'兼容'):rename_level(self.project,name,'renamed',confirmed=True)
            with self.assertRaisesRegex(ProjectError,'兼容'):delete_level(self.project,name,confirmed=True)
        self.project.write_file('not_gate','test.si',b'// editable\n')
        self.assertEqual(self.project.read_file('not_gate','test.si'),b'// editable\n')
        self.project.create_level('my_level','Mine');self.project.delete_level('my_level',confirmed=True)
    def test_export_checks_critical_map_unlock_and_node_references(self):
        meta=MetaDocument.parse(self.project.read_file('not_gate','meta.txt').decode('utf-8'));meta.remove('unlocks_special')
        self.project.write_file('not_gate','meta.txt',meta.render().encode('utf-8'))
        with self.assertRaisesRegex(ProjectError,'level_map'):export_campaign(self.project,self.root/'bad-export')
        meta.set('unlocks_special',['level_map']);self.project.write_file('not_gate','meta.txt',meta.render().encode('utf-8'))
        data=decode_circuit(self.project.read_file('main','circuit.data'));data.components=[c for c in data.components if c.user_label!='not_gate'];self.project.write_file('main','circuit.data',encode_circuit(data))
        with self.assertRaisesRegex(ProjectError,'兼容.*not_gate'):export_campaign(self.project,self.root/'bad-export')
    def test_export_and_reopen_keep_all_compatibility_levels(self):
        exported=export_campaign(self.project,self.root/'campaign')
        self.assertEqual({p.parent.name for p in exported.glob('*/meta.txt')},{'main','introduction','nand_gate','not_gate','foundry','sandbox'})
        self.assertEqual(len(Project.open(self.project.manifest).levels()),6)
    def test_invalid_unlock_value_reports_metadata_error_before_compatibility_check(self):
        meta=MetaDocument.parse(self.project.read_file('not_gate','meta.txt').decode('utf-8'));meta.set('unlocks_special',1)
        self.project.write_file('not_gate','meta.txt',meta.render().encode('utf-8'))
        with self.assertRaisesRegex(ParseError,'unlocks_special'):export_campaign(self.project,self.root/'invalid-unlocks')

