"""User workflows from the 2026-10-29 experience review."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt,QPointF,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QPushButton
from tclevel.codec import CircuitData,encode_circuit
from PySide6.QtGui import QImage,QColor
from tclevel.project import Project,ProjectError
from tclevel.ui.workbench import MainWindow


class ExperienceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        for name in ['main','a']:
            folder=self.root/'source'/name;folder.mkdir(parents=True)
            (folder/'meta.txt').write_text(f'kind = misc\nsize = 64\ntitle = "{name}"\n',encoding='utf-8')
            (folder/'circuit.data').write_bytes(encode_circuit(CircuitData()))
            (folder/'test.si').write_text('// first\n'+'// line\n'*60,encoding='utf-8')
            (folder/'second.si').write_text('// second\n',encoding='utf-8')
        self.project=Project.create(self.root/'source',self.root/'project')
        self.window=MainWindow(settings_path=self.root/'session.json');self.window.load_project(self.project)
    def tearDown(self):
        self.window.discard_on_close=True;self.window.close();self.tmp.cleanup()

    def test_last_close_detaches_every_editor_and_disables_document_actions(self):
        w=self.window;self.assertTrue(w.close_document('main'))
        self.assertIsNone(w.properties.document);self.assertIsNone(w.designer.level)
        self.assertIsNone(w.file_editor.level);self.assertIsNone(w.blueprint.level)
        self.assertFalse(w.pages.isEnabled());self.assertFalse(w.save_action.isEnabled())
        w.properties.set_field('title','should never apply');self.assertFalse(w.model.dirty)
        w.open_level('a');self.assertTrue(w.pages.isEnabled());self.assertTrue(w.save_action.isEnabled())
        self.assertEqual(w.current_document.id,'a')

    def test_session_keeps_all_tabs_closed_after_restart(self):
        w=self.window;w.close_document('main');w.save_session()
        restored=MainWindow(settings_path=self.root/'session.json')
        try:
            self.assertTrue(restored.restore_session());self.assertEqual(restored.document_tabs.count(),0)
            self.assertIsNone(restored.current_document);self.assertIsNone(restored.blueprint.level)
        finally:restored.discard_on_close=True;restored.close()

    def test_pending_component_fields_are_saved_without_separate_apply(self):
        w=self.window;doc=w.current_document;c=doc.circuit.add(4,2,2)
        w.circuit_view.rebuild();w.circuit_view.select_ids([c.permanent_id]);w.save_all()
        w.component_fields['user_label'].setText('new label')
        self.assertTrue(w.save_all())
        self.assertEqual(doc.circuit.component(c.permanent_id).user_label,'new label')
        from tclevel.codec import decode_circuit
        self.assertEqual(decode_circuit(self.project.read_file('main','circuit.data')).components[0].user_label,'new label')

    def test_selection_and_level_change_commit_pending_properties(self):
        w=self.window;doc=w.current_document;a=doc.circuit.add(4,2,2);b=doc.circuit.add(4,10,10)
        w.circuit_view.rebuild();w.circuit_view.select_ids([a.permanent_id])
        w.component_fields['user_label'].setText('first');w.circuit_view.select_ids([b.permanent_id])
        self.assertEqual(doc.circuit.component(a.permanent_id).user_label,'first')
        w.component_fields['user_label'].setText('second');w.open_level('a')
        self.assertEqual(doc.circuit.component(b.permanent_id).user_label,'second')

    def test_invalid_pending_properties_block_save_and_navigation(self):
        w=self.window;doc=w.current_document;c=doc.circuit.add(4,2,2)
        w.circuit_view.rebuild();w.circuit_view.select_ids([c.permanent_id]);w.save_all()
        w.component_fields['word_size'].setText('invalid')
        self.assertFalse(w.save_all());w.open_level('a')
        self.assertIs(w.current_document,doc);self.assertEqual(w.component_fields['word_size'].text(),'invalid')
        self.assertFalse(w.close_document('main'))

    def test_external_text_change_blocks_all_level_writes_and_keeps_buffers(self):
        doc=self.window.current_document;doc.circuit.add(4,3,4);before=self.project.read_file('main','circuit.data')
        doc.set_metadata('title','internal');file=doc.path/'meta.txt';external=b'kind = misc\nsize = 64\ntitle = "external"\n';file.write_bytes(external)
        with self.assertRaisesRegex(ProjectError,'meta.txt'):doc.save()
        self.assertEqual(file.read_bytes(),external);self.assertEqual(self.project.read_file('main','circuit.data'),before)
        self.assertTrue(doc.dirty)

    def test_external_changes_in_scripts_ui_and_circuit_are_protected(self):
        doc=self.window.current_document
        for name in ['second.si','ui.txt','test.si']:
            with self.subTest(name=name):
                text=doc.text_document(name);text.set_text('// internal\n');path=doc.path/name;path.write_bytes(b'// external\n')
                with self.assertRaises(ProjectError):doc.save()
                self.assertEqual(path.read_bytes(),b'// external\n');path.write_bytes(text.original);text.set_text(text.original.decode('utf-8'))
        doc.circuit.add(4,3,4);path=doc.path/'circuit.data';path.write_bytes(encode_circuit(CircuitData()))
        # The fixture's original empty circuit has identical bytes: create an actual external difference.
        other=bytearray(path.read_bytes());other[-1]^=1;path.write_bytes(other)
        with self.assertRaisesRegex(ProjectError,'circuit.data'):doc.save()
        self.assertEqual(path.read_bytes(),bytes(other))

    def test_save_all_preflights_other_documents_before_any_write(self):
        w=self.window;main=w.current_document;main.set_metadata('title','internal main');before=self.project.read_file('main','meta.txt')
        w.open_level('a');a=w.current_document;a.set_metadata('title','internal a');(a.path/'meta.txt').write_text('title = "external"\n',encoding='utf-8')
        self.assertFalse(w.save_all());self.assertEqual(self.project.read_file('main','meta.txt'),before)

    def test_edits_preserve_tree_items_selection_and_collapsed_state(self):
        w=self.window;root=w.tree.topLevelItem(0);item=root.child(1);w.tree.setCurrentItem(item);root.setExpanded(False)
        w.current_document.set_metadata('title','renamed');w.changed()
        self.assertIs(w.tree.currentItem(),item);self.assertIs(w.tree.topLevelItem(0),root);self.assertFalse(root.isExpanded())
        self.assertIn('renamed',next(root.child(i).text(0) for i in range(root.childCount()) if root.child(i).data(0,Qt.UserRole)=='main'))

    def test_keyboard_activation_opens_levels_and_palette_search_matches_symbols(self):
        w=self.window;root=w.tree.topLevelItem(0);item=next(root.child(i) for i in range(root.childCount()) if root.child(i).data(0,Qt.UserRole)=='a')
        w.tree.itemActivated.emit(item,0);self.assertEqual(w.current_document.id,'a')
        w.palette_search.setText('NAND');self.assertGreater(w.palette.count(),0)
        for i in range(w.palette.count()):self.assertIn('nand',(w.palette.item(i).text()+w.palette.item(i).toolTip()).lower())
        w.palette_search.setText('not-a-component-xyz');self.assertEqual(w.palette.count(),0)
        self.assertTrue(w.palette_empty.isVisibleTo(w.palette_panel))

    def test_right_click_is_safe_and_explicit_eraser_can_be_cancelled(self):
        w=self.window;view=w.circuit_view;c=w.current_document.circuit.add(4,2,2)
        view.rebuild();w.resize(1200,800);w.show();self.app.processEvents();view.fit_all()
        point=view.mapFromScene(QPointF(40,40))
        QTest.mouseClick(view.viewport(),Qt.RightButton,Qt.NoModifier,point)
        self.assertEqual(len(w.current_document.circuit.data.components),1)
        w.erase_button.setChecked(True);self.assertTrue(view.erase_mode)
        QTest.mouseClick(view.viewport(),Qt.RightButton,Qt.NoModifier,point)
        self.assertFalse(view.erase_mode);self.assertFalse(w.erase_button.isChecked())
        w.erase_button.setChecked(True);QTest.mouseClick(view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        self.assertEqual(len(w.current_document.circuit.data.components),0)
        view.undo();self.assertEqual(len(w.current_document.circuit.data.components),1)

    def test_keyboard_can_place_a_component_without_mouse(self):
        w=self.window;w.open_level('a');w.palette_search.setText('nand');self.assertGreater(w.palette.count(),0)
        before=len(w.current_document.circuit.data.components)
        w.palette.itemActivated.emit(w.palette.item(0))
        self.assertEqual(len(w.current_document.circuit.data.components),before+1)
        self.assertIsNone(w.circuit_view.placement_kind)

    def test_circuit_uses_canvas_wiring_without_pin_connection_dialog(self):
        w=self.window;doc=w.current_document;a=doc.circuit.add(2,0,0);b=doc.circuit.add(4,10,0);w.circuit_view.rebuild()
        self.assertFalse(hasattr(w,'circuit_connection_dialog'))
        self.assertFalse(any('引脚连线' in button.text() for button in w.findChildren(QPushButton)))
        self.assertNotIn('引脚连线',w.circuit_hint)
        w.show();self.app.processEvents();view=w.circuit_view;view.fit_all();w.link_button.setChecked(True)
        first=doc.circuit.pin(a.permanent_id,'out',0);second=doc.circuit.pin(b.permanent_id,'in',0)
        start=view.mapFromScene(QPointF(first.x*18,first.y*18));end=view.mapFromScene(QPointF(second.x*18,second.y*18))
        QTest.mousePress(view.viewport(),Qt.LeftButton,Qt.NoModifier,start)
        QTest.mouseMove(view.viewport(),end,20);QTest.mouseRelease(view.viewport(),Qt.LeftButton,Qt.NoModifier,end)
        self.assertTrue(doc.circuit.data.wires)

    def test_unlock_action_routes_around_the_visible_component_artwork(self):
        w=self.window;self.project.create_level('b','B');document=w.current_document.circuit
        document.add(59,0,0,user_label='b');target=document.add(59,20,0,user_label='a');document.add(4,10,0)
        sprites=self.root/'sprites';sprites.mkdir()
        sprite=QImage(160,160,QImage.Format_ARGB32);sprite.fill(QColor('red'));sprite.save(str(sprites/'com_and_bit.png'))
        w.circuit_view.set_sprite_directory(sprites);w.circuit_view.select_ids([target.permanent_id])
        before=[(c.permanent_id,c.x,c.y) for c in document.data.components]
        with patch('tclevel.ui.workbench.QInputDialog.getItem',return_value=('单个前置',True)), \
             patch('tclevel.ui.workbench.QInputDialog.getText',return_value=('b',True)):
            w.unlock_rule()
        self.assertTrue(document.data.wires)
        self.assertTrue(any(abs(y)>=5 for wire in document.data.wires for x,y in wire.points))
        self.assertEqual([(c.permanent_id,c.x,c.y) for c in document.data.components],before)

    def test_pending_property_survives_deselect_without_deleting_signal_receiver(self):
        w=self.window;doc=w.current_document;a=doc.circuit.add(4,2,2);b=doc.circuit.add(4,10,10)
        w.circuit_view.rebuild();w.circuit_view.select_ids([a.permanent_id]);w.component_fields['user_label'].setText('keep me')
        w.circuit_view.select_ids([b.permanent_id]);self.app.processEvents()
        self.assertEqual(doc.circuit.component(a.permanent_id).user_label,'keep me')
        self.assertEqual(w.inspected_component_id,b.permanent_id)

    def test_focus_mode_keeps_small_window_usable_and_restores_panels_on_request(self):
        w=self.window;w.resize(1000,680);w.show();self.app.processEvents()
        w.focus_action.setChecked(True);w.pages.setCurrentIndex(4);self.app.processEvents()
        self.assertTrue(w.tree_panel.isHidden());self.assertTrue(w.blueprint.library_panel.isHidden())
        self.assertTrue(w.blueprint.property_scroll.isHidden());self.assertTrue(w.blueprint.source_tabs.isHidden())
        self.assertGreaterEqual(w.blueprint.canvas.viewport().width(),600)
        self.assertLessEqual(w.minimumSizeHint().width(),1000)
        w.focus_action.setChecked(False);self.app.processEvents()
        self.assertTrue(w.tree_panel.isHidden());self.assertTrue(w.blueprint.library_panel.isHidden())
        self.assertTrue(w.adaptive_panels_action.isEnabled());w.adaptive_panels_action.trigger();self.app.processEvents()
        self.assertFalse(w.tree_panel.isHidden());self.assertFalse(w.blueprint.library_panel.isHidden())

    def test_pending_properties_do_not_interrupt_next_component_drag(self):
        w=self.window;doc=w.current_document;a=doc.circuit.add(4,0,0);b=doc.circuit.add(4,10,10)
        w.resize(1200,850);w.show();w.circuit_view.rebuild();self.app.processEvents();view=w.circuit_view;view.fit_all()
        view.select_ids([a.permanent_id]);w.component_fields['user_label'].setText('pending')
        start=view.mapFromScene(view.nodes[b.permanent_id].scenePos());end=start+QPoint(55,35)
        QTest.mousePress(view.viewport(),Qt.LeftButton,Qt.NoModifier,start);self.app.processEvents()
        QTest.mouseMove(view.viewport(),end,20);QTest.mouseRelease(view.viewport(),Qt.LeftButton,Qt.NoModifier,end);self.app.processEvents()
        self.assertNotEqual((doc.circuit.component(b.permanent_id).x,doc.circuit.component(b.permanent_id).y),(10,10))
        self.assertIsNone(view.drag_origin);self.assertEqual(doc.circuit.component(a.permanent_id).user_label,'pending')

    def test_undo_redo_with_pending_properties_keeps_components_and_history(self):
        w=self.window;doc=w.current_document;a=doc.circuit.add(4,0,0);doc.circuit.add(4,10,10)
        w.circuit_view.rebuild();w.circuit_view.select_ids([a.permanent_id]);w.component_fields['user_label'].setText('pending')
        w.circuit_view.undo();self.assertEqual(len(doc.circuit.data.components),2)
        self.assertEqual(doc.circuit.component(a.permanent_id).user_label,'')
        w.circuit_view.redo();self.assertEqual(len(doc.circuit.data.components),2)
        self.assertEqual(doc.circuit.component(a.permanent_id).user_label,'pending')
