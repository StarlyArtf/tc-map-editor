import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QLineEdit,QSpinBox,QColorDialog
from PySide6.QtCore import QPoint,QPointF,Qt,QTimer
from PySide6.QtGui import QImage,QColor,QTextCursor
from PySide6.QtTest import QTest
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.native_designer import NativeUIDesigner


class NativeDesignerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);source=self.root/'source';(source/'main').mkdir(parents=True)
        (source/'main/meta.txt').write_text('kind = misc\nsize = 64\n',encoding='utf-8')
        (source/'main/ui.txt').write_text('[text id="text" text="Hello" size=33 x=-100]\n[image id="pic" file="sample.png" hidden=true]\n[table id="table" size=27]\n"a", "b"\n[/table]\n',encoding='utf-8')
        image=QImage(120,60,QImage.Format_ARGB32);image.fill(QColor('#237890'));image.save(str(source/'main/sample.png'))
        self.project=Project.create(source,self.root/'project');self.workspace=Workspace(self.project);self.level=self.workspace.document('main')
        self.designer=NativeUIDesigner();self.designer.resize(1100,750);self.designer.load_document(self.level,self.workspace);self.designer.show();self.app.processEvents();self.designer.fit();self.app.processEvents()
    def tearDown(self):self.designer.close();self.tmp.cleanup()
    def widget(self,identifier):return next(w for w in self.designer.layout_document.widgets if w.export_id==identifier)
    def test_natural_image_geometry_and_hidden_selection(self):
        widget=self.widget('pic');item=self.designer.items[widget.uid]
        self.assertEqual((item.content_rect.width(),item.content_rect.height()),(120,60))
        self.assertEqual((item.content_rect.left(),item.content_rect.top()),(-60,-30))
        self.assertTrue(item.isVisible());self.designer.select_widget(widget.uid)
        self.assertEqual(self.designer.selected_widget().export_id,'pic')
    def test_selected_text_and_table_cell_show_localization_ids(self):
        source='[text id="text" text=(31337_111, `Hello`) size=33 x=-100]\n[table id="table" size=27]\n(31337_222, `a`), "b"\n[/table]\n'
        self.level.text_document('ui.txt').set_text(source);self.designer.reload_source()
        self.designer.select_widget(self.widget('text').uid)
        self.assertTrue(self.designer.localization_id.isReadOnly())
        self.assertEqual(self.designer.localization_id.text(),'31337_111')
        table=self.widget('table');self.designer.select_widget(table.uid)
        self.designer.cells.setCurrentCell(0,1);self.designer.refresh_cell_localization_id()
        self.assertEqual(self.designer.localization_id.text(),'无本地化 ID')
        self.designer.cells.setCurrentCell(0,0);self.designer.refresh_cell_localization_id()
        self.assertEqual(self.designer.localization_id.text(),'31337_222')
    def test_editing_plain_ui_text_assigns_a_reserved_localization_id(self):
        from tclevel.metadata import Localized
        self.designer.select_widget(self.widget('text').uid)
        self.designer.text.setPlainText('Translated UI text')
        value=self.widget('text').attrs['text']
        self.assertIsInstance(value,Localized)
        self.assertEqual(value.text,'Translated UI text')
        self.assertEqual(self.designer.localization_id.text(),value.key)
        self.assertTrue(self.level.project.localization.is_reserved(value.key))
    def test_editing_plain_table_cell_assigns_a_reserved_localization_id(self):
        from tclevel.metadata import Localized
        table=self.widget('table');self.designer.select_widget(table.uid)
        self.designer.cells.setCurrentCell(0,1)
        self.designer.update_cell(0,1,'Translated cell')
        value=self.widget('table').rows[0][1]
        self.assertIsInstance(value,Localized)
        self.assertEqual(value.text,'Translated cell')
        self.assertEqual(self.designer.localization_id.text(),value.key)
    def test_editing_a_missing_table_cell_assigns_a_localization_id(self):
        from tclevel.metadata import Localized
        source='[table id="table" size=27]\n"a"\n"b", "c"\n[/table]\n'
        self.level.text_document('ui.txt').set_text(source);self.designer.reload_source()
        table=self.widget('table');self.designer.select_widget(table.uid)
        self.designer.update_cell(0,1,'Added cell')
        value=self.widget('table').rows[0][1]
        self.assertIsInstance(value,Localized)
        self.assertEqual(value.text,'Added cell')
    def test_new_text_bearing_widgets_auto_assign_reserved_ids(self):
        from tclevel.metadata import Localized
        self.designer.add_widget('text')
        text=self.designer.selected_widget().attrs['text']
        self.assertIsInstance(text,Localized)
        self.assertTrue(self.level.project.localization.is_reserved(text.key))
        self.designer.add_widget('disassembly_text_description')
        assembly=self.designer.selected_widget().attrs['default_text']
        self.assertIsInstance(assembly,Localized)
        self.assertNotEqual(assembly.key,text.key)
    def test_new_table_cells_auto_assign_distinct_reserved_ids(self):
        from tclevel.metadata import Localized
        self.designer.add_widget('table')
        row=self.designer.selected_widget().rows[0]
        self.assertTrue(all(isinstance(value,Localized) for value in row))
        self.assertEqual(len({value.key for value in row}),len(row))
        self.assertTrue(all(self.level.project.localization.is_reserved(value.key) for value in row))
    def test_copying_localized_widget_remaps_its_id(self):
        from tclevel.metadata import Localized
        self.designer.select_widget(self.widget('text').uid)
        self.designer.text.setPlainText('Localized text')
        original=self.widget('text').attrs['text']
        self.designer.copy_widget()
        copied=self.designer.selected_widget().attrs['text']
        self.assertIsInstance(copied,Localized)
        self.assertNotEqual(copied.key,original.key)
        self.assertTrue(self.level.project.localization.is_reserved(copied.key))
    def test_actual_drag_updates_source_coordinates_without_view_scale_leak(self):
        widget=self.widget('text');item=self.designer.items[widget.uid];self.designer.view.scale(1.5,1.5)
        start=self.designer.view.mapFromScene(item.scenePos());end=start+QPoint(55,20)
        QTest.mousePress(self.designer.view.viewport(),Qt.LeftButton,Qt.NoModifier,start)
        QTest.mouseMove(self.designer.view.viewport(),end,20);QTest.mouseRelease(self.designer.view.viewport(),Qt.LeftButton,Qt.NoModifier,end)
        changed=self.widget('text');item=self.designer.items[changed.uid]
        self.assertNotEqual(changed.get('x'),-100)
        self.assertEqual(item.pos().x(),changed.get('x'))
        self.designer.undo();self.assertEqual(self.widget('text').get('x'),-100)
    def test_invalid_source_preserved_and_visual_write_disabled(self):
        invalid='[table id="broken"]\n"x"'
        self.designer.source_editor.setPlainText(invalid)
        self.assertIsNotNone(self.designer.source_error)
        self.assertFalse(self.designer.update_property('x',123))
        self.assertEqual(self.level.text_document('ui.txt').text.replace('\r\n','\n'),invalid)
    def test_external_image_import_stays_in_project_and_does_not_change_source_image(self):
        file=self.root/'external.png';image=QImage(16,16,QImage.Format_ARGB32);image.fill(QColor('#ff1234'));image.save(str(file));before=file.read_bytes()
        self.designer.select_widget(self.widget('pic').uid);relative=self.designer.import_image(file)
        self.assertEqual(file.read_bytes(),before);self.assertTrue(self.project.file_path('main',relative).is_file())
        self.assertEqual(self.widget('pic').get('file'),relative)

    def test_color_palette_keeps_rgba_channels_and_supports_undo(self):
        self.designer.select_widget(self.widget('text').uid);self.designer.update_property('color',0x45ff457f)
        with patch('tclevel.ui.native_designer.QColorDialog.getColor',return_value=QColor(0x12,0x34,0x56,0x78)) as dialog:
            self.designer.pick_color.click()
        initial=dialog.call_args.args[0]
        self.assertEqual(initial.getRgb(),(0x45,0xff,0x45,0x7f))
        self.assertTrue(dialog.call_args.args[3]&QColorDialog.ShowAlphaChannel)
        self.assertEqual(self.widget('text').get('color'),0x12345678)
        self.assertEqual(self.designer.fields['color'].text(),'0x12345678')
        self.assertFalse(self.designer.pick_color.icon().isNull())
        self.designer.undo();self.assertEqual(self.widget('text').get('color'),0x45ff457f)
        self.designer.redo();self.assertEqual(self.widget('text').get('color'),0x12345678)

    def test_cancel_color_palette_leaves_ui_source_unchanged(self):
        self.designer.select_widget(self.widget('text').uid);before=self.level.text_document('ui.txt').text
        with patch('tclevel.ui.native_designer.QColorDialog.getColor',return_value=QColor()):self.designer.pick_color.click()
        self.assertEqual(self.level.text_document('ui.txt').text,before)

    def test_real_color_dialog_applies_rgba_with_alpha(self):
        self.designer.select_widget(self.widget('text').uid);seen=[]
        def accept_color():
            dialog=QApplication.activeModalWidget()
            if isinstance(dialog,QColorDialog):
                seen.append(dialog.testOption(QColorDialog.ShowAlphaChannel))
                dialog.setCurrentColor(QColor(0x22,0x44,0x66,0x88));dialog.accept()
        guard=QTimer(self.designer);guard.setSingleShot(True)
        guard.timeout.connect(lambda:QApplication.activeModalWidget().reject() if QApplication.activeModalWidget() else None)
        guard.start(3000);QTimer.singleShot(0,accept_color)
        try:self.designer.pick_color.click()
        finally:guard.stop()
        self.assertEqual(seen,[True]);self.assertEqual(self.widget('text').get('color'),0x22446688)

    def test_color_palette_disables_for_images_and_invalid_source(self):
        self.designer.select_widget(self.widget('pic').uid);self.assertFalse(self.designer.pick_color.isEnabled())
        self.designer.select_widget(self.widget('text').uid);self.assertTrue(self.designer.pick_color.isEnabled())
        self.designer.source_editor.setPlainText('[table id="broken"]\n"x"')
        self.assertFalse(self.designer.pick_color.isEnabled())

    def test_image_import_button_is_beside_path_and_updates_preview_and_source(self):
        self.designer.select_widget(self.widget('pic').uid)
        field=self.designer.fields['file'];button=self.designer.pick_image
        self.assertIs(field.parentWidget(),button.parentWidget())
        self.assertLessEqual(abs(field.geometry().center().y()-button.geometry().center().y()),3)
        self.assertGreaterEqual(button.x(),field.x()+field.width())
        path=self.root/'chosen.png';image=QImage(18,12,QImage.Format_ARGB32);image.fill(QColor('#4599cc'));image.save(str(path));before=path.read_bytes()
        with patch('tclevel.ui.native_designer.QFileDialog.getOpenFileName',return_value=(str(path),'Images')):button.click()
        relative=self.widget('pic').get('file')
        self.assertEqual(relative,'images/chosen.png');self.assertEqual(field.text(),relative)
        self.assertEqual(path.read_bytes(),before)
        item=self.designer.items[self.widget('pic').uid];self.assertEqual(item.content_rect.size().width(),18)
        self.level.save();self.assertIn(relative,self.project.read_file('main','ui.txt').decode('utf-8'))

    def test_cancel_image_dialog_leaves_path_and_resources_unchanged(self):
        self.designer.select_widget(self.widget('pic').uid)
        before=self.level.text_document('ui.txt').text;files=self.level.files()
        with patch('tclevel.ui.native_designer.QFileDialog.getOpenFileName',return_value=('','')):self.designer.pick_image.click()
        self.assertEqual(self.level.text_document('ui.txt').text,before);self.assertEqual(self.level.files(),files)
    def test_table_changes_and_id_rename_list_script_impacts(self):
        self.level.text_document('test.si').set_text('ui_set_text("table[0][1]", "new")\n')
        widget=self.widget('table');self.designer.select_widget(widget.uid);self.designer.update_cell(0,1,'Changed')
        self.assertEqual(self.widget('table').rows[0][1].text,'Changed')
        self.assertFalse(self.designer.update_property('id','renamed'))
        self.assertTrue(self.designer.pending_change)
        self.assertEqual(self.widget('table').export_id,'table')
        self.designer.apply_pending_change();self.assertTrue(any(w.export_id=='renamed' for w in self.designer.layout_document.widgets))
        self.assertIn('table[0][1]',self.level.text_document('test.si').text)

    def test_text_property_keeps_cursor_position_while_typing(self):
        self.designer.select_widget(self.widget('text').uid)
        self.designer.text.setFocus();cursor=self.designer.text.textCursor();cursor.movePosition(QTextCursor.End);self.designer.text.setTextCursor(cursor)
        QTest.keyClicks(self.designer.text,'abc')
        self.assertEqual(self.widget('text').get('text'),'Helloabc')

    def test_numeric_ui_properties_use_direct_input_boxes(self):
        self.designer.select_widget(self.widget('text').uid)
        for key in ('x','y','size','spacing_x','spacing_y','width'):
            self.assertIsInstance(self.designer.fields[key],QLineEdit)
            self.assertNotIsInstance(self.designer.fields[key],QSpinBox)
        self.designer.fields['x'].setText('25');self.designer.fields['x'].editingFinished.emit()
        self.assertEqual(self.widget('text').get('x'),25)

    def test_pending_id_change_keeps_its_original_target_when_selection_changes(self):
        self.level.text_document('test.si').set_text('ui_set_text("table[0][1]", "new")\n')
        self.designer.select_widget(self.widget('table').uid);self.designer.update_property('id','renamed')
        self.designer.select_widget(self.widget('text').uid);self.designer.apply_pending_change()
        self.assertEqual(self.widget('text').export_id,'text')
        self.assertTrue(any(w.kind=='table' and w.export_id=='renamed' for w in self.designer.layout_document.widgets))

    def test_static_table_cells_do_not_wrap_bit_icons_or_spaces(self):
        from tclevel.ui_layout import UILayoutDocument
        from tclevel.ui.layout_render import WidgetRendering
        layout=UILayoutDocument.parse('[table size=27]\n"Desired output", "a + b + c", "[right]    [Z]    [Z][Z][Z][Z][Z][Z][Z][Z][/right]"\n[/table]')
        rendering=WidgetRendering(layout.widgets[0],self.designer.resources)
        for document,rect in rendering.documents:
            self.assertEqual(document.begin().layout().lineCount(),1)
        self.assertEqual(rendering.documents[0][0].begin().blockFormat().alignment(),Qt.AlignRight)

    def test_source_id_change_reports_existing_script_references(self):
        self.level.text_document('test.si').set_text('ui_set_text("table[0][1]", "new")\n')
        self.designer.source_editor.setPlainText(self.designer.source_editor.toPlainText().replace('id="table"','id="other"'))
        self.assertIn('test.si',self.designer.impact_label.text())

    def test_library_has_four_tiles_and_click_places_at_ghost_position(self):
        self.assertEqual(set(self.designer.library_buttons),{'text','image','table','disassembly_text_description'})
        before=len(self.designer.layout_document.widgets);history=len(self.level.text_document('ui.txt').history)
        QTest.mouseClick(self.designer.library_buttons['text'],Qt.LeftButton)
        self.assertEqual(len(self.designer.layout_document.widgets),before)
        self.assertIsNotNone(self.designer.placement_ghost);self.assertLess(self.designer.placement_ghost.opacity(),1)
        point=QPoint(410,160);QTest.mouseMove(self.designer.view.viewport(),point,20)
        scene=self.designer.view.mapToScene(point);expected=(round(scene.x()),round(scene.y()))
        QTest.mouseClick(self.designer.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        widget=self.designer.selected_widget()
        self.assertEqual((widget.get('x'),widget.get('y')),expected)
        self.assertEqual(len(self.designer.layout_document.widgets),before+1)
        self.assertIsNone(self.designer.placement_ghost)
        self.assertEqual(len(self.level.text_document('ui.txt').history),history+1)
        self.designer.undo();self.assertEqual(len(self.designer.layout_document.widgets),before)

    def test_placement_can_be_cancelled_and_disassembly_stays_horizontally_centered(self):
        before=self.level.text_document('ui.txt').text
        self.designer.begin_placement('image');QTest.keyClick(self.designer.view,Qt.Key_Escape)
        self.assertIsNone(self.designer.placement_ghost);self.assertEqual(self.level.text_document('ui.txt').text,before)
        self.designer.begin_placement('table');QTest.mouseClick(self.designer.view.viewport(),Qt.RightButton)
        self.assertIsNone(self.designer.placement_ghost);self.assertEqual(self.level.text_document('ui.txt').text,before)
        self.designer.begin_placement('disassembly_text_description');point=QPoint(410,180)
        QTest.mouseMove(self.designer.view.viewport(),point,20)
        self.assertEqual(self.designer.placement_ghost.x(),0)
        QTest.mouseClick(self.designer.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        self.assertNotIn('x',self.designer.selected_widget().attrs)

    def test_delete_key_removes_canvas_selection_but_does_not_steal_text_editing(self):
        self.designer.select_widget(self.widget('text').uid);self.designer.view.setFocus()
        QTest.keyClick(self.designer.view,Qt.Key_Delete)
        self.assertFalse(any(w.export_id=='text' for w in self.designer.layout_document.widgets))
        self.designer.undo();self.designer.select_widget(self.widget('text').uid)
        self.designer.text.setFocus();cursor=self.designer.text.textCursor();cursor.setPosition(0);self.designer.text.setTextCursor(cursor)
        QTest.keyClick(self.designer.text,Qt.Key_Delete)
        self.assertEqual(self.widget('text').get('text'),'ello')

    def test_selection_shows_four_handles_and_drag_resizes_once_at_any_zoom(self):
        self.designer.select_widget(self.widget('text').uid);item=self.designer.items[self.widget('text').uid]
        self.assertEqual(set(item.handles),{'tl','tr','bl','br'});self.assertTrue(all(h.isVisible() for h in item.handles.values()))
        self.designer.view.scale(1.4,1.4);anchor=item.mapToScene(item.content_rect.topLeft());corner=item.mapToScene(item.content_rect.bottomRight())
        start=self.designer.view.mapFromScene(corner);end=self.designer.view.mapFromScene(anchor+(corner-anchor)*1.5)
        before=len(self.level.text_document('ui.txt').history)
        QTest.mousePress(self.designer.view.viewport(),Qt.LeftButton,Qt.NoModifier,start)
        QTest.mouseMove(self.designer.view.viewport(),end,20);QTest.mouseRelease(self.designer.view.viewport(),Qt.LeftButton,Qt.NoModifier,end)
        widget=self.widget('text');self.assertAlmostEqual(widget.get('size'),50,delta=1)
        changed=self.designer.items[widget.uid].mapToScene(self.designer.items[widget.uid].content_rect.topLeft())
        self.assertLess((changed-anchor).manhattanLength(),2)
        self.assertEqual(len(self.level.text_document('ui.txt').history),before+1)
        self.designer.undo();self.assertEqual(self.widget('text').get('size'),33)

    def test_image_resize_generates_resource_without_changing_original_or_other_widget(self):
        self.designer.select_widget(self.widget('pic').uid);original=self.project.read_file('main','sample.png')
        self.designer.copy_widget();copy_id=self.designer.selected_widget().export_id
        self.designer.select_widget(self.widget('pic').uid)
        self.assertTrue(self.designer.resize_widget(self.widget('pic').uid,2))
        relative=self.widget('pic').get('file');self.assertNotEqual(relative,'sample.png')
        self.assertEqual(self.project.read_file('main','sample.png'),original)
        self.assertEqual(self.widget(copy_id).get('file'),'sample.png')
        image=QImage(str(self.project.file_path('main',relative)));self.assertEqual((image.width(),image.height()),(240,120))
        self.assertTrue(self.designer.resize_widget(self.widget('pic').uid,.5))
        smaller=QImage(str(self.project.file_path('main',self.widget('pic').get('file'))))
        self.assertEqual(smaller,QImage(str(self.project.file_path('main','sample.png'))))
        self.designer.undo();self.assertEqual(self.widget('pic').get('file'),relative)
        self.designer.undo();self.assertEqual(self.widget('pic').get('file'),'sample.png')

    def test_table_and_disassembly_resize_all_native_dimensions(self):
        table=self.widget('table');self.designer.select_widget(table.uid)
        self.designer.update_property('spacing_x',20);self.designer.update_property('spacing_y',4)
        self.assertTrue(self.designer.resize_widget(self.widget('table').uid,2))
        table=self.widget('table');self.assertEqual((table.get('size'),table.get('spacing_x'),table.get('spacing_y')),(54,40,8))
        self.designer.add_widget('disassembly_text_description',QPointF(100,20));widget=self.designer.selected_widget();identity=widget.export_id
        self.assertTrue(self.designer.resize_widget(widget.uid,2));widget=self.widget(identity)
        self.assertEqual((widget.get('size'),widget.get('width')),(66,2000));self.assertNotIn('x',widget.attrs)

    def test_invalid_source_cancels_ghost_and_missing_image_cannot_be_resized(self):
        self.designer.begin_placement('text');self.designer.source_editor.setPlainText('[table id="broken"]\n"x"')
        self.assertIsNone(self.designer.placement_ghost);self.assertIsNotNone(self.designer.source_error)
        self.assertTrue(all(not button.isEnabled() for button in self.designer.library_buttons.values()))
        self.designer.undo();self.designer.select_widget(self.widget('pic').uid)
        self.designer.update_property('file','not-present.png');before=self.level.text_document('ui.txt').text
        self.assertFalse(self.designer.resize_widget(self.widget('pic').uid,2));self.assertEqual(self.level.text_document('ui.txt').text,before)

    def test_clicking_resize_handle_off_center_does_not_resize_or_add_history(self):
        self.designer.select_widget(self.widget('text').uid);item=self.designer.items[self.widget('text').uid]
        point=self.designer.view.mapFromScene(item.mapToScene(item.content_rect.bottomRight()))+QPoint(2,1)
        before=self.level.text_document('ui.txt').text;history=len(self.level.text_document('ui.txt').history)
        QTest.mouseClick(self.designer.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
        self.assertEqual(self.level.text_document('ui.txt').text,before)
        self.assertEqual(len(self.level.text_document('ui.txt').history),history)

    def test_noop_image_resize_keeps_path_history_and_resource_inventory(self):
        self.designer.select_widget(self.widget('pic').uid);before=self.level.text_document('ui.txt').text;files=self.level.files()
        self.assertTrue(self.designer.resize_widget(self.widget('pic').uid,1))
        self.assertEqual(self.level.text_document('ui.txt').text,before);self.assertEqual(self.level.files(),files)

    def test_image_handle_preview_can_be_cancelled_without_writing_resources(self):
        self.designer.select_widget(self.widget('pic').uid);item=self.designer.items[self.widget('pic').uid]
        anchor=item.mapToScene(item.content_rect.topLeft());corner=item.mapToScene(item.content_rect.bottomRight())
        start=self.designer.view.mapFromScene(corner);end=self.designer.view.mapFromScene(anchor+(corner-anchor)*2)
        before=self.level.text_document('ui.txt').text;files=self.level.files()
        QTest.mousePress(self.designer.view.viewport(),Qt.LeftButton,Qt.NoModifier,start);QTest.mouseMove(self.designer.view.viewport(),end,20)
        self.assertEqual(self.level.text_document('ui.txt').text,before);self.assertEqual(self.level.files(),files)
        QTest.keyClick(self.designer.view,Qt.Key_Escape);QTest.mouseRelease(self.designer.view.viewport(),Qt.LeftButton,Qt.NoModifier,end)
        self.assertEqual(self.level.text_document('ui.txt').text,before);self.assertEqual(self.level.files(),files)
        QTest.mousePress(self.designer.view.viewport(),Qt.LeftButton,Qt.NoModifier,start);QTest.mouseMove(self.designer.view.viewport(),end,20)
        QTest.mouseRelease(self.designer.view.viewport(),Qt.LeftButton,Qt.NoModifier,end)
        image=QImage(str(self.project.file_path('main',self.widget('pic').get('file'))))
        self.assertAlmostEqual(image.width(),240,delta=3);self.assertAlmostEqual(image.height(),120,delta=2)

    def test_delete_in_widget_list_does_not_override_source_editor_delete(self):
        self.designer.select_widget(self.widget('pic').uid);self.designer.widgets.setFocus();self.app.processEvents()
        QTest.keyClick(self.designer.widgets,Qt.Key_Delete)
        self.assertFalse(any(w.export_id=='pic' for w in self.designer.layout_document.widgets))
        self.designer.undo();self.designer.source_editor.setFocus();cursor=self.designer.source_editor.textCursor()
        cursor.setPosition(self.designer.source_editor.toPlainText().index('Hello')+2);self.designer.source_editor.setTextCursor(cursor)
        QTest.keyClick(self.designer.source_editor,Qt.Key_Delete)
        self.assertEqual(self.widget('text').get('text'),'Helo');self.assertEqual(len(self.designer.layout_document.widgets),3)

    def test_scaled_image_exports_as_vanilla_resource_without_editor_metadata(self):
        from tclevel.exporting import export_campaign
        from tclevel.ui_layout import UILayoutDocument,ATTRIBUTES
        self.level.set_metadata('no_controls',True)
        self.assertTrue(self.designer.resize_widget(self.widget('pic').uid,2));self.level.save()
        target=export_campaign(self.project,self.root/'exported');layout=UILayoutDocument.parse((target/'main/ui.txt').read_text('utf-8'))
        widget=next(w for w in layout.widgets if w.export_id=='pic')
        self.assertLessEqual(set(widget.attrs),ATTRIBUTES['image'])
        image=QImage(str(target/'main'/widget.get('file')));self.assertEqual((image.width(),image.height()),(240,120))


if __name__=='__main__':unittest.main()
