from pathlib import Path
import os
from game_fixture import GAME
import unittest
from tclevel.ui_layout import UILayoutDocument
from tclevel.metadata import ParseError,Localized


class UILayoutTests(unittest.TestCase):
    def test_only_native_attributes_are_generated_and_alignments_are_symbols(self):
        layout=UILayoutDocument.parse('')
        with self.assertRaises(ValueError):layout.add_widget('text',{'font':'bold'})
        text=layout.add_widget('text',{'v_align':'top','color':0x45ff45ff})
        self.assertIn('v_align=top',layout.render())
        with self.assertRaises(ValueError):layout.update_widget(text.uid,{'h_align':'left'})
        with self.assertRaises(ValueError):layout.update_widget(text.uid,{'color':'#45ff45'})
        assembly=layout.add_widget('disassembly_text_description')
        self.assertNotIn('x',assembly.attrs)

    def test_all_native_layouts_roundtrip_without_changes(self):
        root=Path(GAME)/'campaign'
        if not root.exists():self.skipTest('original campaign unavailable')
        count=0
        for file in root.glob('*/ui.txt'):
            text=file.read_bytes().decode('utf-8-sig')
            with self.subTest(level=file.parent.name):self.assertEqual(UILayoutDocument.parse(text).render(),text)
            count+=1
        self.assertGreater(count,40)

    def test_localization_cell_and_unknown_attribute_are_preserved(self):
        text='// note\n[table id="table" full_history size=27 future="keep"]\n(31337_123, `Input`), "[right][Z][/right]"\n"Other", "a"\n[/table]\n[future_widget raw="opaque"]\n'
        layout=UILayoutDocument.parse(text);table=layout.widgets[0]
        self.assertTrue(table.get('full_history'));self.assertIsInstance(table.rows[0][0],Localized)
        layout.update_cell(table.uid,0,0,'Changed')
        result=layout.render();self.assertIn('31337_123',result);self.assertIn('future="keep"',result);self.assertIn('[future_widget raw="opaque"]',result);self.assertIn('[right][Z][/right]',result)
        self.assertEqual(layout.widgets[0].rows[0][0].text,'Changed')

    def test_anonymous_widget_stays_anonymous_and_copy_gets_unique_id(self):
        layout=UILayoutDocument.parse('[text text="No ID" x=-10]\n')
        self.assertIsNone(layout.widgets[0].export_id)
        layout.update_widget(layout.widgets[0].uid,{'x':25,'size':33})
        self.assertIsNone(layout.widgets[0].export_id)
        copied=layout.copy_widget(layout.widgets[0].uid)
        self.assertIsNotNone(copied.export_id)
        self.assertEqual(len(layout.widgets),2)
        layout.undo();self.assertEqual(len(layout.widgets),1)

    def test_all_widget_kinds_and_native_flags_have_valid_output(self):
        layout=UILayoutDocument.parse('')
        for kind in ['text','image','table','disassembly_text_description']:
            layout.add_widget(kind)
        self.assertEqual(len(UILayoutDocument.parse(layout.render()).widgets),4)
        table=next(w for w in layout.widgets if w.kind=='table')
        layout.update_widget(table.uid,{'full_history':True})
        self.assertTrue(layout.widget(table.uid).get('full_history'))
        layout.update_widget(table.uid,{'full_history':False})
        self.assertFalse(layout.widget(table.uid).get('full_history',False))

    def test_invalid_layout_and_duplicate_ids_report_line(self):
        for text in ['[table id="x"]\n"a"', '[text text="broken]', '[text id="same"]\n[image id="same" file="a.png"]']:
            with self.assertRaises(ParseError):UILayoutDocument.parse(text)

    def test_reference_impacts_cover_cell_ids_and_dynamic_calls(self):
        layout=UILayoutDocument.parse('[table id="table"]\n"a", "b"\n[/table]')
        impacts=layout.reference_impacts('table',{'test.si':'ui_set_text("table[0][1]", "x")\nui_set_hidden(`{prefix}`, true)\n'})
        self.assertEqual(impacts[0]['line'],1)
        self.assertTrue(any(item.get('dynamic') for item in impacts))


if __name__=='__main__':unittest.main()
