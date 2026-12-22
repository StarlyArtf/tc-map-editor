import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QMessageBox
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow


class TabMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        for name in ('main','a','b','c'):
            folder=self.root/'source'/name;folder.mkdir(parents=True)
            (folder/'meta.txt').write_text('kind = misc\nsize = 64\n',encoding='utf-8')
        self.project=Project.create(self.root/'source',self.root/'project')
        self.window=MainWindow(settings_path=self.root/'session.json');self.window.load_project(self.project)
        for name in ('a','b','c'):self.window.open_level(name)
        self.window.show();self.app.processEvents()
    def tearDown(self):self.window.discard_on_close=True;self.window.close();self.tmp.cleanup()
    def ids(self):return [self.window.document_tabs.tabData(i) for i in range(self.window.document_tabs.count())]
    def action(self,menu,text):return next(a for a in menu.actions() if a.text().split('\t')[0]==text)

    def test_only_level_tab_bar_has_context_menu(self):
        self.assertEqual(self.window.document_tabs.contextMenuPolicy(),Qt.CustomContextMenu)
        self.assertEqual(self.window.pages.tabBar().contextMenuPolicy(),Qt.DefaultContextMenu)
        menu=self.window.tab_menus.document_menu(1)
        for title in ('关闭','关闭其他标签页','关闭所有标签页','关闭左侧标签页','关闭右侧标签页','固定标签页','复制路径','在资源管理器中定位'):
            self.action(menu,title)

    def test_right_clicked_tab_is_closed_without_closing_active_tab(self):
        self.action(self.window.tab_menus.document_menu(1),'关闭').trigger()
        self.assertEqual(self.ids(),['main','b','c']);self.assertEqual(self.window.current_document.id,'c')

    def test_bulk_close_uses_snapshot_and_stops_on_cancel(self):
        self.window.open_documents['a'].text_document('notes.txt').set_text('unsaved')
        with patch('tclevel.ui.workbench.QMessageBox.question',return_value=QMessageBox.Cancel):
            self.assertFalse(self.window.tab_menus.close_levels(['main','a','b','c']))
        self.assertEqual(self.ids(),['a','b','c']);self.assertEqual(self.window.open_documents['a'].text_document('notes.txt').text,'unsaved')

    def test_close_other_left_right_and_pinned_protection(self):
        self.window.tab_menus.pin_level('a',True)
        self.action(self.window.tab_menus.document_menu(2),'关闭左侧标签页').trigger()
        self.assertEqual(self.ids(),['a','b','c'])
        self.action(self.window.tab_menus.document_menu(1),'关闭右侧标签页').trigger()
        self.assertEqual(self.ids(),['a','b'])
        self.action(self.window.tab_menus.document_menu(1),'关闭其他标签页').trigger()
        self.assertEqual(self.ids(),['a','b'])
        self.action(self.window.tab_menus.document_menu(1),'关闭所有标签页').trigger()
        self.assertEqual(self.ids(),['a'])
        self.assertFalse(self.window.document_tabs.close_button(0).isEnabled())

    def test_copy_path_targets_context_tab(self):
        self.action(self.window.tab_menus.document_menu(1),'复制路径').trigger()
        self.assertEqual(QApplication.clipboard().text(),str(self.project.level_path('a')))

    def test_close_all_and_reopen_closed_level(self):
        self.assertTrue(self.window.tab_menus.close_levels(self.ids()))
        self.assertEqual(self.ids(),[]);self.assertIsNone(self.window.current_document)
        self.window.tab_menus.reopen_closed();self.assertEqual(self.ids(),['c'])

    def test_pin_and_order_restore_from_session(self):
        self.window.tab_menus.pin_level('b',True)
        self.window.document_tabs.moveTab(2,0);self.window.save_session()
        restored=MainWindow(settings_path=self.root/'session.json')
        try:
            self.assertTrue(restored.restore_session())
            self.assertEqual([restored.document_tabs.tabData(i) for i in range(restored.document_tabs.count())],['b','main','a','c'])
            self.assertIn('b',restored.tab_menus.pinned_levels);self.assertFalse(restored.document_tabs.close_button(0).isEnabled())
            self.assertTrue(all(restored.pages.isTabVisible(i) for i in range(restored.pages.count())))
        finally:restored.discard_on_close=True;restored.close()

    def test_save_background_level_from_context_without_switching(self):
        doc=self.window.open_documents['a'];doc.text_document('notes.txt').set_text('background')
        self.action(self.window.tab_menus.document_menu(1),'保存关卡').trigger()
        self.assertEqual(self.project.read_file('a','notes.txt'),b'background');self.assertEqual(self.window.current_document.id,'c')

    def test_cancelled_reopen_keeps_history_for_retry(self):
        self.window.close_document('b')
        with patch.object(self.window,'flush_pending_properties',return_value=False):self.window.tab_menus.reopen_closed()
        self.assertNotIn('b',self.ids());self.assertEqual(self.window.tab_menus.closed_levels,['b'])
        self.window.tab_menus.reopen_closed();self.assertEqual(self.window.current_document.id,'b')
