"""Creation, workspace space, and blueprint navigation/check feedback regressions."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import tempfile
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from tclevel.codec import CircuitData, encode_circuit
from tclevel.project import Project
from tclevel.simplex import CheckResult, Diagnostic
from tclevel.ui.workbench import MainWindow, ProjectWizard
from tclevel.ui.script import CodeEditor


SOURCE = '// 中文与 emoji 😀\n' + 'def example() Int {\n' + ''.join(f'    var a{i} = {i}\n' for i in range(80)) + '    return a79\n}\n'


class WorkspaceExperienceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for name in ('main', 'a'):
            folder = self.root / 'source' / name
            folder.mkdir(parents=True)
            (folder / 'meta.txt').write_text(f'kind = misc\nsize = 64\ntitle = "{name}"\n', encoding='utf-8')
            (folder / 'test.si').write_text(SOURCE, encoding='utf-8', newline='\n')
            (folder / 'helper.si').write_text('// helper\n' * 40, encoding='utf-8', newline='\n')
            (folder / 'ui.txt').write_text('[text id="label" text="Hello" size=36]\n', encoding='utf-8')
            (folder / 'circuit.data').write_bytes(encode_circuit(CircuitData()))
        self.project = Project.create(self.root / 'source', self.root / 'project')
        self.window = MainWindow(settings_path=self.root / 'session.json')
        self.window.load_project(self.project)
        self.window.resize(1200, 850)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.discard_on_close = True
        self.window.close()
        self.tmp.cleanup()

    def required(self, obj, name):
        self.assertTrue(hasattr(obj, name), f'{name} is required for this user flow')
        return getattr(obj, name)

    def finish_check(self, result):
        page = self.window.blueprint
        with patch('tclevel.ui.logic_page.QThreadPool.globalInstance'):
            page.check()
            token = next(reversed(page.jobs))
        page.check_finished(token, result)
        return token

    def test_wizard_separates_name_location_and_creation_mode(self):
        wizard = ProjectWizard()
        try:
            mode = self.required(wizard, 'creation_mode')
            name = self.required(wizard, 'project_name')
            parent = self.required(wizard, 'parent_path')
            parent.setText(str(self.root))
            name.setText('My lessons')
            self.assertEqual(Path(wizard.destination_path.text()), self.root / 'My lessons')
            mode.setCurrentIndex(mode.findData(True))
            self.assertTrue(self.required(wizard, 'source_section').isHidden())
            self.assertFalse(wizard.blank_button.isHidden())
            mode.setCurrentIndex(mode.findData(False))
            self.assertFalse(wizard.source_section.isHidden())
            self.assertFalse(wizard.create_button.isHidden())
        finally:
            wizard.reject()

    def test_wizard_reports_existing_destination_before_starting_worker(self):
        wizard = ProjectWizard()
        try:
            wizard.destination_path.setText(str(self.project.root))
            with patch('tclevel.ui.workbench.QThreadPool.globalInstance') as pool:
                wizard.create_project(blank=True)
            self.assertIsNone(wizard.import_job)
            pool.assert_not_called()
            self.assertIn('已存在', wizard.error_label.text())
        finally:
            wizard.import_job = None
            wizard.reject()

    def test_wizard_accepts_game_root_typed_manually(self):
        wizard = ProjectWizard()
        try:
            # The actual import API accepts a campaign root; the wizard also accepts its parent.
            wizard.source_path.setText(str(self.project.root))
            wizard.destination_path.setText(str(self.root / 'new-project'))
            with patch('tclevel.ui.workbench.QThreadPool.globalInstance'):
                wizard.create_project()
            self.assertEqual(wizard.import_job.source, self.project.campaign)
        finally:
            wizard.import_job = None
            if wizard.import_progress:
                wizard.import_progress.close()
            wizard.reject()

    def test_wizard_disallows_invalid_folder_name_in_generated_destination(self):
        wizard = ProjectWizard()
        try:
            self.required(wizard, 'project_name').setText('../outside')
            self.assertFalse(wizard.blank_button.isEnabled())
            self.assertIn('名称', wizard.error_label.text())
        finally:
            wizard.reject()

    def test_circuit_library_and_properties_have_independent_tabs(self):
        w = self.window
        tabs = self.required(w, 'circuit_sidebar')
        self.assertEqual([tabs.tabText(i) for i in range(tabs.count())], ['元件库', '属性'])
        self.assertEqual(tabs.currentIndex(), 0)
        component = w.current_document.circuit.add(4, 2, 2)
        w.circuit_view.rebuild()
        w.circuit_view.select_ids([component.permanent_id])
        self.assertEqual(tabs.currentIndex(), 1)
        w.component_fields['user_label'].setText('updated')
        self.assertTrue(w.save_current())
        self.assertEqual(w.current_document.circuit.component(component.permanent_id).user_label, 'updated')

    def test_circuit_palette_uses_remaining_height(self):
        self.window.resize(1200, 950)
        self.app.processEvents()
        self.assertGreater(self.window.palette.height(), 350)

    def test_empty_problem_dock_does_not_take_editing_space_but_errors_open_it(self):
        w = self.window
        self.assertTrue(w.problem_dock.isHidden())
        w.show_error('something wrong', 'meta.txt:3')
        self.assertFalse(w.problem_dock.isHidden())
        self.assertEqual(w.problems.topLevelItem(0).text(1), 'something wrong')

    def test_designer_source_is_optional_and_preview_has_priority(self):
        self.window.pages.setCurrentIndex(2)
        self.app.processEvents()
        designer = self.window.designer
        toggle = self.required(designer, 'source_toggle')
        self.assertFalse(toggle.isChecked())
        self.assertFalse(designer.source_editor.isVisibleTo(designer))
        self.assertGreater(designer.view.height(), 300)
        toggle.setChecked(True)
        self.app.processEvents()
        self.assertTrue(designer.source_editor.isVisibleTo(designer))
        splitter = self.required(designer, 'editor_splitter')
        self.assertEqual(splitter.orientation(), Qt.Vertical)
        self.assertGreater(splitter.sizes()[0], splitter.sizes()[1])

    def test_designer_source_preference_survives_level_switch(self):
        w = self.window
        w.pages.setCurrentIndex(2)
        self.required(w.designer, 'source_toggle').setChecked(True)
        w.designer.capture_view()
        w.open_level('a')
        self.assertTrue(w.designer.source_toggle.isChecked())

    def test_designer_source_toggle_is_not_clipped_in_normal_window(self):
        self.window.pages.setCurrentIndex(2)
        self.app.processEvents()
        toggle = self.window.designer.source_toggle
        self.assertEqual(toggle.visibleRegion().boundingRect().width(), toggle.width())

    def test_designer_layout_preference_does_not_overwrite_saved_level_view(self):
        w = self.window
        w.model.views.setdefault('ui_views', {})['a'] = {'scale': 0.75, 'center': [12, 34]}
        w.open_level('a')
        self.assertAlmostEqual(w.designer.view.transform().m11(), 0.75)

    def test_new_project_keeps_its_source_splitter_preference(self):
        w = self.window
        w.pages.setCurrentIndex(2)
        self.required(w.designer, 'source_toggle').setChecked(True)
        self.app.processEvents()
        w.designer.editor_splitter.setSizes([200, 200])
        other = Project.create(self.root / 'source', self.root / 'other-project')
        folder = other.root / '.editor'
        folder.mkdir(exist_ok=True)
        (folder / 'views.json').write_text(json.dumps({'ui_editor': {'source_visible': False, 'sizes': [800, 100]}}), encoding='utf-8')
        w.load_project(other)
        self.assertEqual(w.designer.source_sizes, [800, 100])
        self.assertFalse(w.designer.source_toggle.isChecked())

    def test_old_test_script_session_tab_restores_as_blueprint_script(self):
        self.window.settings.save(self.project.manifest,active_level='main',tab=3,open_levels=['main'])
        state=json.loads(self.window.settings.path.read_text(encoding='utf-8'));state['session_version']=2
        self.window.settings.path.write_text(json.dumps(state),encoding='utf-8')
        restored=MainWindow(settings_path=self.root/'session.json')
        try:
            self.assertTrue(restored.restore_session())
            self.assertEqual(restored.pages.currentIndex(),4)
            self.assertEqual(restored.pages.tabText(4),'蓝图/脚本')
        finally:
            restored.discard_on_close=True;restored.close()

    def test_graph_source_update_preserves_selection_with_unicode_before_it(self):
        page = self.window.blueprint
        self.window.pages.setCurrentIndex(4)
        cursor = page.code.document().find('a60')
        page.code.setTextCursor(cursor)
        number = next(node for node in page.logic.graph.all_nodes().values() if node.kind == 'number')
        page.logic.apply_graph_edit('change literal', lambda graph: graph.all_nodes()[number.id].fields.update(value='999'))
        page.graph_changed()
        self.assertEqual(page.code.textCursor().selectedText(), 'a60')

    def test_graph_source_update_preserves_top_visible_line(self):
        page = self.window.blueprint
        self.window.pages.setCurrentIndex(4)
        self.app.processEvents()
        page.code.verticalScrollBar().setValue(40)
        before = page.code.firstVisibleBlock().text()
        page.set_code(page.code.toPlainText().replace('= 0', '= 999'))
        self.assertEqual(page.code.firstVisibleBlock().text(), before)

    def test_crlf_source_update_preserves_selection_and_top_line(self):
        page = self.window.blueprint
        self.window.pages.setCurrentIndex(4)
        self.app.processEvents()
        page.code.setTextCursor(page.code.document().find('a60'))
        page.code.verticalScrollBar().setValue(40)
        before = page.code.firstVisibleBlock().text()
        page.set_code(page.code.toPlainText().replace('= 0', '= 999').replace('\n', '\r\n'))
        self.assertEqual(page.code.textCursor().selectedText(), 'a60')
        self.assertEqual(page.code.firstVisibleBlock().text(), before)

    def test_repetitive_source_update_keeps_the_selected_identifier(self):
        editor = CodeEditor()
        try:
            source = '// 😀\n' + ''.join(f'    var a{i} = {i}\n' for i in range(80))
            editor.setPlainText(source)
            editor.setTextCursor(editor.document().find('a60'))
            editor.replace_preserving_view(source.replace('= 0', '= 999'))
            self.assertEqual(editor.textCursor().selectedText(), 'a60')
        finally:
            editor.close()

    def test_blueprint_compile_pass_survives_page_and_level_switch(self):
        w = self.window
        w.pages.setCurrentIndex(4)
        self.finish_check(CheckResult('ok', []))
        w.pages.setCurrentIndex(0)
        w.pages.setCurrentIndex(4)
        self.assertIn('编译通过', w.blueprint.status.text())
        w.open_level('a')
        self.assertNotIn('编译通过', w.blueprint.status.text())
        w.open_level('main')
        self.assertIn('编译通过', w.blueprint.status.text())

    def test_compiler_context_change_invalidates_cached_pass(self):
        page = self.window.blueprint
        self.finish_check(CheckResult('ok', []))
        self.project.config['compiler_game'] = 'different-compiler'
        page.refresh_context()
        self.assertNotIn('编译通过', page.status.text())
        self.assertIn('未检查', page.status.text())

    def test_running_check_stays_disabled_after_page_refresh(self):
        page = self.window.blueprint
        with patch('tclevel.ui.logic_page.QThreadPool.globalInstance'):
            page.check()
            page.refresh_context()
        self.assertFalse(page.check_button.isEnabled())
        self.assertIn('检查', page.status.text())

    def test_old_project_check_does_not_apply_to_identical_new_project(self):
        page = self.window.blueprint
        with patch('tclevel.ui.logic_page.QThreadPool.globalInstance'):
            page.check()
            token = next(iter(page.jobs))
        other = Project.create(self.root / 'source', self.root / 'other-project')
        self.window.load_project(other)
        page.check_finished(token, CheckResult('ok', []))
        self.assertNotIn('编译通过', page.status.text())

    def test_diagnostics_survive_refresh_and_activate_source_line(self):
        w = self.window
        w.pages.setCurrentIndex(4)
        self.finish_check(CheckResult('compile_error', [Diagnostic('bad expression', line=30)]))
        w.blueprint.refresh_context()
        self.assertEqual(w.blueprint.diagnostics.topLevelItemCount(), 1)
        w.blueprint.source_tabs.setCurrentIndex(1)
        row = w.blueprint.diagnostics.topLevelItem(0)
        w.blueprint.diagnostics.itemActivated.emit(row, 0)
        self.assertEqual(w.blueprint.source_tabs.currentIndex(), 0)
        self.assertEqual(w.blueprint.code.textCursor().blockNumber(), 29)
        self.assertTrue(w.blueprint.code.hasFocus())

    def test_parser_error_activation_also_navigates_to_error(self):
        page = self.window.blueprint
        self.window.pages.setCurrentIndex(4)
        page.code.setPlainText('def example() Int {\n    return (1 +\n}\n')
        page.capture_view()
        self.assertGreater(page.diagnostics.topLevelItemCount(), 0)
        row = page.diagnostics.topLevelItem(0)
        page.source_tabs.setCurrentIndex(1)
        page.diagnostics.itemActivated.emit(row, 0)
        self.assertEqual(page.source_tabs.currentIndex(), 0)
        self.assertGreater(page.code.textCursor().blockNumber(), 0)

    def test_diagnostic_other_file_opens_the_named_file(self):
        self.window.pages.setCurrentIndex(4)
        self.finish_check(CheckResult('compile_error', [Diagnostic('helper error', line=20, file='helper.si')]))
        row = self.window.blueprint.diagnostics.topLevelItem(0)
        self.window.blueprint.diagnostics.itemActivated.emit(row, 0)
        self.assertEqual(self.window.pages.currentIndex(), 3)
        self.assertEqual(self.window.file_editor.current_relative, 'helper.si')
        self.assertEqual(self.window.file_editor.editor.textCursor().blockNumber(), 19)

    def test_empty_blueprint_properties_do_not_reserve_a_column(self):
        self.window.pages.setCurrentIndex(4)
        page = self.window.blueprint
        page.canvas.scene().clearSelection()
        page.show_properties([])
        self.assertTrue(page.property_scroll.isHidden())
        number = next(node for node in page.logic.graph.all_nodes().values() if node.kind == 'number')
        page.select_node(number.id)
        self.assertFalse(page.property_scroll.isHidden())

    def test_focus_mode_keeps_dynamic_source_and_property_panels_hidden(self):
        w = self.window
        w.pages.setCurrentIndex(4)
        w.focus_action.setChecked(True)
        number = next(node for node in w.blueprint.logic.graph.all_nodes().values() if node.kind == 'number')
        w.blueprint.select_node(number.id)
        self.assertTrue(w.blueprint.property_scroll.isHidden())
        w.pages.setCurrentIndex(2)
        self.required(w.designer, 'source_toggle').setChecked(True)
        self.assertFalse(w.designer.source_editor.isVisibleTo(w.designer))
        w.focus_action.setChecked(False)
        self.assertTrue(w.designer.source_editor.isVisibleTo(w.designer))
