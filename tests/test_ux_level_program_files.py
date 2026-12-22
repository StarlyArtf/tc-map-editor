"""Entry points and native saving for optional ISA/assembly level files."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow


class LevelProgramFilesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.root = Path(self.tmp.name)
        source = self.root / 'source'
        for identifier in ('main', 'a'):
            folder = source / identifier;folder.mkdir(parents=True)
            (folder / 'meta.txt').write_text('kind = misc\nsize = 64\n', encoding='utf-8')
        (source / 'main' / 'default.isa').write_bytes(b'\xef\xbb\xbf// existing ISA\r\n')
        (source / 'main' / 'new_program.asm').write_text('; existing assembly\n', encoding='utf-8')
        self.project = Project.create(source, self.root / 'project')
        self.window = MainWindow(settings_path=self.root / 'session.json');self.window.load_project(self.project)
        self.window.pages.setCurrentWidget(self.window.file_editor)

    def tearDown(self):
        self.window.discard_on_close = True;self.window.close();self.tmp.cleanup()

    def open_shortcut(self, name):
        self.window.file_editor.file_shortcuts[name].click();self.app.processEvents()
        self.assertEqual(self.window.file_editor.current_relative, name)
        self.assertFalse(self.window.file_editor.editor.isReadOnly())

    def test_both_shortcuts_open_existing_level_files(self):
        for name, text in [('default.isa', '// existing ISA\n'), ('new_program.asm', '; existing assembly\n')]:
            self.open_shortcut(name)
            self.assertEqual(self.window.file_editor.editor.toPlainText(), text)

    def test_missing_files_are_available_without_creating_or_dirtying_them(self):
        self.window.open_level('a');doc = self.window.current_document
        for name in ('default.isa', 'new_program.asm'):
            self.open_shortcut(name)
            self.assertEqual(self.window.file_editor.editor.toPlainText(), '')
            self.assertIn('Ctrl+S', self.window.file_editor.editor.placeholderText())
            self.assertFalse(self.project.file_path('a', name).exists())
        self.assertFalse(doc.dirty)
        self.assertTrue(self.window.save_current())
        self.assertFalse(any(self.project.file_path('a', name).exists() for name in ('default.isa', 'new_program.asm')))

    def test_editing_missing_files_creates_them_on_save(self):
        self.window.open_level('a')
        for name, text in [('default.isa', '// ISA draft\n'), ('new_program.asm', '; assembly draft\n')]:
            self.open_shortcut(name);self.window.file_editor.editor.setPlainText(text)
            self.assertFalse(self.project.file_path('a', name).exists())
        self.assertTrue(self.window.save_current())
        self.assertEqual(self.project.read_file('a', 'default.isa'), b'// ISA draft\n')
        self.assertEqual(self.project.read_file('a', 'new_program.asm'), b'; assembly draft\n')
        self.assertFalse((self.root / 'source' / 'a' / 'default.isa').exists())

    def test_switching_files_and_levels_preserves_independent_drafts(self):
        self.open_shortcut('default.isa');self.window.file_editor.editor.setPlainText('// main draft\n')
        self.open_shortcut('new_program.asm');self.window.file_editor.editor.setPlainText('; main draft\n')
        self.window.open_level('a');self.open_shortcut('default.isa')
        self.window.file_editor.editor.setPlainText('// a draft\n')
        self.window.open_level('main')
        self.assertEqual(self.window.file_editor.current_relative, 'new_program.asm')
        self.assertEqual(self.window.file_editor.editor.toPlainText(), '; main draft\n')
        self.open_shortcut('default.isa');self.assertEqual(self.window.file_editor.editor.toPlainText(), '// main draft\n')
        self.window.open_level('a');self.assertEqual(self.window.file_editor.editor.toPlainText(), '// a draft\n')

    def test_undo_redo_and_save_preserve_bom_and_newline(self):
        self.open_shortcut('default.isa');editor = self.window.file_editor.editor
        editor.setPlainText('// changed ISA\n')
        self.window.undo();self.assertEqual(editor.toPlainText(), '// existing ISA\n')
        self.window.redo();self.assertEqual(editor.toPlainText(), '// changed ISA\n')
        self.assertTrue(self.window.save_current())
        self.assertEqual(self.project.read_file('main', 'default.isa'), b'\xef\xbb\xbf// changed ISA\r\n')
        self.assertEqual((self.root / 'source' / 'main' / 'default.isa').read_bytes(), b'\xef\xbb\xbf// existing ISA\r\n')

    def test_external_changes_are_not_overwritten(self):
        self.open_shortcut('new_program.asm');self.window.file_editor.editor.setPlainText('; draft\n')
        self.project.file_path('main', 'new_program.asm').write_bytes(b'; external\n')
        with patch.object(self.window, 'show_error') as error:
            self.assertFalse(self.window.save_current());self.assertIn('外部修改冲突', error.call_args.args[0])
        self.assertEqual(self.project.read_file('main', 'new_program.asm'), b'; external\n')
        self.assertEqual(self.window.file_editor.editor.toPlainText(), '; draft\n')

    def test_reveal_missing_file_opens_existing_level_directory(self):
        self.window.open_level('a');self.open_shortcut('default.isa')
        with patch('tclevel.ui.file_editor.QDesktopServices.openUrl') as open_url:
            self.window.file_editor.reveal()
        self.assertEqual(Path(open_url.call_args.args[0].toLocalFile()), self.project.level_path('a'))
