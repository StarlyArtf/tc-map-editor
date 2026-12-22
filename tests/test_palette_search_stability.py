import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from tclevel.ui.workbench import PaletteList
from tclevel.ui.theme import STYLE

class PaletteSearchStabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_result_count_changes_do_not_change_available_column_width(self):
        palette=PaletteList();palette.setStyleSheet(STYLE);palette.resize(300,650);palette.show()
        self.addCleanup(palette.close);widths=[]
        for count in (80,7,0,7,80,7):
            palette.clear();palette.addItems([f'Component {i}' for i in range(count)])
            QTest.qWait(30);self.app.processEvents();widths.append(palette.viewport().width())
            if count>=2:
                self.assertEqual(palette.visualItemRect(palette.item(0)).top(),palette.visualItemRect(palette.item(1)).top())
        self.assertEqual(len(set(widths)),1)
    def test_scaled_palette_keeps_two_columns_when_scroll_is_needed(self):
        for scale in (0.75,1,1.5,2):
            with self.subTest(scale=scale):
                palette=PaletteList();palette.setStyleSheet(STYLE);palette.setProperty('editorScale',scale)
                palette.resize(round(300*scale),round(650*scale));palette.show();palette.addItems(['Constant']*60)
                QTest.qWait(30);self.app.processEvents()
                self.assertEqual(palette.visualItemRect(palette.item(0)).top(),palette.visualItemRect(palette.item(1)).top())
                self.assertGreater(palette.verticalScrollBar().maximum(),0);palette.close();palette.deleteLater()
