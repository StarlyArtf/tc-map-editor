from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import Mock,patch

from tclevel.project import Project, ProjectError
from tclevel.exporting import export_campaign


class ExportDestinationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.project=Project.create_blank(self.root/'project')
        self.destination=self.root/'output/campaign';self.destination.mkdir(parents=True)
        (self.destination/'old_level').mkdir();(self.destination/'old_level/meta.txt').write_bytes(b'old level')
        (self.destination/'main').mkdir();(self.destination/'main/meta.txt').write_bytes(b'old main')
        (self.destination/'main/notes.txt').write_bytes(b'keep nested notes')
        (self.destination/'README.txt').write_bytes(b'keep root notes')

    def test_picker_selection_uses_one_campaign_directory(self):
        from tclevel.exporting import campaign_export_directory
        self.assertEqual(campaign_export_directory(self.root/'chosen'),self.root/'chosen/campaign')
        self.assertEqual(campaign_export_directory(self.destination),self.destination)
        self.assertEqual(campaign_export_directory(self.root/'CAMPAIGN'),self.root/'CAMPAIGN')

    def test_merge_updates_same_files_and_preserves_other_data(self):
        output=export_campaign(self.project,self.destination,existing='merge')
        self.assertEqual(output,self.destination)
        self.assertEqual((output/'main/meta.txt').read_bytes(),self.project.read_file('main','meta.txt'))
        self.assertEqual((output/'main/notes.txt').read_bytes(),b'keep nested notes')
        self.assertEqual((output/'README.txt').read_bytes(),b'keep root notes')
        self.assertEqual((output/'old_level/meta.txt').read_bytes(),b'old level')

    def test_replace_only_clears_campaign_and_preserves_parent(self):
        sibling=self.destination.parent/'outside.txt';sibling.write_bytes(b'outside')
        export_campaign(self.project,self.destination,existing='replace')
        self.assertFalse((self.destination/'old_level').exists())
        self.assertFalse((self.destination/'main/notes.txt').exists())
        self.assertFalse((self.destination/'README.txt').exists())
        self.assertEqual(sibling.read_bytes(),b'outside')
        self.assertTrue((self.destination/'foundry/meta.txt').is_file())
        self.assertEqual(list(self.destination.parent.glob('.tc-export-backup-*')),[])

    def test_choice_is_requested_after_preparation_and_cancel_preserves_target(self):
        choices=[]
        def cancel(destination):
            self.assertEqual(destination,self.destination)
            self.assertTrue(any(self.destination.parent.glob('.tc-import-*/campaign/main/meta.txt')))
            choices.append(destination);return None
        self.assertIsNone(export_campaign(self.project,self.destination,on_existing=cancel))
        self.assertEqual(choices,[self.destination]);self.assertEqual((self.destination/'main/meta.txt').read_bytes(),b'old main')

    def test_invalid_project_does_not_prompt_or_clear(self):
        from tclevel.metadata import MetaDocument,NativeMap
        meta=MetaDocument.parse(self.project.read_file('not_gate','meta.txt').decode('utf-8'))
        meta.set('components_available',NativeMap());self.project.write_file('not_gate','meta.txt',meta.render().encode('utf-8'))
        with patch('builtins.input') as unexpected:
            callback=Mock(return_value='replace')
            with self.assertRaisesRegex(ProjectError,'基础元件'):export_campaign(self.project,self.destination,on_existing=callback)
        callback.assert_not_called();unexpected.assert_not_called()
        self.assertEqual((self.destination/'README.txt').read_bytes(),b'keep root notes')

    def test_failed_publish_rolls_back_complete_original_directory(self):
        from tclevel.exporting import replace_when_ready
        def fail_install(source,destination):
            if Path(source).name=='campaign' and Path(source).parent.name.startswith('.tc-import-'):
                raise OSError('simulated install failure')
            return replace_when_ready(source,destination)
        with patch('tclevel.exporting.replace_when_ready',side_effect=fail_install):
            with self.assertRaisesRegex(OSError,'simulated'):export_campaign(self.project,self.destination,existing='replace')
        self.assertEqual((self.destination/'main/meta.txt').read_bytes(),b'old main')
        self.assertEqual((self.destination/'README.txt').read_bytes(),b'keep root notes')

    def test_late_target_changes_are_preserved_and_export_is_refused(self):
        def change_target(): (self.destination/'late.txt').write_bytes(b'new external edit')
        with self.assertRaisesRegex(ProjectError,'目标.*变化'):
            export_campaign(self.project,self.destination,existing='replace',before_publish=change_target)
        self.assertEqual((self.destination/'late.txt').read_bytes(),b'new external edit')
        self.assertEqual((self.destination/'main/meta.txt').read_bytes(),b'old main')

    def test_rollback_failure_keeps_originals_outside_temporary_cleanup(self):
        from tclevel.exporting import replace_when_ready
        def fail(source,destination):
            if Path(source).parent.name.startswith('.tc-import-') or Path(source).name.startswith('.tc-export-backup-'):
                raise OSError('simulated blocked install and rollback')
            return replace_when_ready(source,destination)
        with patch('tclevel.exporting.replace_when_ready',side_effect=fail):
            with self.assertRaisesRegex(ProjectError,'原目录已保留'):export_campaign(self.project,self.destination,existing='replace')
        backups=list(self.destination.parent.glob('.tc-export-backup-*'));self.assertEqual(len(backups),1)
        self.assertEqual((backups[0]/'main/meta.txt').read_bytes(),b'old main')
        self.assertEqual((backups[0]/'README.txt').read_bytes(),b'keep root notes')

    def test_cleanup_failure_reports_completed_export_and_preserves_backup(self):
        import shutil
        original=shutil.rmtree
        def fail_backup(path,*args,**kwargs):
            if Path(path).name.startswith('.tc-export-backup-'):raise OSError('backup is locked')
            return original(path,*args,**kwargs)
        with patch('tclevel.exporting.shutil.rmtree',side_effect=fail_backup):
            with self.assertRaisesRegex(ProjectError,'导出已完成'):export_campaign(self.project,self.destination,existing='replace')
        self.assertEqual((self.destination/'main/meta.txt').read_bytes(),self.project.read_file('main','meta.txt'))
        backup=next(self.destination.parent.glob('.tc-export-backup-*'))
        self.assertEqual((backup/'README.txt').read_bytes(),b'keep root notes')

    def test_change_at_the_backup_move_is_restored_for_merge_and_replace(self):
        from tclevel.exporting import replace_when_ready
        for mode in ('merge','replace'):
            with self.subTest(mode=mode):
                def change_before_move(source,destination):
                    if Path(source)==self.destination:(self.destination/'late.txt').write_bytes(mode.encode())
                    return replace_when_ready(source,destination)
                with patch('tclevel.exporting.replace_when_ready',side_effect=change_before_move):
                    with self.assertRaisesRegex(ProjectError,'目标.*变化'):export_campaign(self.project,self.destination,existing=mode)
                self.assertEqual((self.destination/'late.txt').read_bytes(),mode.encode())
                self.assertEqual((self.destination/'main/meta.txt').read_bytes(),b'old main')

    def test_new_target_created_at_install_is_not_replaced_without_confirmation(self):
        from tclevel.exporting import _install_campaign
        target=self.root/'new/campaign';choice=Mock(return_value='replace')
        def create_at_install(prepared,destination,*args):
            destination.mkdir();(destination/'new-user-file.txt').write_bytes(b'new user data')
            return _install_campaign(prepared,destination,*args)
        with patch('tclevel.exporting._install_campaign',side_effect=create_at_install):
            with self.assertRaisesRegex(ProjectError,'目标.*变化'):export_campaign(self.project,target,on_existing=choice)
        choice.assert_not_called();self.assertEqual((target/'new-user-file.txt').read_bytes(),b'new user data')

    def test_backup_changed_after_install_is_kept_for_recovery(self):
        from tclevel.exporting import replace_when_ready
        def change_backup_after_install(source,destination):
            result=replace_when_ready(source,destination)
            if Path(source).parent.name.startswith('.tc-import-') and Path(destination)==self.destination:
                backup=next(self.destination.parent.glob('.tc-export-backup-*'))
                (backup/'late-handle-write.txt').write_bytes(b'late write through an old handle')
            return result
        with patch('tclevel.exporting.replace_when_ready',side_effect=change_backup_after_install):
            with self.assertRaisesRegex(ProjectError,'导出已完成.*后续修改'):export_campaign(self.project,self.destination,existing='merge')
        backup=next(self.destination.parent.glob('.tc-export-backup-*'))
        self.assertEqual((backup/'late-handle-write.txt').read_bytes(),b'late write through an old handle')
        self.assertTrue((self.destination/'foundry/meta.txt').is_file())

    def test_volume_root_is_never_an_export_target(self):
        with self.assertRaisesRegex(ProjectError,'磁盘根'):
            export_campaign(self.project,Path(self.root.anchor),existing='replace')

    def test_content_change_with_restored_timestamp_is_detected(self):
        file=self.destination/'README.txt';stat=file.stat()
        def edit():
            file.write_bytes(b'X'*stat.st_size);os.utime(file,ns=(stat.st_atime_ns,stat.st_mtime_ns))
        with self.assertRaisesRegex(ProjectError,'目标.*变化'):
            export_campaign(self.project,self.destination,existing='replace',before_publish=edit)
        self.assertEqual(file.read_bytes(),b'X'*stat.st_size)

    def test_empty_target_does_not_ask_for_clearance(self):
        empty=self.root/'empty/campaign';empty.mkdir(parents=True);choice=Mock(return_value='replace')
        export_campaign(self.project,empty,on_existing=choice)
        choice.assert_not_called();self.assertTrue((empty/'main/meta.txt').is_file())

    def test_linked_parent_is_rejected_before_clearing(self):
        alias=self.root/'alias'
        try:alias.symlink_to(self.destination.parent,target_is_directory=True)
        except OSError:self.skipTest('Directory symlinks are unavailable')
        with self.assertRaisesRegex(ProjectError,'链接'):export_campaign(self.project,alias/'campaign',existing='replace')
        self.assertEqual((self.destination/'main/meta.txt').read_bytes(),b'old main')

    def test_import_source_is_protected_for_both_modes(self):
        imported=Project.create(self.project.campaign,self.root/'imported')
        for mode in ('merge','replace'):
            with self.subTest(mode=mode),self.assertRaises(ProjectError):
                export_campaign(imported,self.project.campaign,existing=mode)
        self.assertTrue(self.project.file_path('main','meta.txt').is_file())

    def test_merge_file_directory_conflict_preserves_original(self):
        (self.destination/'sandbox').write_bytes(b'conflicting user file')
        with self.assertRaisesRegex(ProjectError,'冲突'):
            export_campaign(self.project,self.destination,existing='merge')
        self.assertEqual((self.destination/'sandbox').read_bytes(),b'conflicting user file')
        self.assertEqual((self.destination/'main/meta.txt').read_bytes(),b'old main')

    def test_default_api_still_rejects_nonempty_destination(self):
        with self.assertRaises(ProjectError):export_campaign(self.project,self.destination)

    def test_project_and_source_paths_remain_protected_for_both_modes(self):
        for mode in ('merge','replace'):
            for destination in (self.project.root,self.project.campaign,self.project.root/'nested',self.root):
                with self.subTest(mode=mode,destination=destination),self.assertRaises(ProjectError):
                    export_campaign(self.project,destination,existing=mode)
        self.assertTrue(self.project.file_path('main','meta.txt').is_file())
