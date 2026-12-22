import unittest
from tclevel.metadata import MetaDocument,ParseError


class MetadataTests(unittest.TestCase):
    def test_localized_updates_keep_native_backtick_delimiter(self):
        doc=MetaDocument.parse('title = (31337_123, `Before`)\n')
        doc.set('title','After "quote"\n第二行')
        self.assertIn('(31337_123, `After "quote"\n第二行`)',doc.render())
        self.assertEqual(MetaDocument.parse(doc.render()).get('title'),'After "quote"\n第二行')
        before=doc.render()
        with self.assertRaises(ValueError):doc.set('title','unsupported ` delimiter')
        self.assertEqual(doc.render(),before)
    def test_preserves_unknown_comments_multiline_and_localization(self):
        text='// note\r\nkind = combinational\r\ntitle = (31337_123, `Title`)\r\ndialogue = [(mentor, (42, `line 1\nline 2`))]\r\nunknown = {foo: [1, 2, -1]}\r\nsize = 55 // keep this\r\n'
        doc=MetaDocument.parse(text);self.assertEqual(doc.render(),text)
        self.assertEqual(doc.get('title'),'Title');self.assertEqual(doc.get('size'),55)
        doc.set('size',64);doc.set('title','Changed')
        result=doc.render();self.assertIn('size = 64 // keep this',result)
        self.assertIn('31337_123',result);self.assertIn('unknown = {foo: [1, 2, -1]}',result)
        self.assertIn('line 1\nline 2',result)
        self.assertEqual(MetaDocument.parse(result).get('title'),'Changed')

    def test_enum_boolean_and_missing_field_updates(self):
        doc=MetaDocument.parse('kind = combinational\nsize = 32\n')
        doc.set('kind','sequential');doc.set('no_score',True)
        self.assertIn('kind = sequential',doc.render())
        self.assertTrue(MetaDocument.parse(doc.render()).get('no_score'))
        doc.remove('size');self.assertNotIn('size',MetaDocument.parse(doc.render()).entries)
        self.assertEqual(doc.get('kind'),'sequential')

    def test_native_bracket_component_budget_map(self):
        document=MetaDocument.parse('components_available = [com_switch_bit: 2, com_not_bit: -1]\nsize = 30\n')
        self.assertEqual(document.get('components_available')['com_switch_bit'],2)
        values=document.get_raw('components_available');values['com_switch_bit']=4
        document.set('components_available',values)
        # Set an independent copy, since callers must not mutate parsed values in place.
        from tclevel.metadata import NativeMap,Symbol
        document.set('components_available',NativeMap({Symbol('com_switch_bit'):5,Symbol('com_not_bit'):-1}))
        self.assertIn('[com_switch_bit: 5',document.render())

    def test_invalid_syntax_reports_line_number(self):
        for text,line in [('size = 64\ndialogue = [',2),('size = 64\ntitle = "unfinished',2),('size 64',1)]:
            with self.subTest(text=text):
                with self.assertRaises(ParseError) as caught:MetaDocument.parse(text)
                self.assertEqual(caught.exception.line,line)

    def test_native_lists_allow_newline_separated_entries(self):
        text='dialogue = [\n (mentor, (1, `First`))\n (mentor, (2, `Second`))\n]\n'
        document=MetaDocument.parse(text)
        self.assertEqual(len(document.get('dialogue')),2)
        self.assertEqual(document.render(),text)


if __name__=='__main__':unittest.main()
