import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tclevel.project import Project,ProjectError
from tclevel.workspace import Workspace
from tclevel.blueprint.storage import BlueprintStore,script_digest
from tclevel.blueprint.templates import make_empty_blueprint

class BlueprintDocumentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.project=Project.create_blank(self.root/'project');self.ws=Workspace(self.project);self.level=self.ws.document('main')
    def tearDown(self):self.tmp.cleanup()
    def enable(self):
        logic=self.level.logic;logic.enable_blueprint(make_empty_blueprint(logic.context()),confirmed=True);return logic
    def test_old_project_does_not_create_files(self):
        before=list(self.project.root.rglob('*'));self.assertEqual(self.level.logic.mode,'handwritten')
        self.level.save();self.assertEqual(before,list(self.project.root.rglob('*')))
    def test_enable_confirmation_backup_and_roundtrip(self):
        old=self.project.read_file('main','test.si');logic=self.level.logic
        with self.assertRaises(ProjectError):logic.enable_blueprint(make_empty_blueprint(logic.context()))
        self.assertEqual(logic.mode,'handwritten');logic=self.enable();self.assertTrue(self.level.dirty)
        self.level.save();self.assertFalse(self.level.dirty)
        backups=list((self.project.root/'.editor/blueprints/main').glob('source-*.si'));self.assertEqual(backups[0].read_bytes(),old)
        self.assertEqual(Workspace(self.project).document('main').logic.mode,'blueprint')
    def test_invalid_draft_saved_without_replacing_script(self):
        logic=self.enable();self.level.save();old=self.project.read_file('main','test.si')
        graph=next(iter(logic.blueprint.graphs.values()));graph.edges.clear();self.level.save()
        self.assertEqual(self.project.read_file('main','test.si'),old);self.assertEqual(logic.generation_status,'invalid')
        restored=Workspace(self.project).document('main').logic;self.assertEqual(restored.mode,'blueprint')
        self.assertFalse(restored.blueprint.graphs[graph.id].edges)
    def test_source_guard_and_convert_to_handwritten(self):
        logic=self.enable();self.level.save()
        self.level.text_document('test.si').set_text('overwrite')
        self.assertTrue(self.level.text_document('test.si').dirty)
        self.level.text_document('second.si').set_text('// unaffected')
        logic.use_handwritten();self.level.text_document('test.si').set_text('// handwritten')
        self.level.save();self.assertEqual(self.project.read_file('main','test.si'),b'// handwritten')
        self.assertEqual(logic.mode,'handwritten');self.assertTrue(logic.blueprint.graphs)
    def test_external_edit_after_preview_conflicts_and_preserves_buffers(self):
        logic=self.enable();self.level.save();logic.generate(logic.context())
        self.project.write_file('main','test.si',b'// external change')
        next(iter(logic.blueprint.graphs.values())).view={'zoom':2}
        with self.assertRaisesRegex(ProjectError,'冲突'):self.level.save()
        self.assertEqual(self.project.read_file('main','test.si'),b'// external change');self.assertTrue(logic.dirty)
    def test_unsaved_handwritten_buffer_blocks_takeover(self):
        self.level.text_document('test.si').set_text('// unsaved')
        with self.assertRaises(ProjectError):self.enable()
        self.assertEqual(self.level.text_document('test.si').text,'// unsaved')
    def test_permission_failure_keeps_dirty_and_finishes(self):
        logic=self.enable()
        with patch('tclevel.blueprint.storage.atomic_write',side_effect=PermissionError('denied')):
            with self.assertRaises(PermissionError):self.level.save()
        self.assertTrue(logic.dirty)
    def test_interrupted_two_file_commit_recovers(self):
        from tclevel.project import atomic_write
        store=BlueprintStore(self.project);path=store.path('main');old=self.project.read_file('main','test.si');calls=[]
        def interrupt(target,data):
            calls.append(target)
            if len(calls)==3:raise KeyboardInterrupt()
            atomic_write(target,data)
        with patch('tclevel.blueprint.storage.atomic_write',side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):store.commit('main',b'{"draft":1}',b'// generated',script_digest(old))
        store.recover_pending();self.assertEqual(path.read_bytes(),b'{"draft":1}');self.assertEqual(self.project.read_file('main','test.si'),b'// generated')
    def test_unknown_or_corrupt_draft_kept_readonly(self):
        store=BlueprintStore(self.project);path=store.path('main');path.parent.mkdir(parents=True)
        for payload in [b'{"format_version":77}',b'{broken']:
            path.write_bytes(payload);logic=Workspace(self.project).document('main').logic
            self.assertIsNotNone(logic.readonly_reason);self.assertFalse(logic.dirty)
            with self.assertRaises(ProjectError):logic.enable_blueprint(make_empty_blueprint(logic.context()),confirmed=True)
            self.assertEqual(path.read_bytes(),payload)
    def test_guard_lazily_reads_existing_mode(self):
        self.enable();self.level.save();level=Workspace(self.project).document('main')
        level.text_document('test.si').set_text('// editable')
        self.assertEqual(level.text_document('test.si').text,'// editable')
        self.assertTrue(level.text_document('test.si').dirty)
    def test_invalid_ui_does_not_prevent_saving_graph_draft(self):
        logic=self.enable();self.level.save();old=self.project.read_file('main','test.si')
        self.level.text_document('ui.txt').set_text('[broken')
        next(iter(logic.blueprint.graphs.values())).view={'zoom':2}
        self.level.save();self.assertEqual(self.project.read_file('main','test.si'),old)
        self.assertEqual(logic.generation_status,'invalid')

    def test_undo_does_not_restore_obsolete_generation_digest(self):
        logic=self.enable();self.level.save();graph=next(g for g in logic.blueprint.graphs.values() if g.function=='check_output');ret=next(n for n in graph.nodes.values() if n.kind=='return_result')
        logic.history.apply('win',lambda:ret.properties.__setitem__('result','win'));self.level.save();expected=logic.blueprint.generation['script_digest']
        logic.history.undo();self.assertEqual(logic.blueprint.generation['script_digest'],expected)

if __name__=='__main__':unittest.main()
