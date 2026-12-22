from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tclevel.project import Project,ProjectError
from tclevel.workspace import Workspace
from tclevel.blueprint.storage import BlueprintStore
from tclevel.blueprint.templates import make_empty_blueprint

class BlueprintLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.project=Project.create_blank(Path(self.tmp.name)/'project')
        self.project.create_level('custom','Custom');self.level=Workspace(self.project).document('custom')
        self.level.logic.enable_blueprint(make_empty_blueprint(self.level.logic.context()),confirmed=True);self.level.save()
        self.old=BlueprintStore(self.project).path('custom').read_bytes()
    def tearDown(self):self.tmp.cleanup()
    def test_copy_copies_graph_and_backups_independently(self):
        self.project.copy_level('custom','copied');path=BlueprintStore(self.project).path('copied')
        self.assertEqual(path.read_bytes(),self.old);self.assertTrue(list(path.parent.glob('source-*.si')))
        level=Workspace(self.project).document('copied');self.assertEqual(level.logic.context().level_id,'copied')
        level.logic.blueprint.graphs.clear();self.assertEqual(BlueprintStore(self.project).path('custom').read_bytes(),self.old)
    def test_rename_delete_restore_includes_sidecar(self):
        self.project.rename_level('custom','renamed');store=BlueprintStore(self.project)
        self.assertEqual(store.path('renamed').read_bytes(),self.old);self.assertFalse(store.path('custom').exists())
        recovery=self.project.delete_level('renamed',confirmed=True)
        self.assertFalse(store.path('renamed').exists());self.assertEqual((recovery/'blueprint/test.blueprint.json').read_bytes(),self.old)
        self.project.restore_level(recovery.name);self.assertEqual(store.path('renamed').read_bytes(),self.old)
    def test_native_rename_failure_rolls_back_sidecar(self):
        from pathlib import Path
        original=Path.rename
        def deny(path,target):
            if path==self.project.level_path('custom'):raise PermissionError('denied')
            return original(path,target)
        with patch.object(Path,'rename',deny):
            with self.assertRaises(PermissionError):self.project.rename_level('custom','renamed')
        self.assertTrue(self.project.level_path('custom').exists());self.assertEqual(BlueprintStore(self.project).path('custom').read_bytes(),self.old)
        self.assertFalse(BlueprintStore(self.project).path('renamed').exists())
    def test_restore_collision_preserves_recovery(self):
        recovery=self.project.delete_level('custom',confirmed=True);self.project.create_level('custom','occupied')
        with self.assertRaises(ProjectError):self.project.restore_level(recovery.name)
        self.assertTrue((recovery/'blueprint/test.blueprint.json').exists())
    def test_interrupted_rename_recovers_on_open(self):
        from tclevel.blueprint.lifecycle import BlueprintLifecycle
        edit=BlueprintLifecycle(self.project).prepare('rename','custom','renamed');edit.apply()
        self.assertFalse(BlueprintStore(self.project).path('custom').exists())
        Project.open(self.project.manifest)
        self.assertEqual(BlueprintStore(self.project).path('custom').read_bytes(),self.old)

if __name__=='__main__':unittest.main()
