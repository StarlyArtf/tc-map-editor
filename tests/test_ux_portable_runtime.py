import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from tclevel import catalog,compiler_paths


class PortableRuntimeTests(unittest.TestCase):
    def test_portable_compiler_is_found_inside_the_application_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);compiler=root/'compiler';compiler.mkdir()
            real=compiler/'compile_real.dll';real.write_bytes(b'compiler')
            (compiler/'libgcc_s_seh-1.dll').write_bytes(b'runtime')
            frozen=SimpleNamespace(frozen=True,executable=str(root/'TCLevelEditor.exe'))
            with patch.object(compiler_paths,'sys',frozen):
                self.assertEqual(compiler_paths.bundled_directory(),compiler.resolve())
                self.assertEqual(compiler_paths.compiler_file(None),real.resolve())
                project=SimpleNamespace(config={},source='')
                self.assertEqual(Path(compiler_paths.project_compiler(project)),compiler.resolve())

    def test_portable_component_sprites_are_found_without_installing_the_game(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);sprites=root/'assets/component_sprites';sprites.mkdir(parents=True)
            (sprites/'com_and_bit.png').write_bytes(b'png')
            frozen=SimpleNamespace(frozen=True,executable=str(root/'TCLevelEditor.exe'))
            with patch.object(catalog,'sys',frozen,create=True),patch.object(catalog,'installed_game_directories',return_value=iter(())):
                self.assertEqual(catalog.discover_component_sprites(),sprites.resolve())


if __name__=='__main__':
    unittest.main()
