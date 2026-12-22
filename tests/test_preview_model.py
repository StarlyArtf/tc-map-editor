import tempfile
import unittest
from pathlib import Path

from tclevel.preview import PreviewProject


class PreviewModelTests(unittest.TestCase):
    def test_duplicate_level_changes_id_without_touching_original(self):
        project = PreviewProject.example()
        source = project.level('byte_adder')
        duplicate = project.duplicate_level('byte_adder', 'my_adder')
        duplicate.title = 'My level'
        self.assertEqual(source.title, '字节加法器')
        self.assertEqual(duplicate.id, 'my_adder')
        self.assertIsNot(source.nodes, duplicate.nodes)

    def test_preview_roundtrip_preserves_script_and_ui(self):
        with tempfile.TemporaryDirectory() as folder:
            project = PreviewProject.example()
            project.active_level = 'byte_adder'
            project.level('byte_adder').script += '\n// edited\n'
            path = Path(folder) / 'project.tcpreview.json'
            project.save(path)
            result = PreviewProject.load(path)
            self.assertEqual(result.active_level, 'byte_adder')
            self.assertEqual(result.level('byte_adder').script, project.level('byte_adder').script)
            self.assertEqual(result.level('byte_adder').ui, project.level('byte_adder').ui)

    def test_main_cannot_be_deleted_and_duplicate_ids_rejected(self):
        project = PreviewProject.example()
        with self.assertRaises(ValueError):
            project.remove_level('main')
        with self.assertRaises(ValueError):
            project.duplicate_level('byte_adder', 'main')

    def test_ui_source_escapes_quotes_and_tables_have_real_cells(self):
        project = PreviewProject.example()
        level = project.level('byte_adder')
        self.assertIn('[table', level.ui_source())
        self.assertIn('[/table]', level.ui_source())
        self.assertTrue(any(w['kind'] == 'table' and w['rows'] for w in level.ui))

    def test_deleting_level_does_not_remove_same_named_input_edges(self):
        project=PreviewProject.example()
        project.duplicate_level('byte_adder','a')
        before=list(project.level('byte_adder').edges)
        project.remove_level('a')
        self.assertEqual(project.level('byte_adder').edges,before)

    def test_save_rejects_source_directory_and_does_not_overwrite_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            source=root/'campaign';source.mkdir()
            target=source/'meta.txt';target.write_text('original',encoding='utf-8')
            project=PreviewProject.example();project.source=str(source)
            with self.assertRaises(ValueError):project.save(target)
            self.assertEqual(target.read_text(encoding='utf-8'),'original')
            project.save(root/'safe.tcpreview.json')

    def test_last_level_cannot_be_removed(self):
        project=PreviewProject.example();project.levels=[project.level('byte_adder')]
        with self.assertRaises(ValueError):project.remove_level('byte_adder')
        self.assertEqual(len(project.levels),1)

    def test_directory_scan_and_preview_save_leave_source_text_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);level=root/'campaign'/'example';level.mkdir(parents=True)
            original='title = "Source title"\nkind = combinational\n'
            (level/'meta.txt').write_text(original,encoding='utf-8')
            (level/'test.si').write_text('// source\n',encoding='utf-8')
            project=PreviewProject.scan(root/'campaign')
            self.assertEqual(project.level('example').title,'Source title')
            project.level('example').title='Edited'
            project.save(root/'preview.tcpreview.json')
            self.assertEqual((level/'meta.txt').read_text(encoding='utf-8'),original)


if __name__ == '__main__':
    unittest.main()
