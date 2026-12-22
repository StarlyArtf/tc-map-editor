import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tclevel.blueprint.storage import BlueprintStore
from tclevel.catalog import ComponentCatalog
from tclevel.circuit import CircuitDocument, CircuitError
from tclevel.codec import decode_circuit, encode_circuit
from tclevel.compiler_paths import compiler_file, project_compiler
from tclevel.exporting import delete_level
from tclevel.logic_storage import LogicGraphStore
from tclevel.metadata import MetaDocument
from tclevel.project import Project, ProjectError, atomic_write


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = Project.create_blank(self.root / 'project')

    def test_campaign_and_native_components(self):
        catalog = ComponentCatalog()
        self.assertEqual(catalog.data['game_version'], '2.1.344')
        boards = Project.create_original(self.root/'stock').campaign
        self.assertEqual(len(list(boards.glob('*/meta.txt'))), 106)
        for name, kind in [('bit_mux', 66), ('byte_mux', 42), ('symphony_8b_input_events', 93)]:
            meta = MetaDocument.parse((boards / name / 'meta.txt').read_text(encoding='utf-8-sig'))
            self.assertIn(catalog.get(kind).symbol, meta.get('unlocks_components'))
        for file in boards.glob('*/circuit.data'):
            data = file.read_bytes()
            self.assertEqual(encode_circuit(decode_circuit(data)), data, str(file))
        doc = CircuitDocument()
        with self.assertRaises(CircuitError):
            doc.add(41, 0, 0)
        for kind, size in [(42, 8), (66, 1), (93, 8)]:
            self.assertEqual(doc.add(kind, kind * 10, 0).word_size, size)
        self.assertEqual([p['width'] for p in catalog.get(66).pins], [1]*4)
        self.assertEqual([(p['x'], p['y'], p['width']) for p in catalog.get(93).pins],
                         [(-25,-2,1), (-26,-1,1), (-26,0,16), (25,-2,1), (26,-1,8), (26,0,24)])

    def test_compiler_priority(self):
        folder = self.root / 'compiler'
        folder.mkdir()
        (folder / 'compile.dll').touch()
        with patch('tclevel.compiler_paths.sys.frozen', True, create=True), \
                patch('tclevel.compiler_paths.sys.executable', str(self.root / 'editor.exe')):
            self.assertEqual(project_compiler(self.project), str(folder))
            self.assertEqual(compiler_file(None), folder / 'compile.dll')
            self.project.config['compiler_game'] = str(self.root)
            self.assertEqual(project_compiler(self.project), str(self.root))
        (folder / 'compile_real.dll').touch()
        self.assertEqual(compiler_file(folder), folder / 'compile_real.dll')

    def test_copy_is_staged_and_rejects_orphan_sidecars(self):
        p = self.project
        bp = BlueprintStore(p).path('nand_gate')
        bp.parent.mkdir(parents=True)
        bp.write_bytes(b'{}')
        with patch.object(p.localization, 'remap_level', side_effect=OSError):
            with self.assertRaises(OSError):
                p.copy_level('nand_gate', 'copy')
        self.assertFalse((p.campaign / 'copy').exists())
        self.assertFalse(BlueprintStore(p).folder('copy').exists())
        graph = LogicGraphStore(p).path('copy')
        graph.parent.mkdir(parents=True)
        graph.write_bytes(b'preserve')
        with self.assertRaises(ProjectError):
            p.copy_level('nand_gate', 'copy')
        self.assertEqual(graph.read_bytes(), b'preserve')

    def test_failed_restore_can_be_retried(self):
        p = self.project
        for name in ('aaa', 'bbb', 'target'):
            p.create_level(name, name)
        for name in ('aaa', 'bbb'):
            p.write_file(name, 'meta.txt', b'kind = combinational\nnext_level = target\n')
        recovery, _ = delete_level(p, 'target', confirmed=True)
        after = p.read_file('aaa', 'meta.txt')
        self.assertEqual(MetaDocument.parse(after.decode()).get('next_level'), '')

        def fail_second(path, data):
            if path.parent.name == 'bbb':
                raise OSError('write failed')
            atomic_write(path, data)

        with patch('tclevel.project.atomic_write', fail_second):
            with self.assertRaises(OSError):
                p.restore_level(recovery.name)
        self.assertEqual(p.read_file('aaa', 'meta.txt'), after)
        p.restore_level(recovery.name)
        self.assertIn(b'next_level = target', p.read_file('aaa', 'meta.txt'))

    def test_case_insensitive_protection(self):
        for name in ('MAIN', 'Nand_Gate'):
            with self.assertRaises(ProjectError):
                self.project.delete_level(name, confirmed=True)
            with self.assertRaises(ProjectError):
                self.project.rename_level(name, 'other', confirmed=True)

