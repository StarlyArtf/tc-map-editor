import unittest
from pathlib import Path

from tclevel.simplex_syntax import parse_simplex


FIXTURE=Path(__file__).parent/'simplex_fixtures'/'complex_logic.si'


class SimplexSyntaxTests(unittest.TestCase):
    def test_parses_complete_current_language_fixture(self):
        result=parse_simplex(FIXTURE.read_text(encoding='utf-8'))
        self.assertEqual(result.diagnostics,[])
        self.assertIsNotNone(result.program)
        kinds=[node.fields.get('name') for node in result.program.statements]
        self.assertEqual(kinds,['global_value','bits','get_input','check_output'])

    def test_retains_comments_and_source_spans(self):
        result=parse_simplex('// keep me\nvar value = 1\n')
        self.assertEqual(result.diagnostics,[])
        first=result.program.statements[0]
        self.assertEqual(first.leading_comments,('// keep me',))
        self.assertEqual(first.span.start_line,2)

    def test_parses_prefixed_numbers_generics_and_interpolation(self):
        source='def f(x: Int) Int {\n    let value = U8 get_ram_value("RAM", x, <U8>)\n    ui_set_text("x", `{value}`)\n    return Int value\n}\n'
        result=parse_simplex(source)
        self.assertEqual(result.diagnostics,[])
        self.assertEqual(result.program.statements[0].kind,'function')

    def test_reports_unclosed_group_at_its_line(self):
        result=parse_simplex('def f() Int {\n    return (1 + 2\n}\n')
        self.assertIsNone(result.program)
        self.assertTrue(result.diagnostics)
        self.assertEqual(result.diagnostics[0].span.start_line,3)

    def test_parser_does_not_modify_source(self):
        source=FIXTURE.read_text(encoding='utf-8')
        before=source.encode('utf-8')
        parse_simplex(source)
        self.assertEqual(source.encode('utf-8'),before)

    def test_current_script_edge_forms_are_supported(self):
        source='''const #VALUES = [U1 1, 0,]
var values = Arr[U8] []
switch get_test()
    case 0 { values = #VALUES }
    default { values = [] }
if true {
    values = []
} elif false {
    values = []
} else {
    values = []
}
'''
        result=parse_simplex(source)
        self.assertEqual(result.diagnostics,[])
        self.assertIsNotNone(result.program)


if __name__=='__main__':
    unittest.main()
