from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from tclevel.runtime_paths import configure_temp, session_path, writable_directory
from tclevel.project import SessionStore


class RuntimePathsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_preferred_directory_preserves_existing_session(self):
        folder = self.root / 'TCLevelEditor'
        folder.mkdir()
        session = folder / 'session.json'
        session.write_bytes(b'original')
        with patch.dict(os.environ, APPDATA=str(self.root)):
            self.assertEqual(session_path('TCLevelEditor'), session)
        self.assertEqual(list(folder.iterdir()), [session])
        self.assertEqual(session.read_bytes(), b'original')

    def test_unwritable_profile_falls_back_without_changing_project_path(self):
        blocked = self.root / 'blocked'
        blocked.touch()
        self.assertFalse(writable_directory(blocked))
        with patch.dict(os.environ, APPDATA=str(blocked)), \
                patch('tclevel.runtime_paths.local_profiles', return_value=[self.root]):
            store = SessionStore(session_path('TCLevelEditor'))
            self.assertEqual(store.path, self.root / 'TCLevelEditor/session.json')
            store.save(blocked)
            self.assertEqual(store.load()['manifest'], str(blocked.resolve()))

    @unittest.skipUnless(os.name == 'nt', 'Windows process environment')
    def test_missing_temp_uses_writable_process_local_directory(self):
        invalid = str(self.root / 'missing')
        with patch.dict(os.environ, TEMP=invalid, TMP=invalid, TMPDIR=invalid), \
                patch('tclevel.runtime_paths.local_profiles', return_value=[self.root]), \
                patch.object(tempfile, 'tempdir', None):
            configure_temp()
            expected = self.root / 'TCLevelEditor/Temp'
            for key in ('TEMP', 'TMP', 'TMPDIR'):
                self.assertEqual(Path(os.environ[key]), expected)
            with tempfile.TemporaryDirectory() as created:
                self.assertEqual(Path(created).parent, expected)
