import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import json
import tempfile
import unittest
import threading
import time
from unittest.mock import patch
from PySide6.QtCore import Qt,QTimer,QEventLoop
from PySide6.QtGui import QColor,QImage,QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QMessageBox,QDockWidget,QListView,QScrollArea,QLineEdit,QSpinBox
from tclevel.project import Project
from tclevel.codec import CircuitData,encode_circuit,decode_circuit
from tclevel.ui.workbench import MainWindow,ProjectWizard


class NativeProjectUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);source=self.root/'source'
        for identifier in ['main','a']:
            folder=source/identifier;folder.mkdir(parents=True)
            (folder/'meta.txt').write_text(f'kind = misc\nsize = 64\ntitle = "{identifier}"\n',encoding='utf-8')
            (folder/'circuit.data').write_bytes(encode_circuit(CircuitData()))
            (folder/'test.si').write_text('// script\n',encoding='utf-8')
        self.project=Project.create(source,self.root/'project')
        self.window=MainWindow(settings_path=self.root/'session.json');self.window.load_project(self.project)
    def tearDown(self):self.window.discard_on_close=True;self.window.close();self.tmp.cleanup()
    def test_restore_session_restores_inactive_tabs_without_loading_them(self):
        self.window.settings.save(self.project.manifest,active_level='main',tab=0,open_levels=['main','a'])
        restored=MainWindow(settings_path=self.root/'session.json')
        try:
            self.assertTrue(restored.restore_session())
            tabs={restored.document_tabs.tabData(index) for index in range(restored.document_tabs.count())}
            self.assertEqual(tabs,{'main','a'})
            self.assertEqual(set(restored.open_documents),{'main'})
            self.assertEqual(restored.current_document.id,'main')
        finally:
            restored.discard_on_close=True;restored.close()
    def test_close_restored_inactive_tab_removes_its_placeholder(self):
        self.window.settings.save(self.project.manifest,active_level='main',tab=0,open_levels=['main','a'])
        restored=MainWindow(settings_path=self.root/'session.json')
        try:
            self.assertTrue(restored.restore_session())
            self.assertTrue(restored.close_document('a'))
            tabs={restored.document_tabs.tabData(index) for index in range(restored.document_tabs.count())}
            self.assertEqual(tabs,{'main'})
        finally:
            restored.discard_on_close=True;restored.close()
    def test_save_session_preserves_restored_unloaded_tabs(self):
        self.window.settings.save(self.project.manifest,active_level='main',tab=0,open_levels=['main','a'])
        restored=MainWindow(settings_path=self.root/'session.json')
        try:
            self.assertTrue(restored.restore_session())
            restored.save_session()
            state=json.loads((self.root/'session.json').read_text(encoding='utf-8'))
            self.assertEqual(state['open_levels'],['main','a'])
        finally:
            restored.discard_on_close=True;restored.close()
    def test_closing_a_tab_immediately_persists_the_session(self):
        self.window.open_level('a')
        self.assertTrue(self.window.close_document('a'))
        state=json.loads((self.root/'session.json').read_text(encoding='utf-8'))
        self.assertEqual(state['open_levels'],['main'])
    def test_close_persists_session_when_project_views_cannot_be_written(self):
        self.window.open_level('a');self.window.close_document('a')
        self.window.show();self.app.processEvents()
        denied=PermissionError(13,'Access denied',str(self.project.root/'.editor'/'views.json'))
        with patch.object(self.window.model,'save_views',side_effect=denied):
            self.assertTrue(self.window.close())
        state=json.loads((self.root/'session.json').read_text(encoding='utf-8'))
        self.assertEqual(state['open_levels'],['main'])
    def test_legacy_session_discards_untrusted_inactive_tabs(self):
        legacy={'manifest':str(self.project.manifest),'active_level':'a','tab':0,'open_levels':['main','a']}
        (self.root/'session.json').write_text(json.dumps(legacy),encoding='utf-8')
        restored=MainWindow(settings_path=self.root/'session.json')
        try:
            self.assertTrue(restored.restore_session())
            tabs={restored.document_tabs.tabData(index) for index in range(restored.document_tabs.count())}
            self.assertEqual(tabs,{'a'})
            self.assertEqual(set(restored.open_documents),{'a'})
        finally:
            restored.discard_on_close=True;restored.close()
    def test_real_project_opens_native_circuit_and_saves_changes(self):
        self.window.open_level('a');doc=self.window.current_document
        self.assertEqual(len(doc.circuit.data.components),0)
        component=doc.circuit.add(4,3,4);self.window.circuit_view.rebuild()
        self.assertTrue(doc.dirty)
        self.window.save_all()
        saved=decode_circuit(self.project.read_file('a','circuit.data'))
        self.assertEqual(saved.components[0].permanent_id,component.permanent_id)
        self.assertFalse(doc.dirty)
    def test_switch_levels_keeps_independent_unsaved_buffers(self):
        self.window.open_level('a');a=self.window.current_document
        a.circuit.add(2,1,2)
        self.window.open_level('main');self.assertFalse(self.window.current_document.dirty)
        self.window.open_level('a');self.assertIs(self.window.current_document,a)
        self.assertTrue(a.dirty)
        self.assertEqual(len(a.circuit.data.components),1)
    def test_cancel_close_keeps_unsaved_document(self):
        from unittest.mock import patch
        self.window.open_level('a');self.window.current_document.circuit.add(2,1,2)
        with patch('tclevel.ui.workbench.QMessageBox.question',return_value=QMessageBox.Cancel):
            self.assertFalse(self.window.close_document('a'))
        self.assertIn('a',self.window.open_documents)

    def test_close_readonly_view_directory_does_not_retry_temp_files(self):
        real_open=os.open;attempts=[]
        def denied(path,*args,**kwargs):
            if Path(path).parent==self.project.root/'.editor':
                attempts.append(path);raise PermissionError(13,'Access denied',str(path))
            return real_open(path,*args,**kwargs)
        self.window.show();self.app.processEvents()
        with patch('tempfile.TMP_MAX',3),patch('tclevel.project.os.open',side_effect=denied):
            self.assertTrue(self.window.close())
        self.assertEqual(len(attempts),1)

    def test_close_save_failure_keeps_unsaved_circuit_open(self):
        self.window.open_level('a');self.window.current_document.circuit.add(2,1,2);self.window.show();self.app.processEvents()
        real_open=os.open
        def denied(path,*args,**kwargs):
            if Path(path).name.startswith('.tc-write-'):raise PermissionError(13,'Access denied',str(path))
            return real_open(path,*args,**kwargs)
        with patch('tclevel.ui.workbench.QMessageBox.question',return_value=QMessageBox.Save),patch('tclevel.project.os.open',side_effect=denied):
            self.assertFalse(self.window.close())
        self.assertTrue(self.window.current_document.dirty);self.assertTrue(self.window.isVisible())

    def test_blank_project_button_does_not_require_game_source(self):
        wizard=ProjectWizard();wizard.destination_path.setText(str(self.root/'blank-project'))
        wizard.blank_button.click();self.wait_for_import(wizard)
        self.assertIsNotNone(wizard.project);self.assertEqual({level.id for level in wizard.project.levels()},{'main','introduction','nand_gate','not_gate','foundry','sandbox'});self.assertFalse(wizard.project.source)
        self.window.load_project(wizard.project);self.assertEqual(self.window.current_document.id,'main');self.assertEqual(len(self.window.current_document.circuit.data.components),4)
    def test_builtin_project_does_not_require_game_source(self):
        wizard=ProjectWizard()
        wizard.creation_mode.setCurrentIndex(wizard.creation_mode.findData('builtin'))
        wizard.destination_path.setText(str(self.root/'original-project'))
        self.assertTrue(wizard.source_section.isHidden())
        self.assertTrue(wizard.create_button.isEnabled())
        wizard.create_button.click();self.wait_for_import(wizard)
        self.assertIsNotNone(wizard.project)
        self.assertIn('byte_adder',{level.id for level in wizard.project.levels()})
        self.assertFalse(wizard.project.source)

    def test_developer_palette_includes_real_level_and_io_types(self):
        kinds=[self.window.palette.item(i).data(256) for i in range(self.window.palette.count())]
        self.assertIn(59,kinds);self.assertIn(60,kinds)

    def test_wiring_exit_syncs_toolbar_and_removes_mode_notice(self):
        self.window.show();self.app.processEvents()
        for key in (Qt.Key_Escape,None):
            self.window.link_button.click();self.app.processEvents()
            self.assertTrue(self.window.circuit_view.hasFocus())
            if key:QTest.keyClick(self.window.circuit_view,key)
            else:QTest.mouseClick(self.window.circuit_view.viewport(),Qt.RightButton)
            self.app.processEvents()
            self.assertFalse(self.window.circuit_view.link_mode)
            self.assertFalse(self.window.link_button.isChecked())
            self.assertTrue(self.window.wire_mode_notice.isHidden())

    def test_ui_placement_escape_takes_priority_over_hidden_wiring_shortcut(self):
        self.window.show();self.app.processEvents();self.window.link_button.click();self.window.pages.setCurrentIndex(2)
        self.window.designer.begin_placement('text');self.assertIsNotNone(self.window.designer.placement_ghost)
        QTest.keyClick(self.window.designer.view,Qt.Key_Escape)
        self.assertIsNone(self.window.designer.placement_ghost)

    def test_component_numeric_properties_use_direct_input_boxes(self):
        self.window.open_level('a');circuit=self.window.current_document.circuit;component=circuit.add(4,3,4)
        self.window.circuit_view.rebuild();self.window.circuit_view.select_ids([component.permanent_id]);self.window.inspect_component([component.permanent_id])
        for key in ('x','y','word_size'):
            self.assertIsInstance(self.window.component_fields[key],QLineEdit)
            self.assertNotIsInstance(self.window.component_fields[key],QSpinBox)
        self.window.component_fields['x'].setText('7');self.window.component_fields['y'].setText('-4');self.window.component_fields['word_size'].setText('8')
        self.window.apply_component_properties()
        self.assertEqual((component.x,component.y,component.word_size),(7,-4,8))

    def test_palette_click_starts_ghost_placement_without_adding_component(self):
        self.window.open_level('a');document=self.window.current_document
        item=next(self.window.palette.item(i) for i in range(self.window.palette.count()) if self.window.palette.item(i).data(256)==4)
        count=len(document.circuit.data.components)
        self.window.palette.itemClicked.emit(item)
        self.assertEqual(self.window.circuit_view.placement_kind,4)
        self.assertIsNotNone(self.window.circuit_view.placement_ghost)
        self.assertEqual(len(document.circuit.data.components),count)

    def test_palette_entries_show_current_blue_component_thumbnails(self):
        sprites=self.root/'asset/component_sprites';sprites.mkdir(parents=True)
        image=QImage(140,100,QImage.Format_ARGB32);image.fill(Qt.transparent)
        painter=QPainter(image);painter.fillRect(20,20,100,60,QColor(255,0,0));painter.end()
        image.save(str(sprites/'com_and_bit.png'))
        self.window.load_project(self.project);self.window.open_level('a')
        item=next(self.window.palette.item(i) for i in range(self.window.palette.count()) if self.window.palette.item(i).data(256)==4)
        self.assertEqual(item.text(),'AND')
        self.assertEqual(self.window.palette.viewMode(),QListView.IconMode)
        self.assertTrue(self.window.palette.isWrapping())
        self.assertGreaterEqual(self.window.palette.minimumHeight(),220)
        self.assertEqual((self.window.palette.iconSize().width(),self.window.palette.iconSize().height()),(78,52))
        pixmap=item.icon().pixmap(78,52);self.assertFalse(pixmap.isNull())
        colors=[pixmap.toImage().pixelColor(x,y) for y in range(pixmap.height()) for x in range(pixmap.width())]
        self.assertTrue(any(color.alpha()>100 and abs(color.red()-38)<8 and abs(color.green()-53)<8 and abs(color.blue()-72)<8 for color in colors))

    def test_right_sidebar_scrolls_instead_of_overlapping_at_minimum_window_size(self):
        self.window.resize(860,560);self.window.show();self.app.processEvents()
        self.assertIsInstance(self.window.side_scroll,QScrollArea)
        self.assertTrue(self.window.circuit_sidebar.isHidden())
        self.window.adaptive_panels_action.trigger();self.app.processEvents()
        self.assertTrue(self.window.circuit_sidebar.isVisible())
        self.assertTrue(self.window.palette.isVisibleTo(self.window.circuit_sidebar))
        self.assertFalse(self.window.component_properties.isVisibleTo(self.window.circuit_sidebar))
        self.window.circuit_sidebar.setCurrentIndex(1);self.app.processEvents()
        self.assertTrue(self.window.component_properties.isVisibleTo(self.window.circuit_sidebar))
        self.window.component_info.setText('较长的元件信息\n'*20);self.app.processEvents();self.app.processEvents()
        self.assertGreater(self.window.side_scroll.verticalScrollBar().maximum(),0)

    def test_project_load_connects_local_game_component_sprites_to_canvas(self):
        sprites=self.root/'asset/component_sprites';sprites.mkdir(parents=True)
        (sprites/'com_and_bit.png').write_bytes(b'png')
        self.window.load_project(self.project)
        self.assertEqual(self.window.circuit_view.sprite_directory,sprites.resolve())

    def test_wire_button_enters_wire_mode_and_shows_canvas_instruction(self):
        self.window.open_level('a');self.window.link_button.click()
        self.assertTrue(self.window.circuit_view.link_mode)
        self.assertFalse(self.window.wire_mode_notice.isHidden())
        self.assertIsNot(self.window.wire_mode_notice.parentWidget(),self.window.circuit_view.viewport())
        self.window.link_button.click()
        self.assertFalse(self.window.circuit_view.link_mode)
        self.assertTrue(self.window.wire_mode_notice.isHidden())

    def test_problem_dock_is_bottom_closable_and_reopens_from_view_action(self):
        self.window.show();self.app.processEvents();dock=self.window.problem_dock
        self.assertEqual(self.window.dockWidgetArea(dock),Qt.BottomDockWidgetArea)
        self.assertTrue(dock.features()&QDockWidget.DockWidgetClosable)
        self.assertFalse(dock.features()&QDockWidget.DockWidgetMovable)
        self.assertTrue(dock.isHidden());self.assertIn('布线',self.window.problem_hint.text())
        self.window.problem_action.trigger();self.app.processEvents();self.assertFalse(dock.isHidden())
        dock.close();self.app.processEvents();self.assertTrue(dock.isHidden());self.assertFalse(self.window.problem_action.isChecked())
        self.window.problem_action.trigger();self.app.processEvents();self.assertFalse(dock.isHidden())

    def test_new_problem_reopens_a_closed_problem_dock(self):
        self.window.show();self.window.problem_dock.close();self.app.processEvents()
        self.window.show_error('测试错误','ui.txt:3')
        self.assertFalse(self.window.problem_dock.isHidden())
        self.assertEqual(self.window.problems.topLevelItem(0).text(1),'测试错误')

    def test_wizard_creates_independent_project_from_selected_paths(self):
        wizard=ProjectWizard();wizard.source_path.setText(str(self.root/'source'));wizard.destination_path.setText(str(self.root/'wizard-project'))
        wizard.scan();self.assertIn('2',wizard.scan_label.text())
        wizard.create_project()
        self.wait_for_import(wizard)
        self.assertIsNotNone(wizard.project)
        self.assertEqual(wizard.project.campaign,self.root/'wizard-project/campaign')

    def wait_for_import(self,wizard):
        deadline=time.monotonic()+4
        loop=QEventLoop();poll=QTimer()
        def finish():
            if getattr(wizard,'import_job',None) is None or time.monotonic()>=deadline:loop.quit()
        poll.timeout.connect(finish);poll.start(10);loop.exec();poll.stop()
        self.assertIsNone(getattr(wizard,'import_job',None),'import worker did not finish')

    def test_wizard_import_keeps_ui_responsive_and_runs_off_main_thread(self):
        wizard=ProjectWizard();wizard.source_path.setText(str(self.root/'source'));wizard.destination_path.setText(str(self.root/'async-project'))
        main_thread=threading.get_ident();threads=[];beats=[]
        timer=QTimer();timer.timeout.connect(lambda:beats.append(1));timer.start(10)
        def slow_import(*args,**kwargs):
            threads.append(threading.get_ident());time.sleep(.35);return self.project
        with patch('tclevel.ui.workbench.Project.create',side_effect=slow_import):
            started=time.monotonic();wizard.create_project();elapsed=time.monotonic()-started
            self.wait_for_import(wizard)
        timer.stop();wizard.close()
        self.assertLess(elapsed,.2);self.assertNotEqual(threads,[main_thread]);self.assertGreater(len(beats),5)

    def test_wizard_cancel_stops_import_without_accepting_partial_project(self):
        wizard=ProjectWizard();wizard.source_path.setText(str(self.root/'source'));wizard.destination_path.setText(str(self.root/'cancel-project'))
        def cancellable(*args,progress=None,**kwargs):
            for index in range(100):time.sleep(.01);progress(index,100,'test.si')
            return self.project
        with patch('tclevel.ui.workbench.Project.create',side_effect=cancellable):
            wizard.create_project()
            self.assertIsNotNone(wizard.import_job)
            wizard.cancel_import();self.wait_for_import(wizard)
        self.assertIsNone(wizard.project);self.assertIn('取消',wizard.error_label.text());wizard.close()


if __name__=='__main__':unittest.main()
