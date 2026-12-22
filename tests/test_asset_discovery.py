import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock,patch

from tclevel.catalog import discover_component_sprites
from tclevel.ui.property_controls import discover_background_dir


class AssetDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.steam=self.root/'Program Files (x86)/Steam'
        self.library=self.root/'游戏库';self.game=self.library/'steamapps/common/Turing Complete'
        steamapps=self.steam/'steamapps';steamapps.mkdir(parents=True)
        escaped=str(self.library).replace('\\','\\\\')
        (steamapps/'libraryfolders.vdf').write_text('"libraryfolders" { "0" { "path" "'+escaped+'" } }',encoding='utf-8')
        self.registry=MagicMock();self.registry.OpenKey.side_effect=OSError('No registry in fixture')
        self.enterContext(patch.dict(sys.modules,{'winreg':self.registry}))
        self.enterContext(patch.dict(os.environ,{'PROGRAMFILES(X86)':str(self.steam.parent)}))

    def sprites(self,game):
        directory=game/'asset/component_sprites';directory.mkdir(parents=True)
        (directory/'com_and_bit.png').write_bytes(b'png');return directory.resolve()

    def test_blank_project_discovers_sprites_in_secondary_steam_library(self):
        expected=self.sprites(self.game)
        self.assertEqual(discover_component_sprites(),expected)

    def test_default_steam_library_does_not_require_vdf(self):
        (self.steam/'steamapps/libraryfolders.vdf').unlink()
        expected=self.sprites(self.steam/'steamapps/common/Turing Complete')
        self.assertEqual(discover_component_sprites(),expected)

    @unittest.skipUnless(os.name=='nt','Windows Steam registry')
    def test_registry_steam_root_discovers_secondary_library(self):
        expected=self.sprites(self.game)
        self.registry.OpenKey.side_effect=None
        self.registry.QueryValueEx.return_value=(str(self.steam),1)
        with patch.dict(os.environ,{'PROGRAMFILES(X86)':''}):
            self.assertEqual(discover_component_sprites(),expected)

    def test_unreadable_vdf_does_not_hide_default_library(self):
        (self.steam/'steamapps/libraryfolders.vdf').write_bytes(b'\xff')
        expected=self.sprites(self.steam/'steamapps/common/Turing Complete')
        self.assertEqual(discover_component_sprites(),expected)

    def test_project_resource_directory_has_priority_over_installed_game(self):
        self.sprites(self.game);configured=self.root/'chosen-game';expected=self.sprites(configured)
        self.assertEqual(discover_component_sprites('',configured),expected)

    def test_missing_project_resource_directory_falls_back_to_installed_game(self):
        expected=self.sprites(self.game)
        self.assertEqual(discover_component_sprites('',self.root/'missing'),expected)

    def test_no_installed_game_returns_none(self):
        self.assertIsNone(discover_component_sprites())

    def test_backgrounds_still_use_secondary_library(self):
        directory=self.game/'asset/backgrounds';directory.mkdir(parents=True)
        (directory/'0.png').write_bytes(b'png')
        self.assertEqual(discover_background_dir(),directory.resolve())
