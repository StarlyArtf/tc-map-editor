from pathlib import Path
import tempfile
from game_fixture import GAME
import unittest
from unittest.mock import patch
from tclevel.project import Project,ProjectError
from tclevel.workspace import Workspace
from tclevel.simplex import CheckResult,Diagnostic
from tclevel.exporting import export_campaign
from tclevel.blueprint.templates import make_empty_blueprint
from tclevel.blueprint.export import prepare_blueprint_export

class BlueprintExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.project=Project.create_blank(self.root/'p')
        self.project.create_level('custom','Custom');self.ws=Workspace(self.project);self.level=self.ws.document('custom')
        from tclevel.metadata import NativeMap,Symbol
        self.level.set_metadata('components_available',NativeMap({Symbol('com_nand_bit'): -1}))
        self.level.logic.enable_blueprint(make_empty_blueprint(self.level.logic.context()),confirmed=True);self.level.save()
    def tearDown(self):self.tmp.cleanup()
    def test_missing_compiler_requires_explicit_unchecked(self):
        with self.assertRaises(ProjectError):prepare_blueprint_export(self.ws,None)
        plan=prepare_blueprint_export(self.ws,None,allow_unchecked=True);self.assertFalse(plan.checked)
    def test_fresh_unsaved_graph_exported_not_old_script(self):
        for g in self.level.logic.blueprint.graphs.values():
            for n in g.nodes.values():
                if n.kind=='return_result':n.properties['result']='win'
        plan=prepare_blueprint_export(self.ws,None,allow_unchecked=True)
        target=export_campaign(self.project,self.root/'out',overrides=plan.overrides)
        self.assertIn('return win',(target/'custom/test.si').read_text());self.assertFalse((target/'.editor').exists())
        self.assertIn('return pass',self.project.read_file('custom','test.si').decode())
    def test_invalid_graph_stops_export(self):
        next(iter(self.level.logic.blueprint.graphs.values())).edges.clear()
        with self.assertRaises(ProjectError):prepare_blueprint_export(self.ws,None,allow_unchecked=True)
    def test_external_source_conflict_before_and_after_prepare(self):
        plan=prepare_blueprint_export(self.ws,None,allow_unchecked=True);self.project.write_file('custom','test.si',b'// external')
        with self.assertRaises(ProjectError):plan.assert_current(self.ws)
        with self.assertRaises(ProjectError):prepare_blueprint_export(self.ws,None,allow_unchecked=True)
    def test_closed_graph_uses_latest_ui_and_io(self):
        from tclevel.blueprint.model import Node,Edge,new_id
        self.level.text_document('ui.txt').set_text('[text id="target" text="Hi"]')
        g=next(g for g in self.level.logic.blueprint.graphs.values() if g.function=='check_output');ret=next(n for n in g.nodes.values() if n.kind=='return_result')
        n=Node(new_id(),'ui_text',{'binding':{'export_id':'target','kind':'text'},'text':'new'});g.nodes[n.id]=n;g.edges=[Edge(new_id(),(g.entry,'exec'),(n.id,'exec')),Edge(new_id(),(n.id,'exec'),(ret.id,'exec'))]
        self.level.save();self.project.write_file('custom','ui.txt',b'[text id="changed" text="Hi"]')
        ws=Workspace(self.project);self.assertEqual(ws.documents,{})
        with self.assertRaises(ProjectError):prepare_blueprint_export(ws,None,allow_unchecked=True)
    def test_compile_failures_cannot_bypass_with_unchecked(self):
        for status in ['compile_error','timeout','compiler_crash','compiler_unavailable']:
            with self.subTest(status=status),patch('tclevel.blueprint.export.check_source',return_value=CheckResult(status,[Diagnostic('bad')])):
                with self.assertRaises(ProjectError):prepare_blueprint_export(self.ws,GAME,allow_unchecked=True)
    def test_handwritten_project_still_exports_identical_files(self):
        from tclevel.compatibility import basic_component_budget
        for identifier in ('foundry','sandbox'):
            tool=self.ws.document(identifier);tool.set_metadata('modify_component_budget',basic_component_budget());tool.save()
        self.level.logic.use_handwritten();self.level.save();plan=prepare_blueprint_export(self.ws,None)
        target=export_campaign(self.project,self.root/'out',overrides=plan.overrides)
        for path in self.project.campaign.rglob('*'):
            if path.is_file():self.assertEqual(path.read_bytes(),(target/path.relative_to(self.project.campaign)).read_bytes())
    def test_unsaved_ui_buffer_is_exported_with_generated_script(self):
        self.level.text_document('ui.txt').set_text('[text id="new" text="unsaved"]')
        plan=prepare_blueprint_export(self.ws,None,allow_unchecked=True);target=export_campaign(self.project,self.root/'out',overrides=plan.overrides)
        self.assertEqual((target/'custom/ui.txt').read_text(),'[text id="new" text="unsaved"]')
    def test_before_publish_failure_preserves_destination(self):
        plan=prepare_blueprint_export(self.ws,None,allow_unchecked=True);target=self.root/'out';target.mkdir()
        def conflict():raise ProjectError('late external edit')
        with self.assertRaises(ProjectError):export_campaign(self.project,target,overrides=plan.overrides,before_publish=conflict)
        self.assertTrue(target.is_dir());self.assertEqual(list(target.iterdir()),[])
    def test_root_campaign_files_preserved(self):
        (self.project.campaign/'README.txt').write_bytes(b'root file')
        plan=prepare_blueprint_export(self.ws,None,allow_unchecked=True)
        target=export_campaign(self.project,self.root/'out',overrides=plan.overrides)
        self.assertEqual((target/'README.txt').read_bytes(),b'root file')

if __name__=='__main__':unittest.main()
