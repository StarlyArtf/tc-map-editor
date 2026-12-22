import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import tempfile
import unittest
from pathlib import Path
from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage,QColor
from unittest.mock import patch
from tclevel.ui.app import EditorWindow
from tclevel.preview import PreviewProject


class PreviewUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.window = EditorWindow(settings_path=Path(self.tmp.name) / 'session.json')
        self.window.load_project(PreviewProject.example())

    def tearDown(self):
        self.window.discard_on_close = True
        self.window.close()
        self.tmp.cleanup()

    def test_all_requested_pages_and_developer_palette_present(self):
        self.assertEqual(self.window.workspace.count(), 6)
        self.assertIn('底部 UI', [self.window.workspace.tabText(i) for i in range(6)])
        self.assertIn('关卡节点', self.window.palette_names())
        self.assertFalse(self.window.export_action.isEnabled())

    def test_level_kind_uses_game_values_independently_of_category(self):
        self.window.open_level('byte_adder')
        self.assertEqual(self.window.prop_kind.currentData(),'combinational')
        self.assertEqual(self.window.current_level.category,'运算')
        self.window.prop_kind.setCurrentIndex(self.window.prop_kind.findData('sequential'))
        self.assertEqual(self.window.current_level.kind,'sequential')
        self.assertEqual(self.window.current_level.category,'运算')
        values=[self.window.prop_kind.itemData(i) for i in range(self.window.prop_kind.count())]
        self.assertNotIn('运算',values)
        self.assertNotIn('逻辑门',values)

    def test_main_kind_matches_vanilla_misc(self):
        self.assertEqual(self.window.prop_kind.currentData(),'misc')

    def test_custom_background_button_changes_only_current_level(self):
        file=Path(self.tmp.name)/'test-background.png'
        image=QImage(32,32,QImage.Format_ARGB32);image.fill(QColor('#237890'));image.save(str(file))
        main_background=self.window.project.level('main').background
        self.window.open_level('byte_adder')
        with patch('tclevel.ui.property_controls.QFileDialog.getOpenFileNames',return_value=([str(file)],'')):
            self.window.prop_background.add_custom.click()
        custom_id=self.window.current_level.background
        self.assertGreaterEqual(custom_id,9)
        self.assertTrue(self.window.dirty)
        self.assertEqual(self.window.project.level('main').background,main_background)
        self.window.open_level('main')
        self.assertEqual(self.window.prop_background.value(),main_background)
        self.assertGreaterEqual(self.window.prop_background.combo.findData(custom_id),0)
        self.window.open_level('byte_adder')
        self.assertEqual(self.window.prop_background.value(),custom_id)

    def test_property_dropdowns_update_level_and_restore_without_silent_clamp(self):
        self.window.open_level('byte_adder')
        self.window.prop_size.combo.setCurrentIndex(self.window.prop_size.combo.findData(128))
        self.window.prop_background.combo.setCurrentIndex(self.window.prop_background.combo.findData(8))
        self.assertEqual(self.window.current_level.size,128)
        self.assertEqual(self.window.current_level.background,8)
        self.window.prop_size.setValue(1024)
        self.assertEqual(self.window.current_level.size,256)
        self.assertIn('饱和',self.window.prop_size.feedback.text())
        self.window.current_level.size=999
        self.window.open_level('main')
        self.assertEqual(self.window.prop_size.upper_bound,700)
        self.window.open_level('byte_adder')
        self.assertEqual(self.window.current_level.size,999)
        self.assertEqual(self.window.prop_size.value(),999)
        self.assertEqual(self.window.prop_background.value(),8)

    def test_open_level_and_edit_ui_properties(self):
        self.window.open_level('byte_adder')
        self.assertEqual(self.window.current_level.id, 'byte_adder')
        self.assertIn('get_input', self.window.script_editor.toPlainText())
        self.window.designer.select_widget('formula')
        self.window.designer.change_property('text', 'Result')
        self.assertEqual(self.window.designer.selected_widget()['text'], 'Result')
        self.assertIn('Result', self.window.designer.source.toPlainText())

    def test_view_fit_and_undo_move_changes_model(self):
        canvas = self.window.circuit_view
        node = self.window.current_level.nodes[0]
        old = (node['x'], node['y'])
        canvas.move_node(node['id'], old[0] + 40, old[1] + 20)
        self.assertEqual((node['x'], node['y']), (old[0] + 40, old[1] + 20))
        self.window.undo_stack.undo()
        self.assertEqual((node['x'], node['y']), old)
        canvas.fit_all()

    def test_script_compile_reports_unavailable_not_fake_success(self):
        self.window.open_level('byte_adder')
        self.window.check_script()
        self.assertIn('尚未接入', self.window.problem_text())

    def test_move_undo_survives_scene_rebuild_when_add_is_undone(self):
        view = self.window.circuit_view
        original = self.window.current_level.nodes[0]
        old = (original['x'], original['y'])
        view.move_node(original['id'], old[0]+20, old[1]+20)
        view.add_node('Test')
        self.window.undo_stack.undo()
        self.window.undo_stack.undo()
        self.assertEqual((original['x'], original['y']), old)

    def test_search_wraps_without_crashing(self):
        self.window.open_level('byte_adder')
        self.window.find_input.setText('not_existing')
        self.window.find_script()

    def test_actual_mouse_drag_and_middle_pan(self):
        self.window.resize(1260,800)
        self.window.show()
        self.app.processEvents()
        view=self.window.circuit_view
        view.fit_all()
        item=next(iter(view.nodes.values()))
        old=(item.data['x'],item.data['y'])
        start=view.mapFromScene(item.sceneBoundingRect().center())
        QTest.mousePress(view.viewport(),Qt.LeftButton,Qt.NoModifier,start)
        QTest.mouseMove(view.viewport(),start+QPoint(44,22),20)
        QTest.mouseRelease(view.viewport(),Qt.LeftButton,Qt.NoModifier,start+QPoint(44,22))
        self.assertNotEqual((item.data['x'],item.data['y']),old)
        self.window.undo_stack.undo()
        self.assertEqual((item.data['x'],item.data['y']),old)
        before=view.horizontalScrollBar().value()
        point=view.viewport().rect().center()
        QTest.mousePress(view.viewport(),Qt.MiddleButton,Qt.NoModifier,point)
        QTest.mouseMove(view.viewport(),point+QPoint(50,0),20)
        QTest.mouseRelease(view.viewport(),Qt.MiddleButton,Qt.NoModifier,point+QPoint(50,0))
        self.assertNotEqual(before,view.horizontalScrollBar().value())

    def test_snap_records_actual_position_and_undo_restores_non_grid_origin(self):
        self.window.open_level('byte_adder')
        view=self.window.circuit_view;node=view.nodes['a'];old=(node.x(),node.y())
        view.move_node('a',25,57)
        self.assertEqual((node.data['x'],node.data['y']),(node.x(),node.y()))
        self.window.undo_stack.undo()
        self.assertEqual((node.x(),node.y()),old)

    def test_move_refreshes_selected_inspector_and_axis_edit_keeps_other_axis(self):
        self.window.open_level('byte_adder')
        view=self.window.circuit_view;node=view.nodes['a'];node.setSelected(True)
        view.move_node('a',120,160)
        self.assertEqual(self.window.node_fields['x'].value(),120)
        self.assertEqual(self.window.node_fields['y'].value(),160)
        self.window.node_fields['y'].setValue(220)
        self.window.edit_node('y')
        self.assertEqual(node.data['x'],120)

    def test_saved_preview_session_restores_active_document_and_page(self):
        path=Path(self.tmp.name)/'saved.tcpreview.json'
        self.window.project.path=str(path)
        self.window.open_level('byte_adder')
        self.window.workspace.setCurrentIndex(3)
        self.window.script_editor.insertPlainText('// saved edit\n')
        self.assertTrue(self.window.save_project())
        reopened=EditorWindow(settings_path=Path(self.tmp.name)/'session.json')
        try:
            self.assertTrue(reopened.restore_session())
            self.assertEqual(reopened.current_level.id,'byte_adder')
            self.assertEqual(reopened.workspace.currentIndex(),3)
            self.assertIn('// saved edit',reopened.script_editor.toPlainText())
        finally:
            reopened.discard_on_close=True
            reopened.close()


if __name__ == '__main__':
    unittest.main()
