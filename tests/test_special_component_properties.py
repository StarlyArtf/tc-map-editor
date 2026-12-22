import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tclevel.codec import decode_circuit
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow


class SpecialComponentPropertyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.root = Path(self.tmp.name)
        self.project = Project.create_blank(self.root / 'project')
        self.project.create_level('lesson', 'Lesson')
        self.window = MainWindow(settings_path=self.root / 'session.json')
        self.window.load_project(self.project, active_level='lesson')
        self.window.resize(1250, 850);self.window.show();self.app.processEvents()
        self.circuit = self.window.current_document.circuit

    def tearDown(self):
        self.window.discard_on_close = True;self.window.close();self.window.deleteLater()
        self.app.processEvents();self.tmp.cleanup()

    def select(self, component):
        self.window.circuit_view.rebuild();self.window.circuit_view.select_ids([component.permanent_id])
        self.window.inspect_component([component.permanent_id]);self.app.processEvents()

    def special(self):
        self.assertTrue(hasattr(self.window, 'special_settings'), '特殊元件应提供具名参数界面')
        return self.window.special_settings

    def test_ordinary_components_have_no_array_input_and_preserve_legacy_settings(self):
        component = self.circuit.add(4, 10, 10, settings=[9, 18446744073709551615])
        self.select(component)
        self.assertNotIn('settings', self.window.component_fields)
        self.window.component_fields['user_label'].setText('preserved')
        self.assertTrue(self.window.save_all())
        saved = decode_circuit(self.project.read_file('lesson', 'circuit.data'))
        component = next(c for c in saved.components if c.permanent_id == component.permanent_id)
        self.assertEqual(component.settings, [9, 18446744073709551615])
        self.assertEqual(component.user_label, 'preserved')

    def test_constant_value_saves_from_named_control_and_keeps_extra_parameters(self):
        component = self.circuit.add(46, 10, 10, settings=[0, 42], custom_string='old expression')
        self.select(component);field = self.special().constant_value
        field.setFocus();field.selectAll();QTest.keyClicks(field, '0x1ff')
        self.assertTrue(self.window.save_all());self.assertEqual(component.settings, [511, 42])
        self.assertEqual(component.custom_string, '511')
        self.window.undo();self.app.processEvents()
        self.assertEqual(self.circuit.component(component.permanent_id).settings, [0, 42])
        self.assertEqual(self.circuit.component(component.permanent_id).custom_string, 'old expression')
        self.window.redo();self.app.processEvents()
        self.assertEqual(self.circuit.component(component.permanent_id).settings, [511, 42])
        self.assertEqual(self.circuit.component(component.permanent_id).custom_string, '511')

    def test_static_indexer_accepts_negative_shift_and_serializes_twos_complement(self):
        component = self.circuit.add(101, 10, 10, settings=[0], custom_string='8')
        self.select(component);field = self.special().shift_amount
        field.setFocus();field.selectAll();QTest.keyClicks(field, '-4')
        self.assertTrue(self.window.save_all())
        saved = decode_circuit(self.project.read_file('lesson', 'circuit.data'))
        self.assertEqual(saved.components[0].settings, [18446744073709551612])
        self.assertEqual(saved.components[0].custom_string, '-4')

    def test_editing_only_numeric_notation_updates_native_expression_text(self):
        component = self.circuit.add(46, 10, 10, settings=[5], custom_string='8')
        self.select(component);field = self.special().constant_value
        field.setFocus();field.selectAll();QTest.keyClicks(field, '0x5')
        self.assertTrue(self.window.save_all())
        self.assertEqual(component.settings, [5]);self.assertEqual(component.custom_string, '5')

    def test_numeric_inputs_are_serialized_as_native_ascii_decimal_expressions(self):
        for kind, text, expected in ((46, '1_000', '1000'), (46, '１２', '12'), (101, '-４', '-4')):
            with self.subTest(kind=kind, text=text):
                component = self.circuit.add(kind, 10, 10, settings=[0])
                self.select(component);editor = self.special()
                field = editor.constant_value if kind == 46 else editor.shift_amount
                field.setText(text)
                self.assertTrue(self.window.save_all());self.assertEqual(component.custom_string, expected)

    def test_unknown_direction_cannot_widen_or_clip_the_properties_panel(self):
        pin = self.circuit.add(79, 10, 10, settings=[18446744073709551615])
        keyboard = self.circuit.add(93, 20, 10, settings=[0])
        pin.permanent_id = 9223372036854775807
        keyboard.permanent_id = 9223372036854775806
        for component in (pin, keyboard, pin):
            self.select(component)
            QTest.qWait(50)  # QScrollArea settles after queued child layout updates.
            viewport = self.window.side_scroll.viewport()
            self.assertLessEqual(self.window.component_properties.width(), viewport.width())

    def test_keyboard_has_a_physical_location_mode_switch(self):
        component = self.circuit.add(93, 10, 10, settings=[0, 88])
        self.select(component);control = self.special().location_mode
        QTest.mouseClick(control, Qt.LeftButton, pos=QPoint(8, control.height() // 2));self.app.processEvents()
        self.assertTrue(self.window.save_all());self.assertEqual(component.settings, [1, 88])

    def test_pin_label_direction_is_applied_to_only_the_selected_component(self):
        first = self.circuit.add(79, 10, 10, settings=[2])
        second = self.circuit.add(81, 20, 10, settings=[0])
        self.select(first);control = self.special().label_direction
        control.setCurrentIndex(control.findData(3));self.app.processEvents()
        self.select(second)
        self.assertEqual(first.settings, [3]);self.assertEqual(second.settings, [0])
        self.assertEqual(self.special().label_direction.currentData(), 0)

    def test_invalid_special_input_blocks_save_and_selection_without_losing_draft(self):
        component = self.circuit.add(46, 10, 10, settings=[5])
        other = self.circuit.add(4, 20, 10)
        self.select(component);field = self.special().constant_value
        field.setFocus();field.selectAll();QTest.keyClicks(field, 'invalid')
        self.assertFalse(self.window.save_all())
        self.window.circuit_view.select_ids([other.permanent_id]);self.app.processEvents()
        self.assertEqual(self.window.inspected_component_id, component.permanent_id)
        self.assertEqual(field.text(), 'invalid');self.assertEqual(component.settings, [5])
        field.selectAll();QTest.keyClicks(field, '7')
        self.assertTrue(self.window.save_all());self.assertEqual(component.settings, [7])

    def test_map_status_and_best_delay_are_read_only(self):
        component = self.circuit.add(41, 10, 10, allow_unknown=True, settings=[1, 203], user_label='lesson')
        self.select(component)
        self.assertNotIn('settings', self.window.component_fields)
        self.assertTrue(self.special().isHidden())
        self.assertIn('最低延迟', self.window.component_settings_info.text())
        self.assertIn('203', self.window.component_settings_info.text())
        self.window.component_fields['custom_string'].setText('unchanged cache')
        self.assertTrue(self.window.apply_component_properties())
        self.assertEqual(component.settings, [1, 203])


if __name__ == '__main__':unittest.main()
