import importlib
import importlib.util
import os
import unittest
from dataclasses import asdict

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from tclevel.codec import Component


class SpecialSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('tclevel.ui.special_settings'),
                             'Special components need a dedicated settings editor')
        module = importlib.import_module('tclevel.ui.special_settings')
        self.editor = module.SpecialSettingsEditor()
        self.editor.show()
        self.app.processEvents()

    def tearDown(self):
        if hasattr(self, 'editor'):
            self.editor.close()
            self.editor.deleteLater()
            self.app.processEvents()

    def load(self, kind, values):
        component = Component(kind=kind, settings=list(values), custom_string='legacy data',
                              user_label='Label', word_size=64, is_immutable=True)
        self.editor.load(component)
        return component

    def type_text(self, control, text):
        control.setFocus()
        control.selectAll()
        QTest.keyClicks(control, text)

    def test_load_only_exposes_the_parameter_for_the_selected_component(self):
        controls = {
            46: self.editor.constant_value,
            101: self.editor.shift_amount,
            93: self.editor.location_mode,
            79: self.editor.label_direction,
            81: self.editor.label_direction,
        }
        all_controls = set(controls.values())
        for kind, active in controls.items():
            with self.subTest(kind=kind):
                self.load(kind, [0])
                self.assertFalse(active.isHidden())
                for other in all_controls - {active}:
                    self.assertTrue(other.isHidden())
        self.load(4, [99])
        self.assertTrue(all(control.isHidden() for control in all_controls))
        self.assertEqual(self.editor.value(), [99])

    def test_load_does_not_emit_edits_or_commit_requests(self):
        edits, commits = [], []
        self.editor.edited.connect(lambda: edits.append(True))
        self.editor.commit_requested.connect(lambda: commits.append(True))
        for kind, values in ((46, [18446744073709551615]), (101, [18446744073709551615]),
                             (93, [7]), (79, [18446744073709551615]), (81, [])):
            self.load(kind, values)
        self.assertEqual(edits, [])
        self.assertEqual(commits, [])

    def test_constant_retains_full_uint64_and_additional_parameters(self):
        self.load(46, [18446744073709551615, 42])
        self.assertEqual(self.editor.constant_value.text(), '18446744073709551615')
        self.assertEqual(self.editor.value(), [18446744073709551615, 42])
        values = self.editor.value()
        values[1] = 9
        self.assertEqual(self.editor.value(), [18446744073709551615, 42])

    def test_constant_accepts_decimal_hex_and_signed_twos_complement(self):
        cases = (('0', 0), ('00012', 12), ('18446744073709551615', 18446744073709551615),
                 ('0x8000000000000000', 9223372036854775808),
                 ('0xFFFFFFFFFFFFFFFF', 18446744073709551615),
                 ('-1', 18446744073709551615), ('-9223372036854775808', 9223372036854775808))
        for text, expected in cases:
            with self.subTest(text=text):
                self.load(46, [5, 77])
                self.editor.constant_value.setText(text)
                self.assertEqual(self.editor.value(), [expected, 77])

    def test_constant_rejects_overflow_and_invalid_drafts_without_mutation(self):
        for text in ('', '-', '0x', '1.5', '18446744073709551616', '-9223372036854775809'):
            with self.subTest(text=text):
                component = self.load(46, [12, 42])
                self.editor.constant_value.setText(text)
                with self.assertRaises(ValueError):
                    self.editor.value()
                self.assertEqual(component.settings, [12, 42])
                self.assertEqual(self.editor.constant_value.text(), text)

    def test_shift_displays_native_signed_offsets(self):
        for raw, shown in ((18446744073709551615, '-1'), (18446744073709551552, '-64'),
                           (64, '64'), (9223372036854775808, '-9223372036854775808')):
            with self.subTest(raw=raw):
                self.load(101, [raw, 88])
                self.assertEqual(self.editor.shift_amount.text(), shown)
                self.assertEqual(self.editor.value(), [raw, 88])

    def test_changed_shift_enforces_range_and_encodes_signed_values(self):
        for text, expected in (('-64', 18446744073709551552), ('-1', 18446744073709551615),
                               ('0', 0), ('64', 64)):
            with self.subTest(text=text):
                self.load(101, [77, 99])
                self.editor.shift_amount.setText(text)
                self.assertEqual(self.editor.value(), [expected, 99])
        for text in ('65', '-65', '1.5', '', '0x10'):
            with self.subTest(invalid=text):
                self.load(101, [0])
                self.editor.shift_amount.setText(text)
                with self.assertRaises(ValueError):
                    self.editor.value()

    def test_legacy_out_of_range_shift_is_retained_until_edited(self):
        self.load(101, [1000, 4])
        self.assertEqual(self.editor.shift_amount.text(), '1000')
        self.assertEqual(self.editor.value(), [1000, 4])
        self.editor.shift_amount.setText('001000')
        with self.assertRaises(ValueError):
            self.editor.value()
        self.editor.shift_amount.setText('32')
        self.assertEqual(self.editor.value(), [32, 4])

    def test_noncanonical_location_mode_and_tail_survive_untouched(self):
        self.load(93, [18446744073709551615, 5])
        self.assertTrue(self.editor.location_mode.isChecked())
        self.assertEqual(self.editor.value(), [18446744073709551615, 5])
        self.editor.location_mode.setChecked(False)
        self.assertEqual(self.editor.value(), [0, 5])
        self.load(93, [0, 5])
        self.editor.location_mode.setChecked(True)
        self.assertEqual(self.editor.value(), [1, 5])

    def test_directions_show_cardinal_names_and_encode_native_choices(self):
        for kind in (79, 81):
            for direction in range(4):
                with self.subTest(kind=kind, direction=direction):
                    self.load(kind, [direction, 42])
                    self.assertEqual(int(self.editor.label_direction.currentData()), direction)
                    self.assertTrue(self.editor.label_direction.currentText())
                    self.editor.label_direction.setCurrentIndex((direction + 1) % 4)
                    self.assertEqual(self.editor.value(), [(direction + 1) % 4, 42])

    def test_unknown_uint64_directions_are_displayed_and_preserved(self):
        for raw in (7, 9223372036854775808, 18446744073709551615):
            with self.subTest(raw=raw):
                self.load(79, [raw, 123])
                self.assertEqual(self.editor.label_direction.currentData(), str(raw))
                self.assertIn(str(raw), self.editor.label_direction.currentText())
                self.assertEqual(self.editor.value(), [raw, 123])
                self.editor.label_direction.setCurrentIndex(0)
                self.assertEqual(self.editor.value(), [0, 123])

    def test_empty_arrays_remain_empty_until_parameter_changes(self):
        for kind in (46, 101, 93, 79, 81):
            with self.subTest(kind=kind):
                self.load(kind, [])
                self.assertEqual(self.editor.value(), [])
        self.load(79, [])
        self.assertEqual(int(self.editor.label_direction.currentData()), 2)
        self.editor.label_direction.setCurrentIndex(1)
        self.assertEqual(self.editor.value(), [1])
        self.load(81, [])
        self.assertEqual(int(self.editor.label_direction.currentData()), 0)
        self.editor.label_direction.setCurrentIndex(2)
        self.assertEqual(self.editor.value(), [2])
        self.load(46, [])
        self.editor.constant_value.setText('17')
        self.assertEqual(self.editor.value(), [17])
        self.load(101, [])
        self.editor.shift_amount.setText('-1')
        self.assertEqual(self.editor.value(), [18446744073709551615])
        self.load(93, [])
        self.editor.location_mode.setChecked(True)
        self.assertEqual(self.editor.value(), [1])

    def test_numeric_typing_notifies_edits_and_enter_requests_commit(self):
        for kind, name in ((46, 'constant_value'), (101, 'shift_amount')):
            with self.subTest(kind=kind):
                self.load(kind, [0])
                edits, commits = [], []
                on_edit = lambda: edits.append(True)
                on_commit = lambda: commits.append(True)
                self.editor.edited.connect(on_edit)
                self.editor.commit_requested.connect(on_commit)
                control = getattr(self.editor, name)
                self.type_text(control, '4')
                self.assertTrue(edits)
                self.assertEqual(commits, [])
                QTest.keyClick(control, Qt.Key_Return)
                self.assertTrue(commits)
                self.editor.edited.disconnect(on_edit)
                self.editor.commit_requested.disconnect(on_commit)

    def test_choice_changes_request_edit_and_commit(self):
        for kind in (93, 79):
            with self.subTest(kind=kind):
                self.load(kind, [0])
                events = []
                on_edit = lambda: events.append('edit')
                on_commit = lambda: events.append('commit')
                self.editor.edited.connect(on_edit)
                self.editor.commit_requested.connect(on_commit)
                if kind == 93:
                    self.editor.location_mode.setChecked(True)
                else:
                    self.editor.label_direction.setCurrentIndex(1)
                self.assertEqual(events, ['edit', 'commit'])
                self.editor.edited.disconnect(on_edit)
                self.editor.commit_requested.disconnect(on_commit)

    def test_hidden_numeric_field_finishing_after_selection_change_does_not_commit(self):
        self.load(46, [9])
        self.editor.constant_value.setFocus()
        self.load(101, [4])
        commits = []
        self.editor.commit_requested.connect(lambda: commits.append(True))
        self.editor.constant_value.editingFinished.emit()
        self.assertEqual(commits, [])

    def test_invalid_drafts_have_distinct_snapshots_and_feedback(self):
        self.load(46, [4])
        initial = self.editor.snapshot()
        self.type_text(self.editor.constant_value, '-')
        first = self.editor.snapshot()
        self.assertNotEqual(first, initial)
        self.assertTrue(self.editor.feedback.text())
        self.type_text(self.editor.constant_value, '0x')
        self.assertNotEqual(self.editor.snapshot(), first)
        self.type_text(self.editor.constant_value, '8')
        self.assertEqual(self.editor.value(), [8])
        self.assertNotEqual(self.editor.snapshot(), first)
        self.assertEqual(self.editor.feedback.text(), '')

    def test_numeric_text_is_only_returned_for_changed_numeric_fields(self):
        self.assertTrue(callable(getattr(self.editor, 'numeric_text', None)),
                        'Numeric edits must expose validated native text')
        for kind in (46, 101):
            with self.subTest(kind=kind):
                component = Component(kind=kind, settings=[5], custom_string='8')
                self.editor.load(component)
                self.assertIsNone(self.editor.numeric_text())
                control = self.editor.constant_value if kind == 46 else self.editor.shift_amount
                control.setText('9')
                self.assertEqual(self.editor.numeric_text(), '9')
                self.assertEqual(component.custom_string, '8')
                self.assertEqual(component.settings, [5])
        self.load(93, [0])
        self.editor.location_mode.setChecked(True)
        self.assertIsNone(self.editor.numeric_text())

    def test_numeric_format_change_has_a_distinct_snapshot_and_preserves_native_text(self):
        self.editor.load(Component(kind=46, settings=[5], custom_string='8'))
        initial = self.editor.snapshot()
        self.editor.constant_value.setText('0x5')
        self.assertEqual(self.editor.value(), [5])
        self.assertNotEqual(self.editor.snapshot(), initial)
        self.assertEqual(self.editor.numeric_text(), '5')
        self.editor.constant_value.setText('5')
        self.assertIsNone(self.editor.numeric_text())
        self.assertEqual(self.editor.snapshot(), initial)

    def test_numeric_text_rejects_invalid_drafts(self):
        self.assertTrue(callable(getattr(self.editor, 'numeric_text', None)),
                        'Numeric drafts must be validated before exposing native text')
        for kind, name, draft in ((46, 'constant_value', '0x'), (101, 'shift_amount', '65')):
            with self.subTest(kind=kind):
                self.load(kind, [5])
                getattr(self.editor, name).setText(draft)
                with self.assertRaises(ValueError):
                    self.editor.numeric_text()
                self.assertNotEqual(self.editor.snapshot(), (5,))

    def test_reading_and_editing_does_not_mutate_component_attributes(self):
        component = self.load(46, [9, 42])
        before = asdict(component)
        self.editor.constant_value.setText('27')
        self.assertEqual(self.editor.value(), [27, 42])
        self.assertEqual(asdict(component), before)

    def test_switching_components_clears_prior_invalid_drafts(self):
        self.load(46, [9])
        self.editor.constant_value.setText('-')
        with self.assertRaises(ValueError):
            self.editor.value()
        self.load(101, [64])
        self.assertEqual(self.editor.value(), [64])
        self.assertEqual(self.editor.snapshot(), (64,))


if __name__ == '__main__':
    unittest.main()
