import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import QEventLoop,QTimer
from PySide6.QtWidgets import QApplication,QLabel

from tclevel.game_assets import TEMPLATES
from tclevel.ui.workbench import ProjectWizard


class BundledProjectModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.wizards=[]

    def tearDown(self):
        for wizard in self.wizards:
            if getattr(wizard,'import_job',None):wizard.cancel_import()
            wizard.reject();wizard.deleteLater()
        self.app.processEvents();self.temp.cleanup()

    def wizard(self):
        wizard=ProjectWizard();self.wizards.append(wizard);return wizard

    def wait_for_import(self,wizard):
        deadline=time.monotonic()+8;loop=QEventLoop();poll=QTimer()
        def finish():
            if getattr(wizard,'import_job',None) is None or time.monotonic()>=deadline:loop.quit()
        poll.timeout.connect(finish);poll.start(10);loop.exec();poll.stop()
        self.assertIsNone(getattr(wizard,'import_job',None),'creation worker did not finish')

    def test_install_tree_contains_all_bundled_template_packages(self):
        for package,marker in (
            ('native_campaign','main/meta.txt'),('native_bootstrap','nand_gate/meta.txt'),('native_tools','foundry/meta.txt'),
        ):
            self.assertTrue((TEMPLATES/package/marker).is_file(),f'{package}/{marker}')

    def test_blank_and_original_modes_do_not_look_for_an_installed_game(self):
        with patch('tclevel.ui.workbench.installed_campaign',return_value=None) as lookup:
            wizard=self.wizard()
            self.assertTrue(wizard.bundled);self.assertIsNone(wizard.local_campaign)
            wizard.destination_path.setText(str(self.root/'independent-project'))
            for mode in (True,'builtin'):
                wizard.creation_mode.setCurrentIndex(wizard.creation_mode.findData(mode));self.app.processEvents()
                self.assertTrue(wizard.source_section.isHidden(),mode)
                self.assertTrue(wizard.scan_label.isHidden(),mode)
                self.assertIn('无需选择游戏目录',wizard.mode_info.text())
                self.assertTrue(wizard.blank_button.isEnabled() if mode is True else wizard.create_button.isEnabled())
            lookup.assert_not_called()

    def test_other_campaign_mode_only_requests_a_campaign_folder(self):
        with patch('tclevel.ui.workbench.installed_campaign',return_value=None) as lookup:
            wizard=self.wizard()
            wizard.creation_mode.setCurrentIndex(wizard.creation_mode.findData(False));self.app.processEvents()
            self.assertFalse(wizard.source_section.isHidden())
            self.assertIn('campaign 文件夹',wizard.source_path.placeholderText())
            self.assertIn('Campaign 来源',[label.text() for label in wizard.source_section.findChildren(QLabel)])
            self.assertEqual(wizard.create_button.text(),'导入 campaign')
            self.assertEqual(wizard.source_path.text(),'')
            lookup.assert_not_called()

    def test_blank_project_creation_uses_only_the_bundled_templates(self):
        with patch('tclevel.ui.workbench.installed_campaign',side_effect=AssertionError('installed game lookup is forbidden')):
            wizard=self.wizard();wizard.destination_path.setText(str(self.root/'blank-bundled'));wizard.blank_button.click();self.wait_for_import(wizard)
        self.assertIsNotNone(wizard.project)
        self.assertFalse(wizard.project.source)
        self.assertEqual({level.id for level in wizard.project.levels()},{'main','introduction','nand_gate','not_gate','foundry','sandbox'})

    def test_original_project_creation_uses_only_the_bundled_templates(self):
        with patch('tclevel.ui.workbench.installed_campaign',side_effect=AssertionError('installed game lookup is forbidden')):
            wizard=self.wizard();wizard.creation_mode.setCurrentIndex(wizard.creation_mode.findData('builtin'))
            wizard.destination_path.setText(str(self.root/'original-bundled'));wizard.create_button.click();self.wait_for_import(wizard)
        self.assertIsNotNone(wizard.project)
        self.assertEqual(wizard.project.config.get('template'),'vanilla-2.1.344')
        self.assertIn('main',{level.id for level in wizard.project.levels()})
        self.assertEqual(len(wizard.project.levels()),len([path for path in (TEMPLATES/'native_campaign').glob('*/meta.txt')]))


if __name__=='__main__':
    unittest.main()
