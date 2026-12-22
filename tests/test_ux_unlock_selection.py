import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QAbstractItemView
from tclevel.catalog import ComponentCatalog
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.metadata import MetaDocument,Symbol
from tclevel.ui.properties import LevelProperties
from tclevel.ui.theme import STYLE


class UnlockSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        folder=self.root/'source/main';folder.mkdir(parents=True)
        (folder/'meta.txt').write_text('kind = misc\nsize = 64\nunlocks_components = [future_component]\n',encoding='utf-8')
        self.project=Project.create(folder.parent,self.root/'project');self.workspace=Workspace(self.project)
        self.document=self.workspace.document('main');self.properties=LevelProperties();self.properties.setStyleSheet(STYLE)
        self.properties.resize(1100,900);self.properties.load_document(self.document,self.workspace)
        self.properties.tabs.setCurrentIndex(1);self.properties.show();self.app.processEvents()
    def tearDown(self):self.properties.close();self.tmp.cleanup()
    def lists(self):
        self.assertTrue(hasattr(self.properties,'unlock_lists'),'解锁元件缺少分类列表')
        return self.properties.unlock_lists
    def rows(self,category):
        listing=self.lists()[category];return [listing.item(i) for i in range(listing.count())]
    def symbols(self,category):return {row.data(Qt.UserRole) for row in self.rows(category)}
    def selected(self,category='normal'):
        return {self.lists()[category].row(row) for row in self.lists()[category].selectedItems()}
    def text_click(self,index,modifiers=Qt.NoModifier):
        listing=self.lists()['normal'];row=listing.item(index);listing.scrollToItem(row);self.app.processEvents()
        QTest.mouseClick(listing.viewport(),Qt.LeftButton,modifiers,listing.visualItemRect(row).center())
        self.app.processEvents()
    def check_click(self,index):
        listing=self.lists()['normal'];row=listing.item(index);listing.scrollToItem(row);self.app.processEvents()
        QTest.mouseClick(listing.viewport(),Qt.LeftButton,Qt.NoModifier,listing.checkbox_rect(row).center())
        self.app.processEvents()

    def test_three_categories_follow_catalog_flags_and_keep_unknown_symbols(self):
        lists=self.lists();self.assertEqual(list(lists),['normal','developer','internal'])
        definitions=ComponentCatalog().all()
        for category,expected in [('normal',{x.symbol for x in definitions if x.creatable and not x.developer}),
                                  ('developer',{x.symbol for x in definitions if x.creatable and x.developer}),
                                  ('internal',{x.symbol for x in definitions if not x.creatable}|{'future_component'})]:
            self.assertEqual(self.symbols(category),expected)
        self.assertEqual(sum(listing.count() for listing in lists.values()),len(definitions)+1)
        self.assertEqual([self.properties.unlock_tabs.tabText(i).split(' ')[0] for i in range(3)],['普通元件','开发者元件','内部占位'])

    def test_each_category_select_all_only_checks_its_own_items(self):
        for category in self.lists():
            before={row.data(Qt.UserRole):row.checkState() for key in self.lists() if key!=category for row in self.rows(key)}
            changes=[];self.properties.changed.connect(lambda:changes.append(True))
            button=self.properties.unlock_buttons[category]['all'];button.click()
            self.assertTrue(all(row.checkState()==Qt.Checked for row in self.rows(category)))
            after={row.data(Qt.UserRole):row.checkState() for key in self.lists() if key!=category for row in self.rows(key)}
            self.assertEqual(after,before);self.assertEqual(len(changes),1)
            self.properties.changed.disconnect()

    def test_category_invert_flips_checks_without_touching_other_categories(self):
        listing=self.lists()['developer'];listing.item(0).setCheckState(Qt.Checked)
        before=[row.checkState() for row in self.rows('developer')]
        other={row.data(Qt.UserRole):row.checkState() for key in ('normal','internal') for row in self.rows(key)}
        self.properties.unlock_buttons['developer']['invert'].click()
        self.assertEqual([row.checkState() for row in self.rows('developer')],[Qt.Unchecked if value==Qt.Checked else Qt.Checked for value in before])
        self.assertEqual(other,{row.data(Qt.UserRole):row.checkState() for key in ('normal','internal') for row in self.rows(key)})

    def test_ctrl_text_click_selects_individual_rows_without_changing_checks(self):
        self.assertEqual(self.lists()['normal'].selectionMode(),QAbstractItemView.ExtendedSelection)
        self.text_click(0);self.text_click(2,Qt.ControlModifier);self.text_click(4,Qt.ControlModifier)
        self.assertEqual(self.selected(),{0,2,4})
        self.assertTrue(all(row.checkState()==Qt.Unchecked for row in self.rows('normal')))
        self.text_click(2,Qt.ControlModifier);self.assertEqual(self.selected(),{0,4})

    def test_shift_text_click_selects_contiguous_range(self):
        self.lists();self.text_click(1);self.text_click(5,Qt.ShiftModifier)
        self.assertEqual(self.selected(),{1,2,3,4,5})
        self.assertTrue(all(row.checkState()==Qt.Unchecked for row in self.rows('normal')))

    def test_selected_checkbox_checks_group_preserves_selection_and_commits_once(self):
        listing=self.lists()['normal'];self.text_click(0);self.text_click(2,Qt.ControlModifier);self.text_click(4,Qt.ControlModifier)
        changes=[];self.properties.changed.connect(lambda:changes.append(True));history=len(self.document.text_document('meta.txt').history)
        self.check_click(2)
        self.assertEqual(self.selected(),{0,2,4})
        self.assertEqual({i for i in range(listing.count()) if listing.item(i).checkState()==Qt.Checked},{0,2,4})
        self.assertEqual(len(changes),1);self.assertEqual(len(self.document.text_document('meta.txt').history),history+1)

    def test_all_checked_selection_click_unchecks_whole_group(self):
        listing=self.lists()['normal'];self.text_click(0);self.text_click(2,Qt.ControlModifier)
        listing.item(0).setCheckState(Qt.Checked);listing.item(2).setCheckState(Qt.Checked);listing.item(5).setCheckState(Qt.Checked)
        self.check_click(0)
        self.assertEqual(listing.item(0).checkState(),Qt.Unchecked);self.assertEqual(listing.item(2).checkState(),Qt.Unchecked)
        self.assertEqual(listing.item(5).checkState(),Qt.Checked)

    def test_mixed_selection_clicking_already_checked_row_checks_everyone(self):
        listing=self.lists()['normal'];self.text_click(0);self.text_click(2,Qt.ControlModifier)
        listing.item(0).setCheckState(Qt.Checked)
        self.check_click(0)
        self.assertTrue(all(listing.item(i).checkState()==Qt.Checked for i in (0,2)))

    def test_clicking_unselected_checkbox_only_toggles_that_row(self):
        listing=self.lists()['normal'];self.text_click(0);self.text_click(2,Qt.ControlModifier)
        self.check_click(4)
        self.assertEqual(self.selected(),{4})
        self.assertTrue(all(listing.item(i).checkState()==Qt.Unchecked for i in (0,2)))
        self.assertEqual(listing.item(4).checkState(),Qt.Checked)

    def test_space_toggles_selection_as_one_operation(self):
        listing=self.lists()['normal'];self.text_click(0);self.text_click(2,Qt.ControlModifier)
        QTest.keyClick(listing,Qt.Key_Space);self.assertTrue(all(listing.item(i).checkState()==Qt.Checked for i in (0,2)))
        QTest.keyClick(listing,Qt.Key_Space);self.assertTrue(all(listing.item(i).checkState()==Qt.Unchecked for i in (0,2)))

    def test_ctrl_a_selects_rows_without_checking_them(self):
        listing=self.lists()['normal'];listing.setFocus();QTest.keyClick(listing,Qt.Key_A,Qt.ControlModifier)
        self.assertEqual(len(listing.selectedItems()),listing.count())
        self.assertTrue(all(row.checkState()==Qt.Unchecked for row in self.rows('normal')))

    def test_checked_values_from_all_categories_save_together(self):
        for category in self.lists():self.rows(category)[0].setCheckState(Qt.Checked)
        expected={row.data(Qt.UserRole) for key in self.lists() for row in self.rows(key) if row.checkState()==Qt.Checked}
        self.document.save();parsed=MetaDocument.parse(self.project.read_file('main','meta.txt').decode('utf-8'))
        self.assertEqual(set(parsed.get('unlocks_components')),expected)
        self.assertIn(Symbol('future_component'),parsed.get('unlocks_components'))

    def test_clearing_document_clears_all_three_categories(self):
        self.lists();self.properties.load_document(None)
        self.assertTrue(all(listing.count()==0 for listing in self.properties.unlock_lists.values()))

    def test_shift_checkbox_checks_contiguous_range_from_anchor(self):
        listing=self.lists()['normal'];self.text_click(1)
        row=listing.item(5);listing.scrollToItem(row);self.app.processEvents()
        QTest.mouseClick(listing.viewport(),Qt.LeftButton,Qt.ShiftModifier,listing.checkbox_rect(row).center())
        self.assertEqual(self.selected(),{1,2,3,4,5})
        self.assertEqual({i for i in range(listing.count()) if listing.item(i).checkState()==Qt.Checked},{1,2,3,4,5})

    def test_scaled_light_checkbox_keeps_selected_group(self):
        from tclevel.ui.theme import appearance_stylesheet
        listing=self.lists()['normal'];self.properties.setStyleSheet(appearance_stylesheet(STYLE,'light',1.5));self.app.processEvents()
        self.text_click(0);self.text_click(2,Qt.ControlModifier);self.check_click(0)
        self.assertEqual(self.selected(),{0,2})
        self.assertTrue(all(listing.item(i).checkState()==Qt.Checked for i in (0,2)))

    def shift_check(self,index):
        listing=self.lists()['normal'];row=listing.item(index);listing.scrollToItem(row);self.app.processEvents()
        QTest.mouseClick(listing.viewport(),Qt.LeftButton,Qt.ShiftModifier,listing.checkbox_rect(row).center())

    def test_shift_anchor_matches_for_text_and_checkbox_after_group_toggle(self):
        self.lists();self.text_click(1);self.text_click(5,Qt.ShiftModifier);self.check_click(3)
        self.text_click(7,Qt.ShiftModifier);expected=self.selected()
        self.text_click(1);self.text_click(5,Qt.ShiftModifier);self.check_click(3)
        self.shift_check(7);self.assertEqual(self.selected(),expected);self.assertEqual(expected,{3,4,5,6,7})

    def test_shift_checkbox_preserves_anchor_for_following_shift_text_click(self):
        self.lists();self.text_click(1);self.shift_check(5);self.text_click(7,Qt.ShiftModifier)
        self.assertEqual(self.selected(),{1,2,3,4,5,6,7})

    def search(self,text):
        self.assertTrue(hasattr(self.properties,'unlock_search'),'解锁元件缺少搜索框')
        self.properties.unlock_search.setText(text);self.app.processEvents()

    def visible(self,category):return [row for row in self.rows(category) if not row.isHidden()]

    def test_search_matches_name_id_and_unknown_keys_without_editing_metadata(self):
        original=self.document.text_document('meta.txt').text
        history=len(self.document.text_document('meta.txt').history)
        for query in (' nand ','COM_PROBE','future_component'):
            with self.subTest(query=query):
                self.search(query)
                for category in self.lists():
                    expected=[row for row in self.rows(category) if query.strip().casefold() in row.text().casefold()]
                    self.assertEqual(self.visible(category),expected)
                    index=list(self.lists()).index(category)
                    self.assertIn(f'{len(expected)}/{len(self.rows(category))}',self.properties.unlock_tabs.tabText(index))
        self.assertEqual(self.document.text_document('meta.txt').text,original)
        self.assertEqual(len(self.document.text_document('meta.txt').history),history)
        self.search('')
        for category in self.lists():self.assertEqual(len(self.visible(category)),len(self.rows(category)))

    def test_filtered_select_all_and_invert_preserve_hidden_and_other_category_checks(self):
        hidden=self.rows('normal')[0];hidden.setCheckState(Qt.Checked)
        self.search('nand')
        self.assertTrue(hidden.isHidden());self.assertTrue(self.visible('normal'))
        changes=[];self.properties.changed.connect(lambda:changes.append(True))
        self.properties.unlock_buttons['normal']['all'].click()
        self.assertTrue(all(row.checkState()==Qt.Checked for row in self.visible('normal')))
        self.assertEqual(hidden.checkState(),Qt.Checked);self.assertEqual(len(changes),1)
        self.properties.unlock_buttons['normal']['invert'].click()
        self.assertTrue(all(row.checkState()==Qt.Unchecked for row in self.visible('normal')))
        self.assertEqual(hidden.checkState(),Qt.Checked);self.assertEqual(len(changes),2)
        self.assertIn('future_component',self.document.metadata.get('unlocks_components'))
        self.document.save()
        saved=MetaDocument.parse(self.project.read_file('main','meta.txt').decode('utf-8'))
        self.assertEqual(set(saved.get('unlocks_components')),{'future_component',hidden.data(Qt.UserRole)})

    def test_filter_drops_hidden_selection_and_ctrl_a_space_only_checks_results(self):
        listing=self.lists()['normal'];self.text_click(0)
        self.search('nand');self.assertTrue(self.rows('normal')[0].isHidden())
        self.assertFalse(self.rows('normal')[0].isSelected())
        listing.setFocus();QTest.keyClick(listing,Qt.Key_A,Qt.ControlModifier);QTest.keyClick(listing,Qt.Key_Space)
        for row in self.rows('normal'):
            self.assertEqual(row.checkState(),Qt.Unchecked if row.isHidden() else Qt.Checked)

    def test_filtered_shift_checkbox_skips_hidden_items(self):
        self.search('_bit');listing=self.lists()['normal'];visible=self.visible('normal')
        self.assertGreater(len(visible),3)
        self.text_click(listing.row(visible[0]));self.shift_check(listing.row(visible[3]))
        self.assertEqual({row.data(Qt.UserRole) for row in self.rows('normal') if row.checkState()==Qt.Checked},
                         {row.data(Qt.UserRole) for row in visible[:4]})

    def test_no_matches_disables_bulk_actions_and_clear_restores_them(self):
        self.search('no_such_component_12345')
        for category in self.lists():
            self.assertEqual(self.visible(category),[])
            self.assertFalse(self.properties.unlock_buttons[category]['all'].isEnabled())
            self.assertFalse(self.properties.unlock_buttons[category]['invert'].isEnabled())
        self.assertFalse(self.document.dirty)
        self.search('')
        for category in self.lists():self.assertTrue(self.properties.unlock_buttons[category]['all'].isEnabled())

    def test_filter_survives_metadata_refresh_and_search_is_disabled_without_document(self):
        self.search('nand');self.properties.refresh_form()
        self.assertTrue(self.visible('normal'))
        self.assertTrue(all('nand' in row.text().casefold() for row in self.visible('normal')))
        self.properties.load_document(None)
        self.assertFalse(self.properties.unlock_search.isEnabled())
