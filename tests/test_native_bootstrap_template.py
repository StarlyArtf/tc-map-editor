from pathlib import Path
import hashlib
import json
import tempfile
import unittest
from tclevel.project import Project
from tclevel.metadata import MetaDocument
from tclevel.component_budget import component_budget_issues
from tclevel.exporting import export_campaign


class NativeBootstrapTemplateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.project=Project.create_blank(self.root/'project')

    def test_native_third_level_requires_solving_and_retains_original_hints(self):
        meta=MetaDocument.parse(self.project.read_file('not_gate','meta.txt').decode('utf-8'))
        self.assertFalse(meta.get('complete_on_load',False))
        self.assertEqual(meta.get('unlocks_components'),['com_not_bit'])
        self.assertEqual(meta.get('next_level'),'foundry')
        self.assertTrue(self.project.file_path('not_gate','hint_solution.data').is_file())
        self.assertEqual(component_budget_issues(self.project),[])

    def test_bootstrap_files_match_bundled_originals_except_workshop_transition(self):
        resources=Path(__file__).resolve().parents[1]/'src/tclevel/data/templates/native_bootstrap'
        manifest=json.loads((resources/'manifest.json').read_text(encoding='utf-8'))
        exported=export_campaign(self.project,self.root/'export')
        from tclevel.game_assets import campaign_source
        if not (resources/next(iter(manifest['sha256']))).is_file():resources=campaign_source()
        for relative,digest in manifest['sha256'].items():
            with self.subTest(relative=relative):
                original=(resources/relative).read_bytes()
                self.assertEqual(hashlib.sha256(original).hexdigest(),digest)
                expected=original
                if relative=='not_gate/meta.txt':
                    meta=MetaDocument.parse(original.decode('utf-8'));meta.set('next_level','foundry')
                    expected=meta.render().encode('utf-8')
                self.assertEqual((self.project.campaign/relative).read_bytes(),expected)
                self.assertEqual((exported/relative).read_bytes(),expected)
