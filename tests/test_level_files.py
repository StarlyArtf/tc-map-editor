import tempfile
import unittest
import os
from unittest.mock import patch
from pathlib import Path

from tclevel.project import Project,ProjectError
from tclevel.workspace import Workspace


class LevelFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);source=self.root/'source/main';source.mkdir(parents=True)
        (source/'meta.txt').write_text('kind = misc\nsize = 64\n',encoding='utf-8')
        (source/'notes.txt').write_bytes(b'\xef\xbb\xbfhello\r\n')
        self.project=Project.create(source.parent,self.root/'project')
        self.doc=Workspace(self.project).document('main')

    def operations(self):
        from importlib.util import find_spec
        self.assertIsNotNone(find_spec('tclevel.level_files'),'缺少关卡文件管理功能')
        from tclevel.level_files import LevelFiles
        return LevelFiles(self.doc)

    def test_create_keeps_user_extension_and_never_replaces_existing_file(self):
        ops=self.operations();ops.create('program.custom.asm')
        self.assertEqual(self.project.read_file('main','program.custom.asm'),b'')
        with self.assertRaises(ProjectError):ops.create('notes.txt')
        self.assertEqual(self.project.read_file('main','notes.txt'),b'\xef\xbb\xbfhello\r\n')

    def test_invalid_name_cannot_escape_level(self):
        for name in ['../outside.txt','sub/file.txt','CON.txt','bad.']:
            with self.subTest(name=name),self.assertRaises(ProjectError):self.operations().create(name)

    def test_import_binary_preserves_bytes_and_requires_explicit_overwrite(self):
        external=self.root/'notes.txt';external.write_bytes(b'\0\xff\x12')
        with self.assertRaises(ProjectError):self.operations().import_file(external)
        self.operations().import_file(external,overwrite=True)
        self.assertEqual(self.project.read_file('main','notes.txt'),b'\0\xff\x12')
        self.assertEqual(external.read_bytes(),b'\0\xff\x12')

    def test_import_clears_old_draft_so_save_cannot_restore_it(self):
        self.doc.text_document('notes.txt').set_text('old draft')
        external=self.root/'notes.txt';external.write_bytes(b'new file')
        self.operations().import_file(external,overwrite=True);self.doc.save()
        self.assertEqual(self.project.read_file('main','notes.txt'),b'new file')

    def test_new_file_cannot_replace_a_missing_files_unsaved_draft(self):
        self.doc.text_document('draft.si').set_text('keep me')
        with self.assertRaises(ProjectError):self.operations().create('draft.si')
        self.assertEqual(self.doc.text_document('draft.si').text,'keep me')

    def test_rename_preserves_unsaved_text_history_and_disk_encoding(self):
        text=self.doc.text_document('notes.txt');text.set_text('changed\n')
        self.operations().rename('notes.txt','renamed.md')
        self.assertIs(self.doc.text_document('renamed.md'),text)
        self.assertNotIn('notes.txt',self.doc.texts)
        self.assertFalse(self.project.file_path('main','notes.txt').exists())
        self.assertEqual(self.project.read_file('main','renamed.md'),b'\xef\xbb\xbfhello\r\n')
        text.undo();self.assertEqual(text.text,'hello\r\n');text.redo();self.doc.save()
        self.assertEqual(self.project.read_file('main','renamed.md'),b'\xef\xbb\xbfchanged\r\n')
        self.assertEqual((self.root/'source/main/notes.txt').read_bytes(),b'\xef\xbb\xbfhello\r\n')

    def test_rename_stays_in_the_original_subdirectory(self):
        self.project.write_file('main','assets/a.bin',b'\0a')
        result=self.operations().rename('assets/a.bin','b.dat')
        self.assertEqual(Path(result),Path('assets/b.dat'))
        self.assertEqual(self.project.read_file('main',result),b'\0a')

    def test_rename_rejects_existing_destination_and_destination_draft(self):
        self.project.write_file('main','other.txt',b'other')
        with self.assertRaises(ProjectError):self.operations().rename('notes.txt','other.txt')
        self.doc.text_document('draft.txt').set_text('draft')
        with self.assertRaises(ProjectError):self.operations().rename('notes.txt','draft.txt')
        self.assertTrue(self.project.file_path('main','notes.txt').exists())

    def test_delete_clears_unsaved_buffer_and_does_not_resurrect_on_save(self):
        self.doc.text_document('notes.txt').set_text('draft')
        self.operations().delete('notes.txt');self.doc.save()
        self.assertNotIn('notes.txt',self.doc.texts)
        self.assertFalse(self.project.file_path('main','notes.txt').exists())

    def test_delete_can_remove_a_draft_without_a_disk_file(self):
        self.doc.text_document('draft.asm').set_text('draft')
        self.operations().delete('draft.asm');self.doc.save()
        self.assertNotIn('draft.asm',self.doc.texts)
        self.assertFalse(self.project.file_path('main','draft.asm').exists())

    def test_external_changes_block_rename_delete_and_overwrite(self):
        self.doc.text_document('notes.txt')
        self.project.write_file('main','notes.txt',b'external')
        external=self.root/'notes.txt';external.write_bytes(b'import')
        for operation in [lambda:self.operations().rename('notes.txt','new.txt'),
                          lambda:self.operations().delete('notes.txt'),
                          lambda:self.operations().import_file(external,overwrite=True)]:
            with self.assertRaisesRegex(ProjectError,'外部修改'):operation()
        self.assertEqual(self.project.read_file('main','notes.txt'),b'external')

    def test_fixed_level_filenames_cannot_be_deleted_or_renamed(self):
        for name in ['meta.txt','circuit.data','test.si','ui.txt']:
            for operation in [lambda:self.operations().delete(name),lambda:self.operations().rename(name,'other.txt')]:
                with self.subTest(name=name),self.assertRaisesRegex(ProjectError,'固定文件'):operation()
        with self.assertRaises(ProjectError):self.operations().rename('notes.txt','test.si')

    @unittest.skipUnless(os.name=='nt','Windows case-only rename')
    def test_case_only_rename_keeps_draft_and_writes_new_casing(self):
        text=self.doc.text_document('notes.txt');text.set_text('draft')
        self.operations().rename('notes.txt','NOTES.TXT');self.doc.save()
        self.assertEqual(self.project.read_file('main','NOTES.TXT'),b'\xef\xbb\xbfdraft')
        self.assertIn('NOTES.TXT',[p.name for p in self.doc.path.iterdir()])

    @unittest.skipUnless(os.name=='nt','Windows case-insensitive buffers')
    def test_rename_does_not_silently_merge_two_distinct_drafts(self):
        from tclevel.workspace import TextDocument
        self.doc.text_document('notes.txt').set_text('draft one')
        second=TextDocument(self.project.file_path('main','NOTES.TXT'),self.project.read_file('main','notes.txt'))
        second.set_text('draft two');self.doc.texts['NOTES.TXT']=second
        with self.assertRaisesRegex(ProjectError,'多个未保存'):self.operations().rename('notes.txt','new.txt')
        self.assertFalse(self.project.file_path('main','new.txt').exists())

    @unittest.skipUnless(os.name=='nt','Windows case-insensitive buffers')
    def test_case_aliases_share_the_same_edit_buffer(self):
        first=self.doc.text_document('notes.txt');first.set_text('draft')
        self.assertIs(self.doc.text_document('NOTES.TXT'),first)

    def test_import_writes_the_same_bytes_that_were_validated(self):
        source=self.root/'meta.txt';valid=b'kind = misc\nsize = 99\n';source.write_bytes(valid)
        read=Path.read_bytes;reads=[]
        def changing_read(path):
            if path==source:
                reads.append(path);return valid if len(reads)==1 else b'kind = ['
            return read(path)
        with patch.object(Path,'read_bytes',changing_read):self.operations().import_file(source,overwrite=True)
        self.assertEqual(self.project.read_file('main','meta.txt'),valid)
        self.assertEqual(len(reads),1)
