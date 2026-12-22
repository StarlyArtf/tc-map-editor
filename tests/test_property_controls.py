import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage,QColor
from PySide6.QtWidgets import QApplication,QComboBox
from tclevel.ui.property_controls import SizeSelector,BackgroundSelector
from tclevel.preview import PreviewProject


class PropertyControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_size_has_noneditable_dropdown_and_visible_bounds(self):
        selector=SizeSelector();selector.set_context('byte_adder',64)
        self.assertIsInstance(selector.combo,QComboBox)
        self.assertFalse(selector.combo.isEditable())
        self.assertIn('1–256',selector.range_label.text())
        self.assertGreaterEqual(selector.combo.minimumHeight(),38)
        self.assertGreaterEqual(selector.combo.findData(256),0)
        self.assertEqual(selector.value(),64)

    def test_out_of_range_size_saturates_with_feedback_and_signal(self):
        selector=SizeSelector();selector.set_context('byte_adder',64)
        values=[];selector.valueChanged.connect(values.append)
        selector.setValue(1024)
        self.assertEqual(selector.value(),256)
        self.assertEqual(values[-1],256)
        self.assertIn('饱和',selector.feedback.text())
        selector.setValue(-8)
        self.assertEqual(selector.value(),1)
        self.assertIn('1',selector.feedback.text())

    def test_main_uses_explicit_validated_map_limit(self):
        selector=SizeSelector();selector.set_context('main',700)
        self.assertIn('1–700',selector.range_label.text())
        selector.setValue(900)
        self.assertEqual(selector.value(),700)
        self.assertIn('饱和',selector.feedback.text())

    def test_imported_value_is_retained_until_user_changes_it(self):
        selector=SizeSelector();selector.set_context('byte_adder',999)
        self.assertEqual(selector.value(),999)
        self.assertIn('原始值',selector.combo.currentText())
        self.assertIn('超出',selector.feedback.text())
        selector.setValue(999)
        self.assertEqual(selector.value(),256)

    def test_non_integer_custom_value_does_not_change_existing_value(self):
        selector=SizeSelector();selector.set_context('byte_adder',64)
        selector.setValue('not a number')
        self.assertEqual(selector.value(),64)
        self.assertIn('整数',selector.feedback.text())

    def test_background_items_show_real_images_and_selection_updates(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for n,color in [(5,'#334466'),(8,'#445577')]:
                image=QImage(16,16,QImage.Format_ARGB32);image.fill(QColor(color));image.save(str(root/f'{n}.png'))
            with patch('tclevel.ui.property_controls.discover_background_dir',return_value=root):
                selector=BackgroundSelector();selector.set_context(PreviewProject.example(),5)
            index=selector.combo.findData(5)
            self.assertFalse(selector.combo.itemIcon(index).isNull())
            self.assertFalse(selector.preview.pixmap().isNull())
            values=[];selector.valueChanged.connect(values.append)
            selector.combo.setCurrentIndex(selector.combo.findData(8))
            self.assertEqual(selector.value(),8)
            self.assertEqual(values[-1],8)

    def test_missing_background_does_not_invent_a_thumbnail(self):
        with patch('tclevel.ui.property_controls.discover_background_dir',return_value=None):
            selector=BackgroundSelector();selector.set_context(PreviewProject.example(),5)
        self.assertIn('选择',selector.info.text())
        self.assertIn('尚未加载',selector.preview.text())

    def test_background_actions_have_specific_labels(self):
        selector=BackgroundSelector()
        self.assertEqual(selector.browse.text(),'更换背景资源目录')
        self.assertEqual(selector.add_custom.text(),'添加自定义资源')

    def test_custom_image_keeps_original_choices_and_survives_project_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);file=root/'我的背景.png'
            image=QImage(24,24,QImage.Format_ARGB32);image.fill(QColor('#237890'));image.save(str(file))
            original=file.read_bytes();project=PreviewProject.example()
            selector=BackgroundSelector();selector.set_context(project,5)
            values=[];selector.valueChanged.connect(values.append)
            self.assertEqual(selector.add_custom_files([str(file)]),1)
            custom_id=selector.value()
            self.assertGreaterEqual(custom_id,9)
            self.assertEqual(values[-1],custom_id)
            self.assertTrue(all(selector.combo.findData(i)>=0 for i in range(9)))
            self.assertIn('自定义',selector.combo.currentText())
            self.assertFalse(selector.preview.pixmap().isNull())
            self.assertEqual(file.read_bytes(),original)
            project.level('byte_adder').background=custom_id
            project.save(root/'project.tcpreview.json')
            file.unlink()
            restored=PreviewProject.load(root/'project.tcpreview.json')
            reopened=BackgroundSelector();reopened.set_context(restored,custom_id)
            self.assertFalse(reopened.preview.pixmap().isNull())
            self.assertEqual(restored.level('byte_adder').background,custom_id)
            reopened.set_context(restored,8)
            self.assertGreaterEqual(reopened.combo.findData(custom_id),0)

    def test_invalid_custom_image_is_reported_without_adding_resource(self):
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder)/'bad.png';file.write_bytes(b'not an image')
            project=PreviewProject.example();selector=BackgroundSelector();selector.set_context(project,5)
            self.assertEqual(selector.add_custom_files([str(file)]),0)
            self.assertEqual(selector.value(),5)
            self.assertFalse(project.views.get('custom_backgrounds'))
            self.assertIn('无法读取',selector.info.text())


if __name__=='__main__':unittest.main()
