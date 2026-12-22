from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from tclevel.project import Project


class LocalizationRegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        source=self.root/'source'
        for identifier in ('main','a','b'):
            folder=source/identifier
            folder.mkdir(parents=True)
            title='Existing' if identifier=='b' else identifier
            marker='title = (31337_123, `Existing`)\n' if identifier=='b' else f'title = "{title}"\n'
            (folder/'meta.txt').write_text('kind = combinational\nsize = 64\n'+marker,encoding='utf-8')
        self.project=Project.create(source,self.root/'project')

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_id_avoids_existing_level_ids_and_remains_reserved_after_reopen(self):
        from tclevel.localization import LocalizationRegistry
        registry=LocalizationRegistry(self.project)
        with patch('tclevel.localization.secrets.randbelow',side_effect=[123,456]):
            identifier=registry.new_id('a/meta.txt:title')
        self.assertEqual(identifier,'31337_456')
        self.assertTrue(registry.is_reserved('31337_123'))
        self.assertTrue(registry.is_reserved(identifier))

        record=json.loads((self.project.root/'.editor/localization-ids.json').read_text(encoding='utf-8'))
        self.assertEqual(record['ids'][identifier],'a/meta.txt:title')

        reopened=LocalizationRegistry(Project.open(self.project.manifest))
        (self.project.campaign/'a/meta.txt').unlink()
        self.assertTrue(reopened.is_reserved(identifier))
        with patch('tclevel.localization.secrets.randbelow',side_effect=[456,789]):
            self.assertEqual(reopened.new_id('b/meta.txt:title'),'31337_789')

    def test_localize_assigns_fresh_ids_and_never_replaces_an_existing_id(self):
        from tclevel.localization import LocalizationRegistry
        from tclevel.metadata import Localized
        registry=LocalizationRegistry(self.project)
        with patch('tclevel.localization.secrets.randbelow',side_effect=[777,778]) as generate:
            first=registry.localize('a/meta.txt:title','First')
            second=registry.localize('a/meta.txt:title','Second')
        self.assertEqual(first,Localized('31337_777','First'))
        self.assertEqual(second,Localized('31337_778','Second'))
        self.assertEqual(generate.call_count,2)
        existing=Localized('31337_123','Existing')
        self.assertIs(registry.localize('b/meta.txt:title',existing),existing)

    def test_new_levels_receive_distinct_persistent_title_ids(self):
        from tclevel.metadata import Localized,MetaDocument
        self.project.create_level('first','First lesson')
        self.project.create_level('second','Second lesson')
        first=MetaDocument.parse(self.project.read_file('first','meta.txt').decode('utf-8')).get_raw('title')
        second=MetaDocument.parse(self.project.read_file('second','meta.txt').decode('utf-8')).get_raw('title')
        self.assertIsInstance(first,Localized)
        self.assertIsInstance(second,Localized)
        self.assertNotEqual(first.key,second.key)
        reopened=Project.open(self.project.manifest)
        self.assertTrue(reopened.localization.is_reserved(first.key))
        self.assertTrue(reopened.localization.is_reserved(second.key))

    def test_copying_a_level_reassigns_its_localization_ids(self):
        from tclevel.metadata import Localized,MetaDocument
        self.project.copy_level('b','b_copy')
        original=MetaDocument.parse(self.project.read_file('b','meta.txt').decode('utf-8')).get_raw('title')
        copied=MetaDocument.parse(self.project.read_file('b_copy','meta.txt').decode('utf-8')).get_raw('title')
        self.assertEqual(original.key,'31337_123')
        self.assertIsInstance(copied,Localized)
        self.assertNotEqual(copied.key,original.key)
        self.assertEqual(copied.text,original.text)
        self.assertTrue(self.project.localization.is_reserved(copied.key))

    def test_generation_checks_level_files_added_after_registry_opened(self):
        from tclevel.localization import LocalizationRegistry
        registry=LocalizationRegistry(self.project)
        (self.project.campaign/'a/new.txt').write_text('manual id 31337_999\n',encoding='utf-8')
        with patch('tclevel.localization.secrets.randbelow',side_effect=[999,1000]):
            self.assertEqual(registry.new_id('a/new.txt:text'),'31337_1000')


if __name__=='__main__':unittest.main()
