import unittest
from unittest.mock import patch
import subprocess
from pathlib import Path
from tclevel.simplex import run_worker

class WorkerTests(unittest.TestCase):
    def test_packaged_editor_uses_console_worker_beside_it(self):
        with patch('tclevel.simplex.sys.frozen',True,create=True),patch('tclevel.simplex.sys.executable',str(Path('release/TCLevelEditor.exe').resolve())),patch('tclevel.simplex.subprocess.run',return_value=subprocess.CompletedProcess([],0,'TC_CHECK_RESULT:{"status":"ok"}\n','')) as run:
            self.assertEqual(run_worker('','.')['status'],'ok')
            self.assertEqual(Path(run.call_args.args[0][0]).name,'TCCompilerWorker.exe')
            self.assertNotIn('--compiler-worker',run.call_args.args[0])
    def test_timeout_is_explicit(self):
        with patch('tclevel.simplex.subprocess.run',side_effect=subprocess.TimeoutExpired('worker',1)):
            self.assertEqual(run_worker('','.',timeout=1)['status'],'timeout')
    def test_crash_is_explicit(self):
        with patch('tclevel.simplex.subprocess.run',return_value=subprocess.CompletedProcess([],9,'','crashed')):
            self.assertEqual(run_worker('','.')['status'],'compiler_crash')
    def test_worker_has_no_machine_code_execution_path(self):
        text=(Path(__file__).parents[1]/'src/tclevel/compiler_worker.py').read_text(encoding='utf-8')
        self.assertNotIn('VirtualAlloc',text);self.assertNotIn('CFUNCTYPE',text)

