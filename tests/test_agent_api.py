import tempfile
import unittest
from pathlib import Path
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.agent.service import AgentService, AgentError

class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        root=Path(self.tmp.name);source=root/'source';(source/'main').mkdir(parents=True)
        (source/'main/meta.txt').write_text('kind = misc\ntitle = "Main"\ndialogue = [(mentor_centered, (123_45, `Original`)), (manual, "Page")]\n',encoding='utf-8')
        self.project=Project.create(source,root/'project');self.service=AgentService(Workspace(self.project))
    def tearDown(self):self.tmp.cleanup()
    def call(self,name,**args):return self.service.call(name,args)
    def revision(self):return self.call('level.read',level_id='main')['revision']
    def test_dialogue_update_preserves_actions_and_localization(self):
        result=self.call('dialogue.read',level_id='main',section='opening')
        self.call('dialogue.patch',level_id='main',section='opening',expected_revision=result['revision'],operations=[{'op':'update','entry_id':result['entries'][0]['entry_id'],'text':'Changed'}])
        raw=self.service.workspace.document('main').metadata.get_raw('dialogue')
        self.assertEqual(raw[0][1].key,'123_45');self.assertEqual(raw[0][1].text,'Changed');self.assertEqual(str(raw[1][0]),'manual')
    def test_stale_write_rejected(self):
        r=self.revision();self.call('level.update',level_id='main',patch={'title':'New'},expected_revision=r)
        with self.assertRaises(AgentError) as c:self.call('level.update',level_id='main',patch={'title':'Stale'},expected_revision=r)
        self.assertEqual(c.exception.code,'REVISION_CONFLICT')
    def test_invalid_patch_has_no_partial_changes(self):
        r=self.revision()
        with self.assertRaises(AgentError):self.call('level.update',level_id='main',patch={'title':'New','tests':'wrong'},expected_revision=r)
        self.assertEqual(self.call('level.read',level_id='main')['metadata']['title'],'Main')
    def test_dialogue_patch_is_atomic(self):
        d=self.call('dialogue.read',level_id='main',section='opening')
        with self.assertRaises(AgentError):self.call('dialogue.patch',level_id='main',section='opening',expected_revision=d['revision'],operations=[{'op':'update','entry_id':d['entries'][0]['entry_id'],'text':'Changed'},{'op':'remove','entry_id':'missing'}])
        self.assertEqual(self.call('dialogue.read',level_id='main',section='opening')['entries'][0]['text'],'Original')
    def test_external_change_rejected(self):
        r=self.revision();(self.project.level_path('main')/'meta.txt').write_text('kind = misc\n',encoding='utf-8')
        with self.assertRaises(AgentError):self.call('level.update',level_id='main',patch={'title':'New'},expected_revision=r)
    def test_unknown_tool_and_path_escape(self):
        with self.assertRaises(AgentError):self.call('arbitrary.execute')
        with self.assertRaises(AgentError):self.call('level.read',level_id='../escape')

    def test_insert_move_remove_and_undo(self):
        d=self.call('dialogue.read',level_id='main',section='opening')
        self.call('dialogue.patch',level_id='main',section='opening',expected_revision=d['revision'],operations=[{'op':'insert','text':'Added'}])
        d=self.call('dialogue.read',level_id='main',section='opening');id=d['entries'][-1]['entry_id']
        self.call('dialogue.patch',level_id='main',section='opening',expected_revision=d['revision'],operations=[{'op':'move','entry_id':id,'before':d['entries'][0]['entry_id']}])
        d=self.call('dialogue.read',level_id='main',section='opening');self.assertEqual(d['entries'][0]['text'],'Added')
        self.call('level.undo',level_id='main',expected_revision=d['revision'])
        self.assertEqual(self.call('dialogue.read',level_id='main',section='opening')['entries'][-1]['text'],'Added')
    def test_metadata_and_save_reopen(self):
        r=self.revision();self.call('level.update',level_id='main',patch={'title':'Changed','optional':True,'tests':10},expected_revision=r)
        self.call('project.save',expected_revision=self.revision())
        reopened=AgentService(Workspace(Project.open(self.project.manifest)))
        self.assertEqual(reopened.call('level.read',{'level_id':'main'})['metadata']['title'],'Changed')
    def test_script_roundtrip_and_check(self):
        self.call('script.update',level_id='main',text='// hello\n',expected_revision=self.revision())
        self.assertEqual(self.call('script.read',level_id='main')['text'],'// hello\n')
        result=self.call('level.check',level_id='main')
        self.assertFalse(result['runtime_verified'])
    def test_invalid_argument_types_are_agent_errors(self):
        for name,args in [('project.open',{}),('level.read',{'level_id':5})]:
            with self.assertRaises(AgentError):self.service.call(name,args)
    def test_new_dialogue_gets_localization_identifier(self):
        self.call('dialogue.patch',level_id='main',section='completion',expected_revision=self.revision(),operations=[{'op':'insert','text':'Done'}])
        from tclevel.metadata import Localized
        self.assertIsInstance(self.service.workspace.document('main').metadata.get_raw('post_mortem')[0][1],Localized)

    def test_readonly_action_cannot_be_updated(self):
        doc=self.service.workspace.document('main');doc.set_metadata('dialogue',[( __import__('tclevel.metadata',fromlist=['Symbol']).Symbol('mentor_centered'),123)])
        d=self.call('dialogue.read',level_id='main',section='opening');self.assertTrue(d['entries'][0]['readonly'])
        with self.assertRaises(AgentError):self.call('dialogue.patch',level_id='main',section='opening',expected_revision=d['revision'],operations=[{'op':'update','entry_id':d['entries'][0]['entry_id'],'text':'Overwrite'}])
    def test_shared_edits_invalidate_revision_and_are_saved(self):
        shared=self.service.workspace.shared_document('resources');buffer=shared.text_document('shared.si');r=self.revision();buffer.set_text('// changed')
        self.assertNotEqual(r,self.revision())
        self.call('project.save',expected_revision=self.revision());self.assertFalse(buffer.dirty);self.assertEqual(buffer.path.read_text(),'// changed')
    def test_create_copy_and_budget(self):
        self.call('level.create',level_id='new',title='New',expected_revision=self.revision())
        self.call('level.update',level_id='new',patch={'components_available':{'com_nand_bit':2}},expected_revision=self.revision())
        self.call('project.save',expected_revision=self.revision())
        self.call('level.copy',source_id='new',level_id='copied',expected_revision=self.revision())
        self.assertIn('copied',[x['level_id'] for x in self.call('level.list')['levels']])
    def test_export_without_compiler_is_not_success(self):
        with self.assertRaises(AgentError):self.call('project.export',destination=str(Path(self.tmp.name)/'export'),expected_revision=self.revision())

    def test_shared_script_read_is_resolved_and_write_rejected(self):
        doc=self.service.workspace.document('main');doc.set_metadata('shared_data_folder','resources')
        shared=self.service.workspace.shared_document('resources');shared.text_document('test.si').set_text('// shared script')
        self.assertEqual(self.call('script.read',level_id='main')['text'],'// shared script')
        with self.assertRaises(AgentError):self.call('script.update',level_id='main',text='// local',expected_revision=self.revision())

    def test_create_project_from_campaign(self):
        from tclevel.agent.service import AgentService
        service=AgentService();destination=Path(self.tmp.name)/'created'
        r=service.call('project.create',{'source':str(self.project.campaign),'destination':str(destination),'expected_revision':service.revision()})
        self.assertTrue((destination/'project.tclevel.json').is_file())
        self.assertIn('main',[x['level_id'] for x in service.call('level.list',{})['levels']])
        self.assertEqual(r['created'],True)

    def test_create_builtin_project_without_game_directory(self):
        from tclevel.agent.service import AgentService
        service=AgentService();destination=Path(self.tmp.name)/'builtin'
        result=service.call('project.create',{'destination':str(destination),'expected_revision':service.revision()})
        project=Project.open(destination/'project.tclevel.json')
        self.assertTrue(result['created'])
        self.assertEqual(project.config.get('source'),'')
        self.assertFalse(project.config.get('compiler_dir'))
        self.assertIn('byte_adder',[level.id for level in project.levels()])
