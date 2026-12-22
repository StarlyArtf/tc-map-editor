import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tclevel.project import Project,ProjectError,SessionStore,atomic_write


def hashes(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.source=self.root/'source';(self.source/'main').mkdir(parents=True)
        (self.source/'main/meta.txt').write_text('kind = misc\nsize = 700\n',encoding='utf-8')
        (self.source/'adder').mkdir();(self.source/'adder/meta.txt').write_text('kind = combinational\ntitle = "Adder"\n',encoding='utf-8')
        (self.source/'adder/test.si').write_text('// original\n',encoding='utf-8')
        (self.source/'shared').mkdir();(self.source/'shared/data.bin').write_bytes(b'\x00\xffdata')
        self.original=hashes(self.source)

    def tearDown(self):
        self.assertEqual(hashes(self.source),self.original);self.tmp.cleanup()

    def create(self):return Project.create(self.source,self.root/'project')

    def test_import_is_complete_and_can_reopen_without_source(self):
        project=self.create()
        self.assertEqual(hashes(project.campaign),self.original)
        self.assertEqual({level.id for level in project.levels()},{'main','adder'})
        reopened=Project.open(project.manifest)
        self.assertEqual(reopened.campaign,project.campaign)
        self.assertEqual(reopened.read_file('adder','test.si'),(self.source/'adder/test.si').read_bytes())

    def test_atomic_write_permission_failure_does_not_retry_or_change_original(self):
        target=self.root/'views.json';target.write_bytes(b'original');real_open=os.open;attempts=[]
        def denied(path,*args,**kwargs):
            if Path(path).name.startswith('.tc-write-'):
                attempts.append(path);raise PermissionError(13,'Access denied',str(path))
            return real_open(path,*args,**kwargs)
        with patch('tempfile.TMP_MAX',3),patch('tclevel.project.os.open',side_effect=denied):
            with self.assertRaises(PermissionError):atomic_write(target,b'changed')
        self.assertEqual(len(attempts),1);self.assertEqual(target.read_bytes(),b'original')
        self.assertFalse(list(self.root.glob('.tc-write-*')))

    def test_blank_project_has_minimal_compatibility_and_no_source_dependency(self):
        from tclevel.codec import decode_circuit
        from tclevel.metadata import MetaDocument
        project=Project.create_blank(self.root/'blank')
        self.assertEqual({level.id for level in project.levels()},{'main','introduction','nand_gate','not_gate','foundry','sandbox'});self.assertFalse(project.source)
        meta=MetaDocument.parse(project.read_file('main','meta.txt').decode('utf-8'));self.assertEqual(meta.get('kind'),'misc');self.assertTrue(meta.get('no_panel'));self.assertEqual(meta.get('size'),700)
        board=decode_circuit(project.read_file('main','circuit.data'));self.assertEqual(len(board.components),4);self.assertEqual(len(board.wires),3)
        self.assertEqual(len(Project.open(project.manifest).levels()),6)
        with self.assertRaises(ProjectError):Project.create_blank(self.root/'blank')

    def test_cancel_blank_project_leaves_no_partial_directory(self):
        def cancel(*args):raise ProjectError('cancelled')
        with self.assertRaises(ProjectError):Project.create_blank(self.root/'blank',progress=cancel)
        self.assertFalse((self.root/'blank').exists())

    def test_identical_nested_and_existing_destinations_are_refused(self):
        for dest in [self.source,self.source/'nested',self.root,self.root/'project-existing']:
            if dest.name=='project-existing':dest.mkdir()
            with self.assertRaises(ProjectError):Project.create(self.source,dest)

    def test_import_tolerates_temporary_windows_rename_lock(self):
        real_replace=os.replace;attempts=[]
        def locked_once(source,destination):
            attempts.append(source)
            if len(attempts)==1:raise PermissionError(13,'temporary sharing lock')
            return real_replace(source,destination)
        with patch('tclevel.project.os.replace',side_effect=locked_once):project=self.create()
        self.assertEqual(hashes(project.campaign),self.original)

    def test_cancel_import_leaves_no_partial_destination(self):
        def cancel(*args):raise ProjectError('cancelled')
        destination=self.root/'cancelled'
        with self.assertRaises(ProjectError):Project.create(self.source,destination,progress=cancel)
        self.assertFalse(destination.exists())

    def test_import_permission_denied_is_reported_without_tempfile_retry_loop(self):
        original_mkdir=os.mkdir;attempts=[]
        def denied(path,*args,**kwargs):
            if Path(path).name.startswith('.tc-import-'):
                attempts.append(path);raise PermissionError(13,'Access denied',str(path))
            return original_mkdir(path,*args,**kwargs)
        # Bound the OLD stdlib loop for this regression so failure is immediate.
        with patch('tempfile.TMP_MAX',3),patch('tclevel.project.os.mkdir',side_effect=denied):
            with self.assertRaisesRegex(ProjectError,'权限'):
                self.create()
        self.assertEqual(len(attempts),1)
        self.assertFalse((self.root/'project').exists())

    def test_uncreatable_project_parent_has_actionable_permission_error(self):
        blocked=self.root/'blocked';destination=blocked/'project'
        original_mkdir=Path.mkdir
        def denied(path,*args,**kwargs):
            if path==blocked:raise PermissionError(13,'Access denied',str(path))
            return original_mkdir(path,*args,**kwargs)
        with patch('tclevel.project.Path.mkdir',new=denied):
            with self.assertRaisesRegex(ProjectError,'父目录.*写入权限'):
                Project.create(self.source,destination)
        self.assertFalse(destination.exists())

    def test_create_duplicate_rename_and_recovery_remain_inside_project(self):
        project=self.create();project.create_level('new_level','New level')
        self.assertTrue((project.campaign/'new_level/circuit.data').is_file())
        with self.assertRaises(ProjectError):project.create_level('new_level','Again')
        project.copy_level('adder','adder_copy')
        self.assertEqual(hashes(project.campaign/'adder'),hashes(project.campaign/'adder_copy'))
        project.rename_level('adder_copy','renamed')
        self.assertFalse((project.campaign/'adder_copy').exists())
        recovery=project.delete_level('renamed',confirmed=True)
        self.assertFalse((project.campaign/'renamed').exists())
        self.assertTrue(recovery.is_dir())
        project.restore_level(recovery.name)
        self.assertTrue((project.campaign/'renamed/test.si').is_file())

    def test_invalid_ids_and_main_deletion_are_refused(self):
        project=self.create()
        for identifier in ['../outside','a/b','a\\b','CON','NUL.txt','','..','C:foo','trailing.']:
            with self.assertRaises(ProjectError):project.create_level(identifier,'Bad')
        with self.assertRaises(ProjectError):project.delete_level('main',confirmed=True)
        with self.assertRaises(ProjectError):project.rename_level('main','other',confirmed=True)

    def test_unconfirmed_reference_operation_does_not_change_files(self):
        project=self.create();before=hashes(project.campaign)
        with self.assertRaises(ProjectError):project.delete_level('adder',references=['main:node1'])
        with self.assertRaises(ProjectError):project.rename_level('adder','changed',references=['main:node1'])
        self.assertEqual(hashes(project.campaign),before)

    def test_file_writes_are_atomic_and_cannot_escape_or_overwrite_import(self):
        project=self.create();project.write_file('adder','test.si',b'// edited')
        self.assertEqual(project.read_file('adder','test.si'),b'// edited')
        for relative in ['../../escape','../main/meta.txt','C:/escape']:
            with self.assertRaises(ProjectError):project.write_file('adder',relative,b'bad')
        data=json.loads(project.manifest.read_text(encoding='utf-8'));data['campaign']='../source'
        project.manifest.write_text(json.dumps(data),encoding='utf-8')
        with self.assertRaises(ProjectError):Project.open(project.manifest)

    def test_symlink_escape_is_refused(self):
        project=self.create();link=project.campaign/'adder/escape'
        try:link.symlink_to(self.source,target_is_directory=True)
        except OSError:self.skipTest('symlinks unavailable')
        try:
            with self.assertRaises(ProjectError):project.write_file('adder','escape/main/meta.txt',b'bad')
        finally:link.unlink()

    def test_session_returns_recoverable_missing_project_state(self):
        project=self.create();store=SessionStore(self.root/'session.json')
        store.save(project.manifest,active_level='adder',tab=2,views={'zoom':1.5})
        state=store.load();self.assertEqual(state['active_level'],'adder');self.assertEqual(state['status'],'ready')
        project.manifest.rename(project.manifest.with_suffix('.removed'))
        self.assertEqual(store.load()['status'],'missing')
        self.assertFalse(project.manifest.exists())

    @unittest.skipUnless(os.name=='nt','Windows junction test')
    def test_directory_junction_escape_is_refused(self):
        import subprocess
        project=self.create();link=project.campaign/'adder/escape'
        result=subprocess.run(['cmd','/c','mklink','/J',str(link),str(self.source)],capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        try:
            with self.assertRaises(ProjectError):project.write_file('adder','escape/main/meta.txt',b'bad')
        finally:os.rmdir(link)


if __name__=='__main__':unittest.main()
