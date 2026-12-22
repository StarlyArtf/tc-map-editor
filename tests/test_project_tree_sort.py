import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from tclevel.project import Project
from tclevel.codec import CircuitData,encode_circuit
from tclevel.ui.workbench import MainWindow


class ProjectTreeSortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.project=Project.create_blank(self.root/'project')
        for identifier,title in [('zeta','AAA'),('alpha','ZZZ'),('Beta','BBB')]:
            self.project.create_level(identifier,title)
        self.window=MainWindow(settings_path=self.root/'session.json');self.window.load_project(self.project)

    def tearDown(self):
        self.window.discard_on_close=True;self.window.close();self.window.deleteLater()
        self.app.processEvents();self.tmp.cleanup()

    def ids(self):
        root=self.window.tree.topLevelItem(0)
        return [root.child(i).data(0,Qt.UserRole) for i in range(root.childCount())]

    def sorter(self):
        self.assertTrue(hasattr(self.window,'tree_sort'),'工程关卡需要排序入口')
        return self.window.tree_sort

    def test_button_exposes_three_explicit_sort_modes(self):
        control=self.sorter();button=control.button
        self.assertEqual(button.accessibleName(),'工程关卡排序')
        self.assertEqual([a.data() for a in button.menu().actions()],['az','za','native'])
        self.assertEqual(sum(a.isChecked() for a in button.menu().actions()),1)

    def test_alphabetical_actions_sort_by_id_and_keep_map_first(self):
        control=self.sorter();expected=sorted(set(self.ids())-{'main'},key=lambda s:(s.casefold(),s))
        control.actions['az'].trigger();self.assertEqual(self.ids(),['main',*expected])
        control.actions['za'].trigger();self.assertEqual(self.ids(),['main',*reversed(expected)])

    def test_sort_preserves_open_document_selection_filter_and_unsaved_buffers(self):
        self.window.open_level('alpha');doc=self.window.current_document
        doc.text_document('notes.txt').set_text('unsaved note')
        self.window.search.setText('alpha')
        self.sorter().actions['za'].trigger()
        self.assertIs(self.window.current_document,doc)
        self.assertEqual(self.window.tree.currentItem().data(0,Qt.UserRole),'alpha')
        self.assertEqual(doc.text_document('notes.txt').text,'unsaved note')
        root=self.window.tree.topLevelItem(0)
        self.assertEqual([root.child(i).data(0,Qt.UserRole) for i in range(root.childCount()) if not root.child(i).isHidden()],['alpha'])
        self.assertTrue(doc.dirty)

    def test_sort_persists_per_project_without_changing_game_files(self):
        before={p.relative_to(self.project.campaign):p.read_bytes() for p in self.project.campaign.rglob('*') if p.is_file()}
        self.sorter().actions['za'].trigger()
        self.assertFalse(self.window.model.dirty)
        self.window.load_project(Project.open(self.project.manifest))
        self.assertEqual(self.window.tree_sort.mode,'za')
        self.assertEqual(self.ids()[1:],sorted(self.ids()[1:],key=lambda s:(s.casefold(),s),reverse=True))
        self.assertEqual({p.relative_to(self.project.campaign):p.read_bytes() for p in self.project.campaign.rglob('*') if p.is_file()},before)

    def test_refresh_and_new_level_keep_selected_order(self):
        self.sorter().actions['za'].trigger()
        self.project.create_level('omega','Omega');self.window.refresh_tree()
        self.assertEqual(self.ids()[1:],sorted(self.ids()[1:],key=lambda s:(s.casefold(),s),reverse=True))

    def test_other_project_defaults_independently_and_invalid_preference_is_safe(self):
        self.sorter().actions['za'].trigger()
        other=Project.create_blank(self.root/'other');self.window.load_project(other)
        self.assertEqual(self.window.tree_sort.mode,'az')
        self.window.load_project(self.project,views={'project_tree_sort':'unsupported'})
        self.assertEqual(self.window.tree_sort.mode,'az')

    def test_map_order_uses_unsaved_current_map_and_remembers_mode(self):
        board=self.window.model.document('main').circuit
        board.replace_contents(CircuitData())
        a=board.add(59,0,20,user_label='zeta');b=board.add(59,0,-20,user_label='alpha')
        board.connect((a.permanent_id,'out',0),(b.permanent_id,'in',0))
        before=encode_circuit(board.data);disk=self.project.read_file('main','circuit.data')
        self.sorter().actions['native'].trigger()
        self.assertEqual(self.ids()[:3],['main','zeta','alpha'])
        self.assertEqual(encode_circuit(board.data),before)
        self.assertEqual(self.project.read_file('main','circuit.data'),disk)
        self.assertEqual(self.window.model.views['project_tree_sort'],'native')

    def test_map_order_without_a_readable_board_keeps_all_levels_visible(self):
        self.window.model.document('main').circuit=None
        self.sorter().actions['native'].trigger()
        self.assertEqual(len(self.ids()),len(self.project.levels()))
        self.assertEqual(self.ids()[0],'main')

    def test_malformed_map_metadata_does_not_remove_tree_items(self):
        self.window.model.document('main').text_document('meta.txt').set_text('next_level = ["bad"]\n')
        self.sorter().actions['native'].trigger()
        self.assertEqual(len(self.ids()),len(self.project.levels()))

    def test_refresh_recomputes_order_after_unsaved_map_connections_change(self):
        board=self.window.model.document('main').circuit;board.replace_contents(CircuitData())
        a=board.add(59,0,20,user_label='zeta');b=board.add(59,0,-20,user_label='alpha')
        board.connect((a.permanent_id,'out',0),(b.permanent_id,'in',0))
        self.sorter().actions['native'].trigger();self.assertEqual(self.ids()[:3],['main','zeta','alpha'])
        board.data.wires=[];board.connect((b.permanent_id,'out',0),(a.permanent_id,'in',0))
        self.window.refresh_tree();self.assertEqual(self.ids()[:3],['main','alpha','zeta'])


if __name__=='__main__':unittest.main()
